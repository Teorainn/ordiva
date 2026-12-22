//go:build !js

package host

import (
	"bytes"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"strings"
	"sync"
	"testing"

	"ordiva/internal/sim"
)

func TestSaveResumeAndReceipts(t *testing.T) {
	dir := t.TempDir()
	now := int64(20000)
	clock := func() int64 { return now }
	s, err := Start(dir, clock)
	if err != nil {
		t.Fatal(err)
	}
	k := s.NewHost()
	id := s.active
	act := func(n string, c sim.Command) sim.Result {
		r := s.Act(k, Request{World: id, ID: n, Cmd: c})
		if !r.OK {
			t.Fatal(n, r)
		}
		return r
	}
	act("play1234", sim.Command{Op: "play"})
	now = 23800
	s.advanceLocked()
	if s.worlds[id].World.Units["u1"].Cargo != 50 {
		t.Fatal("no cargo")
	}
	if err = s.Close(); err != nil {
		t.Fatal(err)
	}
	now = 26000
	s, err = Start(dir, clock)
	if err != nil {
		t.Fatal(err)
	}
	k = s.NewHost()
	w := s.worlds[id].World
	if w.Tick != 6 || w.Units["h1"].Bag[sim.Money] != 81 || w.Units["u1"].Bag[sim.Money] != 2 {
		t.Fatalf("reload %#v", w.Units["u1"])
	}
	act("pause123", sim.Command{Op: "pause"})
	c := sim.Command{Op: "produce", Actor: "h1", Kind: "courier", At: w.Core(0).At.Add(sim.Pos{X: -1})}
	a := act("order123", c)
	before := s.worlds[id].World.Core(0).Bag[sim.Money]
	if a.ID != "u2" {
		t.Fatal(a)
	}
	s.Close()
	s, err = Start(dir, clock)
	if err != nil {
		t.Fatal(err)
	}
	defer s.Close()
	k = s.NewHost()
	if b := act("order123", c); b != a {
		t.Fatal(a, b)
	}
	c.Kind = "raider"
	if s.Act(k, Request{World: id, ID: "order123", Cmd: c}).OK {
		t.Fatal("different params")
	}
	if s.worlds[id].World.Core(0).Bag[sim.Money] != before || s.worlds[id].World.Counter != 2 {
		t.Fatal("double debit")
	}
}
func TestSameRequestConcurrency(t *testing.T) {
	s, err := Start(t.TempDir(), nil)
	if err != nil {
		t.Fatal(err)
	}
	defer s.Close()
	k := s.NewHost()
	r := Request{World: s.active, ID: "dup12345", Cmd: sim.Command{Op: "step", Amount: 6}}
	var wg sync.WaitGroup
	for j := 0; j < 20; j++ {
		wg.Add(1)
		go func() {
			defer wg.Done()
			if !s.Act(k, r).OK {
				t.Error("refused")
			}
		}()
	}
	wg.Wait()
	if s.worlds[s.active].World.Tick != 6 {
		t.Fatal("replayed")
	}
}
func TestProjection(t *testing.T) {
	s, err := Start(t.TempDir(), nil)
	if err != nil {
		t.Fatal(err)
	}
	defer s.Close()
	host := s.NewHost()
	s.Act(host, Request{World: s.active, ID: "newgame1", Cmd: sim.Command{Op: "create"}, Spec: sim.Spec{Mode: "network", Players: 2}})
	s.LAN = &Party{World: s.active, ID: "example", Codes: map[string]string{"p2": "GOODCODE"}, Seats: map[string]string{}}
	guest, err := s.join(JoinRequest{Code: "GOODCODE"})
	if err != nil {
		t.Fatal(err)
	}
	if _, err = s.join(JoinRequest{Code: "GOODCODE"}); err == nil {
		t.Fatal("code reused")
	}
	handler := s.Handler(false)
	call := func(method, path, key, body string) *httptest.ResponseRecorder {
		r := httptest.NewRequest(method, path, bytes.NewBufferString(body))
		r.RemoteAddr = "192.168.1.9:9781"
		r.Header.Set("Authorization", "Bearer "+key)
		r.Header.Set("Content-Type", "application/json")
		out := httptest.NewRecorder()
		handler.ServeHTTP(out, r)
		return out
	}
	if call("GET", "/api/state", host, "").Code != 401 {
		t.Fatal("host from LAN")
	}
	for _, endpoint := range []string{"/api/state", "/api/report"} {
		out := call("GET", endpoint, guest, "")
		if out.Code != 200 || strings.Contains(out.Body.String(), "GOODCODE") || strings.Contains(out.Body.String(), host) {
			t.Fatal("leak", out.Code)
		}
		var p Snapshot
		if err = json.Unmarshal(out.Body.Bytes(), &p); err != nil {
			t.Fatal(err)
		}
		if p.Host || p.Game.Me.ID != "p2" || p.Game.Units["h1"].Bag != nil || p.Lobby.Codes != nil || len(p.Worlds) != 0 || p.Game.Spec != nil {
			t.Fatal("guest data leak")
		}
	}
	for _, key := range []string{guest, host} {
		if call("GET", "/api/interfaces", key, "").Code != http.StatusForbidden {
			t.Fatal("adapter list exposed over LAN")
		}
	}
	if call("POST", "/api/model", guest, "{}").Code == http.StatusOK {
		t.Fatal("model exposed")
	}
	if r := s.Act(guest, Request{ID: "viewer01", World: s.active, Cmd: sim.Command{Op: "viewer"}, Viewer: sim.Viewer{Player: "p1", Debug: true}}); r.OK {
		t.Fatal("observer elevated")
	}
	w := s.worlds[s.active].World
	req := Request{ID: "testprod1", World: s.active, Cmd: sim.Command{Op: "produce", Kind: "courier", Actor: "h2", At: w.Core(1).At.Add(sim.Pos{X: 1})}}
	b, _ := json.Marshal(req)
	// Lose the HTTP response, run the settlement, then reuse the ID.
	_ = call("POST", "/api/action", guest, string(b))
	st := s.worlds[s.active]
	st.AnchorMS -= 1000
	s.advanceLocked()
	var result sim.Result
	if err := json.Unmarshal(call("POST", "/api/action", guest, string(b)).Body.Bytes(), &result); err != nil || !result.OK || result.Queued || result.ID != "u1" {
		t.Fatal(result, err)
	}
	if s.worlds[s.active].World.Counter != 1 || s.worlds[s.active].World.Players["p2"].ChipSpent != 4 {
		t.Fatal("repeated production")
	}
}
func TestHostHasNoProviderEndpoint(t *testing.T) {
	s, err := Start(t.TempDir(), nil)
	if err != nil {
		t.Fatal(err)
	}
	defer s.Close()
	k := s.NewHost()
	for _, path := range []string{"/api/model", "/api/action"} {
		req := httptest.NewRequest("POST", path, strings.NewReader(`{"Endpoint":"https://example.invalid","Key":"dummy"}`))
		req.Header.Set("Authorization", "Bearer "+k)
		req.Header.Set("Content-Type", "application/json")
		out := httptest.NewRecorder()
		s.Handler(true).ServeHTTP(out, req)
		if out.Code < 400 || strings.Contains(out.Body.String(), "dummy") {
			t.Fatal("provider settings accepted", path, out.Code)
		}
	}
}

func TestHostChoosesOnlyLocalPrivateAdapters(t *testing.T) {
	now := int64(5000)
	s, key := testServer(t, t.TempDir(), &now)
	defer s.Close()
	handler := s.Handler(true)
	interfaces := func() int {
		r := httptest.NewRequest("GET", "/api/interfaces", nil)
		r.RemoteAddr = "127.0.0.1:39999"
		r.Header.Set("Authorization", "Bearer "+key)
		out := httptest.NewRecorder()
		handler.ServeHTTP(out, r)
		return out.Code
	}
	if interfaces() != 403 {
		t.Fatal("unexpected interface listing in tutorial")
	}
	if !s.Act(key, Request{World: s.active, ID: "openworld", Cmd: sim.Command{Op: "create"}, Spec: sim.Spec{Mode: "network", Players: 2}}).OK || interfaces() != 200 {
		t.Fatal("not available to Host")
	}
	for _, name := range []string{"0.0.0.0", "127.0.0.1", "192.0.2.1", "example.invalid"} {
		if s.Act(key, Request{World: s.active, ID: "startnet", Cmd: sim.Command{Op: "startLAN", Name: name}}).OK || s.LAN != nil {
			t.Fatal("accepted a non-private or arbitrary listen address")
		}
	}
}

func TestRandomTutorialSeedsReplay(t *testing.T) {
	seeds, positions := map[int64]bool{}, map[sim.Pos]bool{}
	for range 24 {
		s, err := Start(t.TempDir(), nil)
		if err != nil {
			t.Fatal(err)
		}
		w := s.worlds[s.active].World
		if err := s.Close(); err != nil {
			t.Fatal(err)
		}
		seeds[w.Spec.Seed], positions[w.Core(0).At] = true, true
		replay, err := createWorld(w.Spec)
		if err != nil || replay.Core(0).At != w.Core(0).At || replay.Core(0).Source != w.Core(0).Source || w.Spec.Seed == 0 {
			t.Fatal(w.Spec, err)
		}
		if w.Core(0).At.Dist(w.Center()) > 4 {
			t.Fatal("starting position too far from T4")
		}
		w.Advance(13, false)
		if w.Units["u1"].Trips != 2 || w.Core(0).Bag[sim.Money] != 124 {
			t.Fatal("broken tutorial", w.Spec)
		}
	}
	if len(seeds) < 2 || len(positions) < 2 {
		t.Fatal("initial tutorial start is fixed")
	}
}
