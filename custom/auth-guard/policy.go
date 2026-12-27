package main

import (
	"crypto/hmac"
	"crypto/rand"
	"crypto/sha256"
	"strings"
	"sync"
)

// Durations are seconds from the process's monotonic start time.
// A source-specific pause expires without extension from rejected requests.
// A busy shared network only gets a short backoff after many actual failures.
type rule struct {
	threshold       int
	lookback, pause int64
	clearOnSuccess  bool
}

var rules = [3]rule{
	{5, 600, 300, true},  // account and address
	{12, 600, 60, true},  // account across all addresses
	{20, 300, 10, false}, // many failed accounts from one address
}

const maxEntries = 8192

type key [32]byte
type entry struct {
	failed       []int64
	blockedUntil int64
	pending      int
}
type limiter struct {
	mu        sync.Mutex
	salt      [32]byte
	entries   map[key]*entry
	lastSweep int64
	refused   int
}

func newLimiter() *limiter {
	l := &limiter{entries: make(map[key]*entry)}
	rand.Read(l.salt[:])
	return l
}
func (l *limiter) keys(name, addr string) [3]key {
	name = strings.ToLower(strings.TrimSpace(name))
	var ids [3]key
	for i, s := range []string{"pair\x00" + addr + "\x00" + name, "account\x00" + name, "address\x00" + addr} {
		h := hmac.New(sha256.New, l.salt[:])
		h.Write([]byte(s))
		h.Sum(ids[i][:0])
	}
	return ids
}
func (e *entry) trim(now, window int64) {
	n := 0
	for n < len(e.failed) && e.failed[n] <= now-window {
		n++
	}
	if n > 0 {
		e.failed = e.failed[:copy(e.failed, e.failed[n:])]
	}
}
func (l *limiter) sweep(now int64) {
	if now-l.lastSweep < 30 {
		return
	}
	for id, e := range l.entries {
		if e.pending == 0 && e.blockedUntil <= now && (len(e.failed) == 0 || e.failed[len(e.failed)-1] <= now-600) {
			delete(l.entries, id)
		}
	}
	l.lastSweep = now
}

// Count outstanding checks against the account thresholds. Do not extend a
// pause or record additional failures for rejected or queued requests.
func (l *limiter) begin(ids [3]key, now int64) int64 {
	l.mu.Lock()
	defer l.mu.Unlock()
	l.sweep(now)
	missing := 0
	var retry int64
	for i, id := range ids {
		e := l.entries[id]
		if e == nil {
			missing++
			continue
		}
		e.trim(now, rules[i].lookback)
		if e.blockedUntil > now {
			retry = max(retry, e.blockedUntil-now)
		}
		if e.pending+len(e.failed) >= rules[i].threshold {
			retry = max(retry, 1)
		}
	}
	if len(l.entries)+missing > maxEntries {
		retry = max(retry, 30)
	}
	if retry > 0 {
		l.refused++
		return retry
	}
	for _, id := range ids {
		if l.entries[id] == nil {
			l.entries[id] = &entry{}
		}
		l.entries[id].pending++
	}
	return 0
}

type result int

const (
	neutral result = iota
	passed
	failed
)

func (l *limiter) finish(ids [3]key, now int64, outcome result) {
	l.mu.Lock()
	defer l.mu.Unlock()
	for i, id := range ids {
		e := l.entries[id]
		rule := rules[i]
		e.pending--
		e.trim(now, rule.lookback)
		switch outcome {
		case passed:
			if rule.clearOnSuccess {
				e.failed = nil
				e.blockedUntil = 0
			}
		case failed:
			e.failed = append(e.failed, now)
			if len(e.failed) >= rule.threshold {
				e.blockedUntil = now + rule.pause
				if i == 0 {
					e.failed = nil
				} else {
					e.failed = e.failed[1:]
				}
			}
		}
		if e.pending == 0 && len(e.failed) == 0 && e.blockedUntil <= now {
			delete(l.entries, id)
		}
	}
}
