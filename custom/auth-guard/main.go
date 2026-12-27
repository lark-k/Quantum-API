package main

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"io"
	"log"
	"net"
	"net/http"
	"net/http/httputil"
	"net/netip"
	"os"
	"os/signal"
	"strconv"
	"strings"
	"syscall"
	"time"
)

const socket = "/run/newapi-auth-guard/login.sock"
const path = "/api/user/login"
const host = "192.0.2.10"
const upstream = "127.0.0.1:13000"
const maxInput = 32 << 10
const maxOutput = 256 << 10

// Inspect only the login identifier. Let New API handle all credential checks.
type identifier struct {
	value string
	seen  bool
}

func (id *identifier) UnmarshalJSON(b []byte) error {
	if id.seen {
		return errors.New("ambiguous login identifier")
	}
	id.seen = true
	return json.Unmarshal(b, &id.value)
}
func loginID(b []byte) string {
	var input struct{ Username identifier }
	if json.Unmarshal(b, &input) != nil || !input.Username.seen {
		return ""
	}
	name := strings.TrimSpace(input.Username.value)
	if len(name) > 512 || strings.ContainsRune(name, 0) {
		return ""
	}
	return name
}
func classify(code int, b []byte) result {
	if code == 401 || code == 403 {
		return failed
	}
	if code != 200 {
		return neutral
	}
	var reply struct{ Success *bool }
	if json.Unmarshal(b, &reply) != nil || reply.Success == nil {
		return neutral
	}
	if *reply.Success {
		return passed
	}
	return failed
}
func deny(w http.ResponseWriter, code int, seconds int64, msg string) {
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	w.Header().Set("Cache-Control", "no-store")
	if seconds > 0 {
		w.Header().Set("Retry-After", strconv.FormatInt(seconds, 10))
	}
	w.WriteHeader(code)
	_ = json.NewEncoder(w).Encode(map[string]any{"success": false, "message": msg})
}

type guard struct {
	l         *limiter
	clock     func() int64
	transport http.RoundTripper
	slots     chan struct{}
}

func (g *guard) ServeHTTP(w http.ResponseWriter, r *http.Request) {
	if r.Method != "POST" || r.URL.Path != path || r.Host != host {
		deny(w, 404, 0, "请求路径无效")
		return
	}
	addr, err := netip.ParseAddr(r.Header.Get("X-Real-IP"))
	if err != nil || addr.Zone() != "" || r.Header.Get("Content-Encoding") != "" {
		deny(w, 400, 0, "请求格式无效")
		return
	}
	ip := addr.Unmap().String()
	select {
	case g.slots <- struct{}{}:
		defer func() { <-g.slots }()
	case <-r.Context().Done():
		return
	case <-time.After(6 * time.Second):
		deny(w, 503, 3, "登录服务繁忙，请稍后再试")
		return
	}
	payload, err := io.ReadAll(http.MaxBytesReader(w, r.Body, maxInput))
	if err != nil {
		deny(w, 400, 0, "登录请求无效")
		return
	}
	name := loginID(payload)
	if name == "" {
		clear(payload)
		deny(w, 400, 0, "请检查登录信息")
		return
	}
	ids := g.l.keys(name, ip)
	if wait := g.l.begin(ids, g.clock()); wait > 0 {
		clear(payload)
		deny(w, 429, wait, "登录尝试过于频繁，请在 "+strconv.FormatInt(wait, 10)+" 秒后重试")
		return
	}
	outcome := neutral
	defer func() { g.l.finish(ids, g.clock(), outcome) }()
	ctx, cancel := context.WithTimeout(r.Context(), 12*time.Second)
	defer cancel()
	req := r.Clone(ctx)
	// The HTTP transport owns the body until it has finished reading it.
	// Never reuse the request buffer across connections.
	req.Body = io.NopCloser(bytes.NewReader(payload))
	req.ContentLength = int64(len(payload))
	req.TransferEncoding = nil
	proxy := httputil.ReverseProxy{
		Transport: g.transport,
		ErrorLog:  log.New(io.Discard, "", 0),
		Rewrite: func(pr *httputil.ProxyRequest) {
			out := pr.Out
			out.URL.Scheme = "http"
			out.URL.Host = upstream
			out.Host = host
			out.URL.Path = path
			out.URL.RawPath = ""
			out.URL.User = nil
			out.URL.Opaque = ""
			out.Header = make(http.Header)
			for _, k := range []string{"User-Agent", "Accept", "Accept-Language", "Origin", "Referer", "Cookie", "Content-Type", "X-Requested-With"} {
				for _, v := range pr.In.Header.Values(k) {
					out.Header.Add(k, v)
				}
			}
			out.Header.Set("X-Real-IP", ip)
			out.Header.Set("X-Forwarded-For", ip)
			out.Header.Set("X-Forwarded-Host", host)
			out.Header.Set("X-Forwarded-Proto", "https")
			out.Header.Set("X-Forwarded-Port", "443")
			out.Header.Set("Accept-Encoding", "identity")
			out.Trailer = nil
		},
		ModifyResponse: func(resp *http.Response) error {
			b, readErr := io.ReadAll(io.LimitReader(resp.Body, maxOutput+1))
			resp.Body.Close()
			if readErr != nil || len(b) > maxOutput || resp.StatusCode == 101 {
				return errors.New("unexpected login response")
			}
			outcome = classify(resp.StatusCode, b)
			resp.Body = io.NopCloser(bytes.NewReader(b))
			resp.Header.Set("Cache-Control", "no-store")
			return nil
		},
		ErrorHandler: func(w http.ResponseWriter, _ *http.Request, _ error) {
			deny(w, 502, 3, "登录服务暂时不可用，请稍后再试")
		},
	}
	proxy.ServeHTTP(w, req)
}
func main() {
	if err := os.Remove(socket); err != nil && !os.IsNotExist(err) {
		log.Fatal("socket cleanup failed")
	}
	ln, err := net.Listen("unix", socket)
	if err != nil {
		log.Fatal("private listener unavailable")
	}
	if err = os.Chmod(socket, 0660); err != nil {
		log.Fatal("private listener permissions")
	}
	anchor := time.Now()
	g := guard{l: newLimiter(), clock: func() int64 { return int64(time.Since(anchor) / time.Second) }, slots: make(chan struct{}, 6),
		transport: &http.Transport{
			DialContext:  (&net.Dialer{Timeout: 3 * time.Second, KeepAlive: 20 * time.Second}).DialContext,
			MaxIdleConns: 6, MaxIdleConnsPerHost: 6, IdleConnTimeout: 15 * time.Second, ResponseHeaderTimeout: 10 * time.Second,
			DisableCompression: true, MaxResponseHeaderBytes: 64 << 10,
		},
	}
	srv := http.Server{Handler: &g, ReadHeaderTimeout: 5 * time.Second, ReadTimeout: 10 * time.Second, WriteTimeout: 22 * time.Second,
		IdleTimeout: 15 * time.Second, MaxHeaderBytes: 32 << 10, ErrorLog: log.New(io.Discard, "", 0)}
	ctx, stop := signal.NotifyContext(context.Background(), syscall.SIGTERM, syscall.SIGINT)
	defer stop()
	done := make(chan struct{})
	go func() {
		ticker := time.NewTicker(time.Minute)
		defer ticker.Stop()
		for {
			select {
			case <-ctx.Done():
				drain, cancel := context.WithTimeout(context.Background(), 15*time.Second)
				_ = srv.Shutdown(drain)
				cancel()
				close(done)
				return
			case <-ticker.C:
				g.l.mu.Lock()
				g.l.sweep(g.clock())
				n := g.l.refused
				g.l.refused = 0
				g.l.mu.Unlock()
				if n > 0 {
					log.Printf("login throttles in past minute: %d", n)
				}
			}
		}
	}()
	log.Print("login limiter ready on private socket")
	if err = srv.Serve(ln); err != nil && !errors.Is(err, http.ErrServerClosed) {
		log.Fatal("listener failed")
	}
	<-done
}
