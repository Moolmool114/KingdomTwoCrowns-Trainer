package main

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"io"
	"log"
	"mime"
	"net/http"
	"net/url"
	"os"
	"regexp"
	"sync"
	"time"
)

const path = "/api/diagnostics/v1"
const maxBody = 2048

var reportID = regexp.MustCompile("^[a-f0-9]{32}$")
var buildName = regexp.MustCompile("^[A-Za-z0-9_. -]{1,100}$")
var safeName = regexp.MustCompile("^[A-Za-z_][A-Za-z_0-9]{0,63}$")

var events = set("UNCAUGHT_EXCEPTION", "THREAD_EXCEPTION", "TK_CALLBACK_FAILED",
	"APPLICATION_STARTUP_FAILED", "HUD_FRAME_FAILED", "HUD_SCAN_FAILED", "UI_CALLBACK_FAILED", "UNCLEAN_EXIT")
var modules = set("crownwatch_ui.production", "crownwatch_ui.layout", "hud_compositor",
	"map_clock_hud", "map_focus_hud", "advisor_ui", "standalone_runtime", "startup_agreement",
	"hud_support", "hud_viewports", "KingdomTrainer", "__main__")

func set(values ...string) map[string]bool {
	result := make(map[string]bool, len(values))
	for _, value := range values {
		result[value] = true
	}
	return result
}

type report struct {
	Schema    int                 `json:"schema"`
	ID        string              `json:"id"`
	Event     string              `json:"event"`
	Version   string              `json:"version"`
	Build     string              `json:"build"`
	Exception string              `json:"exception"`
	Frames    [][]json.RawMessage `json:"frames"`
}

func decode(body []byte) (report, bool) {
	var value report
	reader := json.NewDecoder(bytes.NewReader(body))
	reader.DisallowUnknownFields()
	if reader.Decode(&value) != nil || !errors.Is(reader.Decode(new(any)), io.EOF) ||
		value.Schema != 1 || !reportID.MatchString(value.ID) || !events[value.Event] ||
		!buildName.MatchString(value.Version) || !buildName.MatchString(value.Build) ||
		!safeName.MatchString(value.Exception) || value.Frames == nil || len(value.Frames) > 6 {
		return value, false
	}
	for _, frame := range value.Frames {
		var module, name string
		var line int
		if len(frame) != 3 || json.Unmarshal(frame[0], &module) != nil ||
			json.Unmarshal(frame[1], &name) != nil || json.Unmarshal(frame[2], &line) != nil ||
			!modules[module] || !safeName.MatchString(name) || line <= 0 || line >= 100000 {
			return value, false
		}
	}
	return value, true
}

type relay struct {
	target  string
	client  *http.Client
	active  chan struct{}
	quota   sync.Mutex
	period  time.Time
	sent    int
	bitable *feishuSink
}

func makeRelay(target string) *relay {
	return &relay{
		target: target, active: make(chan struct{}, 6),
		client: &http.Client{Timeout: 2700 * time.Millisecond,
			CheckRedirect: func(_ *http.Request, _ []*http.Request) error { return http.ErrUseLastResponse }},
	}
}

func (service *relay) take() bool {
	service.quota.Lock()
	defer service.quota.Unlock()
	now := time.Now()
	if now.Sub(service.period) >= time.Minute {
		service.period, service.sent = now, 0
	}
	if service.sent >= 30 {
		return false
	}
	service.sent++
	return true
}

func response(w http.ResponseWriter, code int, message string) {
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	w.Header().Set("Cache-Control", "no-store")
	w.WriteHeader(code)
	_, _ = io.WriteString(w, message)
}

func (service *relay) ServeHTTP(w http.ResponseWriter, r *http.Request) {
	if r.URL.Path != path || r.URL.RawQuery != "" {
		response(w, 404, `{"error":"not_found"}`)
		return
	}
	if r.Method != http.MethodPost {
		w.Header().Set("Allow", http.MethodPost)
		response(w, 405, `{"error":"method_not_allowed"}`)
		return
	}
	mimeType, _, _ := mime.ParseMediaType(r.Header.Get("Content-Type"))
	if mimeType != "application/json" {
		response(w, 415, `{"error":"invalid_content_type"}`)
		return
	}
	body, err := io.ReadAll(io.LimitReader(r.Body, maxBody+1))
	if len(body) > maxBody {
		response(w, 413, `{"error":"body_too_large"}`)
		return
	}
	value, valid := decode(body)
	if err != nil || !valid {
		response(w, 400, `{"error":"invalid_report"}`)
		return
	}
	select {
	case service.active <- struct{}{}:
		defer func() { <-service.active }()
	default:
		response(w, 429, `{"error":"capacity"}`)
		return
	}
	if !service.take() {
		response(w, 429, `{"error":"capacity"}`)
		return
	}
	code := service.forward(r.Context(), value)
	switch code {
	case 202:
		response(w, code, `{"accepted":true}`)
	case 429:
		response(w, code, `{"error":"capacity"}`)
	default:
		response(w, 503, `{"error":"unavailable"}`)
	}
}

func (service *relay) forward(ctx context.Context, value report) int {
	if service.bitable != nil {
		return service.bitable.write(ctx, value)
	}
	body, _ := json.Marshal(value)
	request, err := http.NewRequestWithContext(ctx, http.MethodPost, service.target, bytes.NewReader(body))
	if err != nil {
		return 503
	}
	request.Header.Set("Content-Type", "application/json")
	request.Header.Set("User-Agent", "Crownwatch-Diagnostics-Relay/1")
	reply, err := service.client.Do(request)
	if err != nil {
		return 503
	}
	defer reply.Body.Close()
	if reply.StatusCode == 429 {
		return 429
	}
	var receipt struct {
		Accepted bool `json:"accepted"`
	}
	if reply.StatusCode != 202 || json.NewDecoder(io.LimitReader(reply.Body, 128)).Decode(&receipt) != nil || !receipt.Accepted {
		return 503
	}
	return 202
}

func main() {
	target := os.Getenv("CROWNWATCH_DIAGNOSTICS_UPSTREAM")
	service := makeRelay(target)
	bitable, err := configuredFeishu(os.Getenv, service.client)
	if err != nil {
		log.Fatal("incomplete Feishu receiver configuration")
	}
	if bitable == nil {
		endpoint, err := url.Parse(target)
		if err != nil || endpoint.Scheme != "https" || endpoint.Host == "" ||
			endpoint.User != nil || endpoint.RawQuery != "" || endpoint.Fragment != "" {
			log.Fatal("configure an HTTPS upstream or a Feishu receiver before running the relay")
		}
	}
	if bitable != nil {
		service.bitable = bitable
		service.active = make(chan struct{}, 1)
	}
	server := &http.Server{
		Addr: "127.0.0.1:9000", Handler: service,
		ReadHeaderTimeout: time.Second, ReadTimeout: 2 * time.Second, WriteTimeout: 4 * time.Second,
		IdleTimeout: 12 * time.Second, MaxHeaderBytes: 8192,
		ErrorLog: log.New(io.Discard, "", 0),
	}
	if server.ListenAndServe() != nil {
		log.Fatal("listener stopped")
	}
}
