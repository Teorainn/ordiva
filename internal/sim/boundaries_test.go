package sim

import (
	"reflect"
	"strings"
	"testing"
)

func TestPursuitAndRouteStayInsideKnowledge(t *testing.T) {
	w, err := New("sight", Spec{Mode: "lab", Players: 2, Scenario: "duel"})
	if err != nil {
		t.Fatal(err)
	}
	a, b := w.Occupant(w.crossingStarts()[0]), w.Occupant(w.crossingStarts()[1])
	if r := w.Command("p1", Command{Op: "assign", Mode: "attack", Actor: a.ID, Target: b.ID}, false); !r.OK {
		t.Fatal(r)
	}
	b.At = w.RoomCenter(1).Add(Pos{-2, -2})
	if w.visibleAt("p1", b.At) {
		t.Fatal("fixture")
	}
	w.Step()
	if !a.Hold || a.Order != nil || a.At != w.crossingStarts()[0] || !strings.Contains(a.Why, "失去") {
		t.Fatal("tracking invisible target", a)
	}
	w2 := w.Clone()
	// Unseen enemies and obstacles must not affect proposed path, even its visible prefix.
	w2.Units[b.ID].At = w.RoomCenter(1).Add(Pos{-1, 0})
	w2.cell(w.RoomCenter(1)).Values[Rock] = 2
	dest := w.RoomCenter(1).Add(Pos{3, 0})
	if !reflect.DeepEqual(w.plannedRoute(a, a.At, dest, 0), w2.plannedRoute(w2.Units[a.ID], a.At, dest, 0)) {
		t.Fatal("unseen data steered planning")
	}
}

func TestTransferNeverRevealsEnemyLedger(t *testing.T) {
	w, err := New("ledger", Spec{Mode: "lab", Players: 2, Scenario: "duel"})
	if err != nil {
		t.Fatal(err)
	}
	a, b := w.Occupant(w.crossingStarts()[0]), w.Occupant(w.crossingStarts()[1])
	b.At = w.crossingTarget()
	b.Bag[Money] = 998
	cmd := Intent{Player: "p1", Cmd: Command{Op: "deposit", Actor: a.ID, Target: b.ID, Amount: 3}}
	if v := w.transfer(cmd); v.OK || strings.Contains(v.Message, "只能再放") {
		t.Fatal(v)
	}
	cmd.Cmd.Amount = 1
	if !w.transfer(cmd).OK {
		t.Fatal("adjacent delivery rejected")
	}
	for j := 0; j < 2; j++ {
		events := w.View(Viewer{Player: "p1"}).Events
		last := events[len(events)-1]
		if last.OtherBefore != nil || last.OtherAfter != nil || last.After[Money] != 48 {
			t.Fatal("private ledger exposed", last)
		}
		delete(w.Units, b.ID)
	}
}

func TestLocalBindingAndCardChecksBeforeCommit(t *testing.T) {
	w, err := New("binding", Spec{Mode: "lab", Players: 2, Scenario: "root"})
	if err != nil {
		t.Fatal(err)
	}
	h := w.Units["world"]
	h.Intercept = false
	a := w.Occupant(h.At)
	a.Owner = "p2"
	w.Tick++
	attempt := Intent{Player: "p2", Cmd: Command{Op: "invade", Actor: a.ID, Target: h.ID}}
	before := a.Bag.Clone()
	good := w.Cards["local"]
	bad := good
	bad.When = Expr{Op: "gt", Field: "balance", N: 999}
	w.Cards["local"] = bad
	if w.Validate() == nil || w.invade(attempt).OK || !h.Active() || !reflect.DeepEqual(before, a.Bag) || len(w.Binds) != 1 {
		t.Fatal("local validation bypass")
	}
	w.Cards["local"] = good
	if !w.invade(attempt).OK || h.Active() || h.Bag["核心稳定度"] != 0 {
		t.Fatal("failed valid local action")
	}
	p := w.Players["p2"]
	quota := p.Chip
	if w.load(Intent{Player: "p2", Cmd: Command{Actor: h.Invader, Cards: []string{TickCard}}}).OK || p.Chip != quota {
		t.Fatal("replaced local program by clock")
	}
	if err := w.Validate(); err != nil {
		t.Fatal(err)
	}
}

func TestBlockedDeliveryWakesWithoutDuplicateCharges(t *testing.T) {
	w := fixture(t, "tutorial")
	h, u := w.Core(0), w.Units["u1"]
	w.Advance(5, true)
	h.Bag[Money] = 990
	w.Advance(20, true)
	if !u.Returning || u.Cargo != 50 || u.Bag[Money] != 53 || w.Stats["拒绝"] != 1 {
		t.Fatalf("blocked order %#v %v", u, w.Stats)
	}
	h.Bag[Money] = 900
	w.Step()
	if u.Trips != 1 || h.Bag[Money] != 950 || u.Cargo != 0 || u.Bag[Money] != 2 {
		t.Fatal("didn't resume exact order")
	}
}

func TestNewWorldParametersNeverLeak(t *testing.T) {
	a, err := New("exp", Spec{Mode: "practice", Initial: 500, Fee: 2, Amount: 25, Period: 7, Upkeep: 3, MaintainEvery: 14, GrantEvery: 35, ChipGrant: 11, TokenGrant: 3, GenFee: 5, LoadFee: 3})
	if err != nil {
		t.Fatal(err)
	}
	res := a.produce(Intent{Player: "p1", Cmd: Command{Op: "produce", Actor: "h1", Kind: "courier", At: a.Core(0).At.Add(Pos{1, 0}), Amount: 18}})
	if !res.OK || res.Cost != 2 || res.Chip != 6 || a.Core(0).Bag[Money] != 420 {
		t.Fatal(res)
	}
	a.Advance(6, true)
	if a.Units["u1"].Bag[Money] != 6 || a.Core(0).Bag[Money] != 470 {
		t.Fatal("custom fee ignored")
	}
	a.Advance(14, true)
	if a.Config.GrantEvery != 35 || a.Config.GenFee != 5 || a.Config.ChipGrant != 11 || a.Config.TokenGrant != 3 || a.Units["world"].Bag[Money] != 897 {
		t.Fatal(a.Config)
	}
	other := fixture(t, "tutorial")
	if other.Config != Defaults() {
		t.Fatal("experiment leaked")
	}
	for _, spec := range []Spec{{Mode: "lab", Fee: 6}, {Mode: "lab", Amount: 1, Upkeep: 50}, {Mode: "tutorial", LoadFee: 11}, {Mode: "network", GrantEvery: -1}} {
		if _, err := New("bad", spec); err == nil {
			t.Fatal("invalid parameters", spec)
		}
	}
}
