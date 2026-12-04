package main

import (
	"bytes"
	"context"
	"crypto/sha256"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/http"
	"net/url"
	"regexp"
	"strings"
	"time"
)

var tableKey = regexp.MustCompile("^[A-Za-z0-9_]{8,80}$")

type feishuSink struct {
	client            *http.Client
	appID, secret     string
	authURL, writeURL string
	// The only write handler holds relay.active (capacity one).
	token string
	until time.Time
}

func configuredFeishu(getenv func(string) string, client *http.Client) (*feishuSink, error) {
	app := getenv("CROWNWATCH_FEISHU_APP_ID")
	secret := getenv("CROWNWATCH_FEISHU_APP_SECRET")
	base := getenv("CROWNWATCH_FEISHU_BASE")
	table := getenv("CROWNWATCH_FEISHU_TABLE")
	if app == "" && secret == "" && base == "" && table == "" {
		return nil, nil
	}
	if !tableKey.MatchString(app) || secret == "" || !tableKey.MatchString(base) || !tableKey.MatchString(table) {
		return nil, errors.New("invalid Feishu configuration")
	}
	return &feishuSink{client: client, appID: app, secret: secret,
		authURL:  "https://accounts.feishu.cn/oauth/v3/token",
		writeURL: "https://open.feishu.cn/open-apis/bitable/v1/apps/" + base + "/tables/" + table + "/records"}, nil
}

func (sink *feishuSink) tokenFor(ctx context.Context) string {
	now := time.Now()
	if now.Before(sink.until) {
		return sink.token
	}
	form := url.Values{"grant_type": {"client_credentials"}}
	req, err := http.NewRequestWithContext(ctx, http.MethodPost, sink.authURL, strings.NewReader(form.Encode()))
	if err != nil {
		return ""
	}
	req.Header.Set("Content-Type", "application/x-www-form-urlencoded")
	req.SetBasicAuth(sink.appID, sink.secret)
	reply, err := sink.client.Do(req)
	if err != nil {
		return ""
	}
	defer reply.Body.Close()
	var value struct {
		Token   string `json:"access_token"`
		Expires int    `json:"expires_in"`
	}
	if reply.StatusCode != http.StatusOK || json.NewDecoder(io.LimitReader(reply.Body, 16384)).Decode(&value) != nil ||
		value.Token == "" || value.Expires <= 0 || value.Expires > 86400 {
		return ""
	}
	sink.token = value.Token
	sink.until = now.Add(time.Duration(max(0, value.Expires-60)) * time.Second)
	return sink.token
}

func feishuOperationKey(id string) string {
	hash := sha256.Sum256([]byte(id))
	hash[6] = (hash[6] & 15) | 0x40
	hash[8] = (hash[8] & 63) | 0x80
	return fmt.Sprintf("%x-%x-%x-%x-%x", hash[:4], hash[4:6], hash[6:8], hash[8:10], hash[10:16])
}

func (sink *feishuSink) write(ctx context.Context, value report) int {
	ctx, cancel := context.WithTimeout(ctx, 2800*time.Millisecond)
	defer cancel()
	token := sink.tokenFor(ctx)
	if token == "" {
		return http.StatusServiceUnavailable
	}
	frames, _ := json.Marshal(value.Frames)
	payload, _ := json.Marshal(map[string]any{"fields": map[string]string{
		"报告编号": value.ID, "事件": value.Event, "版本": value.Version,
		"构建": value.Build, "异常类型": value.Exception, "调用位置": string(frames),
	}})
	query := url.Values{"client_token": {feishuOperationKey(value.ID)}}
	req, err := http.NewRequestWithContext(ctx, http.MethodPost, sink.writeURL+"?"+query.Encode(), bytes.NewReader(payload))
	if err != nil {
		return http.StatusServiceUnavailable
	}
	req.Header.Set("Content-Type", "application/json")
	req.Header.Set("Authorization", "Bearer "+token)
	reply, err := sink.client.Do(req)
	if err != nil {
		return http.StatusServiceUnavailable
	}
	defer reply.Body.Close()
	var receipt struct {
		Code *int `json:"code"`
		Data struct {
			Record struct {
				ID string `json:"record_id"`
			} `json:"record"`
		} `json:"data"`
	}
	if reply.StatusCode == http.StatusTooManyRequests {
		return http.StatusTooManyRequests
	}
	if json.NewDecoder(io.LimitReader(reply.Body, 16384)).Decode(&receipt) != nil || receipt.Code == nil {
		return http.StatusServiceUnavailable
	}
	switch *receipt.Code {
	case 99991663, 99991664:
		sink.token, sink.until = "", time.Time{}
	case 1254290, 1254291, 99991400:
		return http.StatusTooManyRequests
	case 0:
		if reply.StatusCode == http.StatusOK && receipt.Data.Record.ID != "" {
			return http.StatusAccepted
		}
	}
	return http.StatusServiceUnavailable
}
