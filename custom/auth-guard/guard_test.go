package main

import (
	"fmt"
	"io"
	"net/http"
	"net/http/httptest"
	"strings"
	"sync"
	"testing"
)

const office = "192.0.2.7"

func run(l *limiter, name, ip string, when int64, res result) int64 {
	ids := l.keys(name, ip)
	wait := l.begin(ids, when)
	if wait == 0 {
		l.finish(ids, when, res)
	}
	return wait
}
func TestIsolationAndExpiry(t *testing.T) {
	l := newLimiter()
	for i := int64(0); i < 5; i++ {
		if run(l, "Person", office, i, failed) != 0 {
			t.Fatal("early")
		}
	}
	if run(l, "  pERSON ", office, 5, passed) != 299 {
		t.Fatal("cooldown")
	}
	for i := 0; i < 50; i++ {
		if run(l, fmt.Sprint("colleague", i), office, 5, passed) != 0 {
			t.Fatal("neighbor")
		}
	}
	if run(l, "person", office, 303, neutral) != 1 || run(l, "person", office, 304, passed) != 0 {
		t.Fatal("expiry")
	}
	if run(l, "person", office, 305, passed) != 0 {
		t.Fatal("release")
	}
}
func TestSuccessfulResetAndNoInfraPenalty(t *testing.T) {
	l := newLimiter()
	for _, res := range []result{failed, failed, failed, failed, neutral, neutral, passed, failed, failed, failed, failed, passed} {
		if run(l, "user", office, 10, res) != 0 {
			t.Fatal("unexpected limit")
		}
	}
	if run(l, "user", office, 690, failed) != 0 {
		t.Fatal("stale failure")
	}
	l.sweep(1350)
	if len(l.entries) != 0 {
		t.Fatal("cleanup")
	}
}
func TestAggregate(t *testing.T) {
	l := newLimiter()
	for i := 1; i <= 12; i++ {
		if run(l, "one", fmt.Sprintf("192.0.2.%d", i), 2, failed) != 0 {
			t.Fatal("too soon")
		}
	}
	if run(l, "one", "192.0.2.44", 3, passed) != 59 {
		t.Fatal("overall")
	}
	if run(l, "one", "192.0.2.44", 62, passed) != 0 {
		t.Fatal("expired")
	}
	if run(l, "one", "192.0.2.44", 63, failed) != 0 {
		t.Fatal("reset")
	}
	l = newLimiter()
	for i := 1; i <= 20; i++ {
		if run(l, fmt.Sprint("person", i), office, 1, failed) != 0 {
			t.Fatal("too soon")
		}
	}
	if run(l, "new", office, 2, passed) != 9 || run(l, "new", office, 11, passed) != 0 {
		t.Fatal("brief source backoff")
	}
	if run(l, "other", office, 12, passed) != 0 {
		t.Fatal("valid traffic")
	}
}
func TestOneIdentifierInflight(t *testing.T) {
	l := newLimiter()
	ids := l.keys("person", office)
	for i := 0; i < 5; i++ {
		if l.begin(ids, 1) != 0 {
			t.Fatal("early")
		}
	}
	if l.begin(ids, 1) != 1 {
		t.Fatal("in flight")
	}
	for i := 0; i < 5; i++ {
		l.finish(ids, 2, passed)
	}
	if len(l.entries) != 0 {
		t.Fatal("state leak")
	}
}
func TestBodyClassifier(t *testing.T) {
	if loginID([]byte("{\"username\":\"  test \"}")) != "test" {
		t.Fatal("id")
	}
	for _, s := range []string{"{}", "{\"username\":\"x\",\"USERNAME\":\"y\"}", "null", "{\"username\":\"\"}", "malformed"} {
		if loginID([]byte(s)) != "" {
			t.Fatal("invalid input")
		}
	}
	for _, c := range []struct {
		code int
		b    string
		want result
	}{
		{200, "{\"success\":false}", failed}, {200, "{\"success\":true}", passed}, {429, "", neutral}, {502, "", neutral}, {200, "{}", neutral}, {401, "", failed}, {200, "not-json", neutral},
	} {
		if classify(c.code, []byte(c.b)) != c.want {
			t.Errorf("code %d", c.code)
		}
	}
}

// An in-process stub is the only transport used in this test. No sockets,
// real credentials, accounts or actual upstream endpoints are used.
type stub struct{ t *testing.T }

func (s stub) RoundTrip(req *http.Request) (*http.Response, error) {
	b, _ := io.ReadAll(req.Body)
	req.Body.Close()
	if req.URL.Host != upstream || req.Host != host || req.URL.Path != path || req.Header.Get("X-Forwarded-For") != office || req.Header.Get("X-Forwarded-Proto") != "https" || loginID(b) == "" {
		s.t.Error("forwarding")
	}
	h := make(http.Header)
	h.Add("Content-Type", "application/json")
	h.Add("Set-Cookie", "example=sample; HttpOnly; Secure")
	h.Add("Set-Cookie", "other=sample; Secure")
	return &http.Response{StatusCode: 200, Body: io.NopCloser(strings.NewReader("{\"success\":true}")), Header: h, ContentLength: -1}, nil
}
func sample(n int) *http.Request {
	r := httptest.NewRequest("POST", "https://"+host+path, strings.NewReader(fmt.Sprintf("{\"username\":\"name%d\"}", n)))
	r.Header.Set("X-Real-IP", office)
	r.Header.Set("Content-Type", "application/json")
	return r
}
func TestSharedNetworkInMemory(t *testing.T) {
	g := guard{l: newLimiter(), clock: func() int64 { return 100 }, slots: make(chan struct{}, 6), transport: stub{t}}
	var wg sync.WaitGroup
	for i := 0; i < 50; i++ {
		wg.Add(1)
		go func(n int) {
			defer wg.Done()
			w := httptest.NewRecorder()
			g.ServeHTTP(w, sample(n))
			if w.Code != 200 || w.Body.String() != "{\"success\":true}" || len(w.Header().Values("Set-Cookie")) != 2 || w.Header().Get("Cache-Control") != "no-store" {
				t.Error("login flow")
			}
		}(i)
	}
	wg.Wait()
	if len(g.l.entries) != 0 {
		t.Fatal("unneeded entries")
	}
	for i := 0; i < 5; i++ {
		run(g.l, "name1", office, 99, failed)
	}
	w := httptest.NewRecorder()
	g.ServeHTTP(w, sample(1))
	if w.Code != 429 || w.Header().Get("Retry-After") != "299" {
		t.Fatal("retry header")
	}
	w = httptest.NewRecorder()
	g.ServeHTTP(w, sample(2))
	if w.Code != 200 {
		t.Fatal("other user")
	}
	w = httptest.NewRecorder()
	r := sample(2)
	r.URL.Path = "/"
	g.ServeHTTP(w, r)
	if w.Code != 404 {
		t.Fatal("private path handling")
	}
}
