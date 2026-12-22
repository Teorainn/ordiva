//go:build !js

package host

import (
	"encoding/json"
	"fmt"
	"reflect"
	"testing"
	"time"

	"ordiva/internal/sim"
)

func testServer(t *testing.T, dir string, now *int64) (*Server, string) {
	t.Helper()
	s, err := Start(dir, func() int64 { return *now })
	if err != nil {
		t.Fatal(err)
	}
	return s, s.NewHost()
}

func TestLargeCommitNoAuditGaps(t *testing.T) {
	dir := t.TempDir()
	now := int64(18000)
	s, _ := testServer(t, dir, &now)
	a := s.worlds[s.active]
	old := a.World.Seq
	b := copyState(a)
	for n := 0; n < 1749; n++ {
		b.World.Log(sim.Event{OK: true, Owner: "p1", Action: "批次检查", Reason: fmt.Sprint(n)})
	}
	if err := s.store.save(b, nil, false, old, true); err != nil {
		t.Fatal(err)
	}
	if len(b.World.Events) > 512 || b.World.Events[0].Seq != b.World.Seq-511 {
		t.Fatal("unbounded or truncated window")
	}
	var minSeq, maxSeq, count int
	err := s.store.db.QueryRow("SELECT MIN(seq),MAX(seq),COUNT(*) FROM audit WHERE world=?", s.active).Scan(&minSeq, &maxSeq, &count)
	if err != nil || minSeq != 1 || maxSeq != count || count != old+1749 {
		t.Fatal(minSeq, maxSeq, count, err)
	}
	if err = s.Close(); err != nil {
		t.Fatal(err)
	}
	s, _ = testServer(t, dir, &now)
	defer s.Close()
	if w := s.worlds[s.active].World; len(w.Events) != 512 || w.Events[511].Seq != count {
		t.Fatal("incorrectly restored recent ledger")
	}
}

func TestFinalReceiptSurvivesRestart(t *testing.T) {
	dir := t.TempDir()
	now := int64(10000)
	s, k := testServer(t, dir, &now)
	id := s.active
	play := Request{World: id, ID: "livecase0", Cmd: sim.Command{Op: "play"}}
	if !s.Act(k, play).OK {
		t.Fatal("play")
	}
	// The first courier must deliver before the base can afford another.
	now += 6000
	req := Request{World: id, ID: "payment_after_rejoin", Cmd: sim.Command{Op: "produce", Actor: "h1", Kind: "courier", At: s.worlds[id].World.Core(0).At.Add(sim.Pos{X: -1})}}
	// Deliver before the initial HTTP acknowledgment, then lose the host.
	if res := s.Act(k, req); !res.Queued {
		t.Fatal(res)
	}
	if err := s.Close(); err != nil {
		t.Fatal(err)
	}
	now += 1000
	s, k = testServer(t, dir, &now)
	res := s.Act(k, req)
	if !res.OK || res.ID != "u2" || res.Queued || res.Chip != 4 || res.Cost != 1 || res.Request != req.ID || res.Seq == 0 {
		t.Fatal(res)
	}
	if len(s.worlds[id].World.Results) != 0 {
		t.Fatal("old results retained in world")
	}
	if err := s.Close(); err != nil {
		t.Fatal(err)
	}
	s, k = testServer(t, dir, &now)
	defer s.Close()
	if next := s.Act(k, req); next != res || s.worlds[id].World.Counter != 2 {
		t.Fatal("receipt lost", next)
	}
}

func TestMockReceiptAndRevokedScan(t *testing.T) {
	dir := t.TempDir()
	now := int64(10000)
	s, k := testServer(t, dir, &now)
	id := s.active
	request := Request{World: id, ID: "generate000", Cmd: sim.Command{Op: "generate", Mode: "mock", Actor: "u1", Goal: "有 30 就交回生产点，来源空了时有货也先回来"}}
	res := s.Act(k, request)
	if !res.OK || res.Card == "" || res.Token != 3 || res.Cached {
		t.Fatal(res)
	}
	if err := s.Close(); err != nil {
		t.Fatal(err)
	}
	s, k = testServer(t, dir, &now)
	defer s.Close()
	if dup := s.Act(k, request); dup != res {
		t.Fatal("duplicate lost card", dup)
	}
	request.ID = "generate001"
	if hit := s.Act(k, request); !hit.Cached || hit.Card != res.Card || hit.Token != 0 || !hit.OK {
		t.Fatal("cache miss", hit)
	}
	w := s.worlds[id].World
	u := w.Units["u1"]
	u.Cards = append(u.Cards, "scan")
	scan := Request{World: id, ID: "readtick01", Cmd: sim.Command{Op: "scan", Name: "tick", Actor: u.ID, At: u.At}}
	if v := s.Act(k, scan); !v.OK {
		t.Fatal(v)
	}
	s.sessions[k].Debug = true
	if !s.Act(k, Request{World: id, ID: "hidetick01", Cmd: sim.Command{Op: "hideTick", Enable: true}}).OK {
		t.Fatal("hide")
	}
	if v := s.Act(k, scan); v.OK {
		t.Fatal("hidden clock leaked on retry", v)
	}
}

func TestLateOrdersAndCatchup(t *testing.T) {
	now := int64(10000)
	s, k := testServer(t, t.TempDir(), &now)
	defer s.Close()
	id := s.active
	for i, op := range []string{"play", "pause", "play"} {
		if !s.Act(k, Request{World: id, ID: fmt.Sprintf("clockcfg%d", i), Cmd: sim.Command{Op: op}}).OK {
			t.Fatal(op)
		}
		now += 400
	}
	// Two running intervals total 0.8s, leaving 0.2s before the first step.
	now += 200
	if !s.Act(k, Request{World: id, ID: "holdunit1", Cmd: sim.Command{Actor: "u1", Op: "assign", Mode: "hold"}}).OK {
		t.Fatal("hold")
	}
	a := s.worlds[id]
	if a.World.Tick != 1 || a.World.Units["u1"].At != a.World.Core(0).At.Add(sim.Pos{X: 2}) {
		t.Fatal("command reached back in time", a.World.Tick)
	}
	now += 300000
	pause := Request{World: id, ID: "pausecmd1", Cmd: sim.Command{Op: "pause"}}
	if s.Act(k, pause).OK || s.worlds[id].Backlog == 0 {
		t.Fatal("overdue ticks silently dropped")
	}
	if s.nextDelay(time.Second) >= time.Second {
		t.Fatal("offline replay did not accelerate")
	}
	for n := 0; n < 3; n++ {
		s.advanceLocked()
	}
	if !s.Act(k, pause).OK || s.worlds[id].World.Tick != 301 || s.worlds[id].Backlog != 0 {
		t.Fatal("failed to catch up")
	}
	if s.nextDelay(time.Second) != time.Second {
		t.Fatal("did not return to idle rate")
	}
}

// Replay the actual client request rather than merely replaying the same
// initial state. A restart in the middle forces a durable receipt lookup.
func TestDuplicateWorldActions(t *testing.T) {
	for _, op := range []string{"move", "break", "attack", "deposit", "craft"} {
		for _, balance := range []int{0, 1, 2} {
			t.Run(fmt.Sprintf("%s/%d", op, balance), func(t *testing.T) {
				dir := t.TempDir()
				now := int64(20000)
				s, k := testServer(t, dir, &now)
				defer func() { s.Close() }()
				if r := s.Act(k, Request{World: s.active, ID: "make_trial", Cmd: sim.Command{Op: "create"}, Spec: sim.Spec{Mode: "practice", Initial: 600, Seed: 731}}); !r.OK {
					t.Fatal(r)
				}
				id := s.active
				if r := s.Act(k, Request{World: id, ID: "make_scout", Cmd: sim.Command{Op: "produce", Actor: "h1", Kind: "scout", At: sim.Pos{X: -1, Y: -2}}}); !r.OK {
					t.Fatal(r)
				}
				w := s.worlds[id].World
				u, h := w.Units["u1"], w.Units["h1"]
				u.Hold = true
				u.Bag[sim.Money] = balance
				cmd := sim.Command{Actor: u.ID, Op: op}
				switch op {
				case "move":
					cmd.At = sim.Pos{X: 0, Y: -2}
				case "break":
					u.At = sim.Pos{X: -3, Y: -3}
					cmd.At = sim.Pos{X: -3, Y: -4}
				case "attack":
					u.At = sim.Pos{X: 1, Y: -4}
					cmd.Target = w.Occupant(sim.Pos{X: 1, Y: -5}).ID
				case "deposit":
					u.Bag[sim.Wood] = 1
					cmd.Target, cmd.Item, cmd.Amount = h.ID, sim.Wood, 1
				case "craft":
					h.Bag[sim.Wood] = 1
					h.Bag[sim.Money] = balance
					cmd.Actor, cmd.Name = h.ID, "回收木材"
				}
				if err := w.Validate(); err != nil {
					t.Fatal(err)
				}
				req := Request{ID: "repeat_action_1", Cmd: cmd, World: id}
				first := s.Act(k, req)
				if first.OK != (balance >= 1) || first.Cost != min(balance, 1) || first.Queued {
					t.Fatal(first)
				}
				after := s.worlds[id].World
				raw, _ := json.Marshal(after)
				for n := 0; n < 3; n++ {
					if n == 1 {
						if err := s.Close(); err != nil {
							t.Fatal(err)
						}
						s, k = testServer(t, dir, &now)
					}
					if next := s.Act(k, req); !reflect.DeepEqual(first, next) {
						t.Fatal("different acknowledgment", first, next)
					}
					changed := req
					changed.Cmd.Amount++
					if s.Act(k, changed).OK {
						t.Fatal("receipt accepted changed parameters")
					}
					again, _ := json.Marshal(s.worlds[id].World)
					if string(again) != string(raw) {
						t.Fatal("duplicate mutated world")
					}
				}
				if op == "craft" && balance > 0 {
					req.ID = "repeat_action_2"
					if s.Act(k, req).OK || s.worlds[id].World.Units["h1"].Bag[sim.Money] != balance+8 {
						t.Fatal("recycled twice")
					}
				}
			})
		}
	}
}
