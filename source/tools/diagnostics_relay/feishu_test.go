package main

import (
	"encoding/json"
	"io"
	"net/http"
	"net/http/httptest"
	"regexp"
	"testing"
)

func TestFeishuReceiptsAndRetry(t *testing.T) {
	lookups, writes := 0, 0
	var key string
	provider := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Path == "/token" {
			lookups++
			id, secret, ok := r.BasicAuth()
			if !ok || id != "test_app" || secret != "synthetic-only" || r.FormValue("grant_type") != "client_credentials" {
				t.Error("invalid token request")
			}
			io.WriteString(w, `{"access_token":"test-token","expires_in":7200}`)
			return
		}
		writes++
		operation := r.URL.Query().Get("client_token")
		if !regexp.MustCompile("^[a-f0-9]{8}-[a-f0-9]{4}-4[a-f0-9]{3}-[89ab][a-f0-9]{3}-[a-f0-9]{12}$").MatchString(operation) ||
			r.Header.Get("Authorization") != "Bearer test-token" {
			t.Error("invalid Bitable write")
		}
		if key == "" {
			key = operation
		} else if key != operation {
			t.Error("retry changed the write's operation ID")
		}
		var value struct {
			Fields map[string]string `json:"fields"`
		}
		if json.NewDecoder(r.Body).Decode(&value) != nil || len(value.Fields) != 6 ||
			value.Fields["报告编号"] != "ab0123456789abcdab0123456789abcd" ||
			value.Fields["事件"] != "HUD_FRAME_FAILED" || value.Fields["调用位置"] != `[["map_clock_hud","read",400]]` {
			t.Error("unexpected table columns")
		}
		switch writes {
		case 1:
			io.WriteString(w, `{"code":1254007,"msg":"rejected"}`)
		case 2:
			io.WriteString(w, `{"code":0,"data":{}}`)
		case 3:
			io.WriteString(w, `{"code":99991663}`)
		case 4:
			w.WriteHeader(429)
		default:
			io.WriteString(w, `{"code":0,"data":{"record":{"record_id":"recSynthetic"}}}`)
		}
	}))
	defer provider.Close()
	service := makeRelay("")
	service.bitable = &feishuSink{client: provider.Client(), appID: "test_app", secret: "synthetic-only",
		authURL: provider.URL + "/token", writeURL: provider.URL + "/records"}
	value := `{"schema":1,"id":"ab0123456789abcdab0123456789abcd","event":"HUD_FRAME_FAILED","version":"4.0.0 R139","build":"test","exception":"ValueError","frames":[["map_clock_hud","read",400]]}`
	for _, expected := range []int{503, 503, 503, 429, 202, 202} {
		got := call(service, http.MethodPost, path, value)
		if got.Code != expected {
			t.Fatalf("receipt: got %d; want %d", got.Code, expected)
		}
		if expected == 202 && got.Body.String() != `{"accepted":true}` {
			t.Fatal("missing accepted receipt")
		}
	}
	if lookups != 2 || writes != 6 {
		t.Fatalf("unexpected request counts %d %d", lookups, writes)
	}
}

func TestFeishuConfigurationRequiresAllValues(t *testing.T) {
	env := map[string]string{}
	read := func(name string) string { return env[name] }
	if sink, err := configuredFeishu(read, nil); sink != nil || err != nil {
		t.Fatal("expected legacy receiver")
	}
	env["CROWNWATCH_FEISHU_APP_ID"] = "cli_fakevalue"
	if _, err := configuredFeishu(read, nil); err == nil {
		t.Fatal("partial receiver configuration accepted")
	}
	env["CROWNWATCH_FEISHU_APP_SECRET"] = "synthetic-only"
	env["CROWNWATCH_FEISHU_BASE"] = "baseFakeValue"
	env["CROWNWATCH_FEISHU_TABLE"] = "tblFakeValue"
	if sink, err := configuredFeishu(read, nil); sink == nil || err != nil {
		t.Fatal("complete receiver rejected")
	}
}
