package main

import (
	"io"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

const clean = `{"schema":1,"id":"a971166ae75b455e847b29a706d48df4","event":"HUD_FRAME_FAILED","version":"4.0.0 R137","build":"isolated-relay","exception":"RuntimeError","frames":[["advisor_ui","open_advisor_search",512]]}`

func call(handler http.Handler, method, url, body string) *httptest.ResponseRecorder {
	request := httptest.NewRequest(method, url, strings.NewReader(body))
	request.Header.Set("Content-Type", "application/json")
	request.Header.Set("X-Private-Test", "never forward")
	recorder := httptest.NewRecorder()
	handler.ServeHTTP(recorder, request)
	return recorder
}

func TestOnlyValidatedWritesAndDurableReceipt(t *testing.T) {
	var calls int
	code, confirmation := 202, `{"accepted":true}`
	backend := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		calls++
		if r.Header.Get("X-Private-Test") != "" || r.Header.Get("User-Agent") != "Crownwatch-Diagnostics-Relay/1" {
			t.Error("relay forwarded the wrong headers")
		}
		body, _ := io.ReadAll(r.Body)
		if _, ok := decode(body); !ok {
			t.Error("relay forwarded an invalid report")
		}
		w.WriteHeader(code)
		_, _ = io.WriteString(w, confirmation)
	}))
	defer backend.Close()
	service := makeRelay(backend.URL)
	for _, scenario := range []struct {
		method, url, body string
		want              int
	}{
		{"GET", path, "", 405}, {"GET", "/", "", 404}, {"POST", path, "{}", 400},
		{"POST", path, strings.Repeat("x", maxBody+1), 413},
		{"POST", path, strings.Replace(clean, `"schema":1`, `"schema":1,"log":"private"`, 1), 400},
		{"POST", path, strings.Replace(clean, "advisor_ui", "private_module", 1), 400},
		{"POST", path, clean, 202},
	} {
		if result := call(service, scenario.method, scenario.url, scenario.body); result.Code != scenario.want {
			t.Fatalf("got %d want %d", result.Code, scenario.want)
		}
	}
	if calls != 1 {
		t.Fatalf("expected one forward, got %d", calls)
	}
	confirmation = `{"accepted":false}`
	if result := call(service, "POST", path, clean); result.Code != 503 {
		t.Fatal("an unconfirmed write was accepted")
	}
	code = 429
	if result := call(service, "POST", path, clean); result.Code != 429 {
		t.Fatal("retryable quota status was lost")
	}
}
