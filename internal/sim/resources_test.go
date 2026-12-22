package sim

import (
	"reflect"
	"testing"
)

func TestTokenChipCreditLifecycle(t *testing.T) {
	w := fixture(t, "tutorial")
	p, u, h := w.Players["p1"], w.Units["u1"], w.Core(0)
	balances := func(tokens, chips, credits int) {
		t.Helper()
		if p.Token != tokens || p.Chip != chips || h.Bag[Money] != credits {
			t.Fatalf("want %d Token, %d Chip, %d Credit; got %+v %v", tokens, chips, credits, p, h.Bag)
		}
	}
	balances(10, 6, 31)
	if p.Loaded != 2 || p.ChipSpent != 4 || p.TokenSpent != 0 {
		t.Fatal(*p)
	}
	cmd := Command{Op: "generate", Mode: "mock", Goal: "带回 30", Actor: u.ID}
	r := w.Command(p.ID, cmd, false)
	if !r.OK || r.Card == "" || r.Token != 3 || r.Chip != 0 || r.Cost != 0 {
		t.Fatal(r)
	}
	balances(7, 6, 31)
	if hit := w.Command(p.ID, cmd, false); !hit.Cached || hit.Token != 0 || hit.Chip != 0 || hit.Cost != 0 {
		t.Fatal(hit)
	}
	load := one(p.ID, Command{Op: "load", Actor: u.ID, Cards: []string{r.Card}})
	if r := w.load(load); !r.OK || r.Chip != 2 || r.Token != 0 || r.Cost != 0 {
		t.Fatal(r)
	}
	balances(7, 4, 31)
	if w.load(load).OK {
		t.Fatal("already loaded")
	}
	if !w.unload(one(p.ID, Command{Op: "unload", Actor: u.ID, Card: r.Card})).OK {
		t.Fatal("unload")
	}
	balances(7, 4, 31)
	if !w.load(load).OK {
		t.Fatal("reload")
	}
	balances(7, 2, 31)
	if p.TokenSpent != 3 || p.ChipSpent != 8 {
		t.Fatal("cumulative", *p)
	}
	w.Advance(6, false)
	balances(7, 2, 61)
	if u.Trips != 1 || u.Bag[Money] != 2 {
		t.Fatal("credit settlement", *u)
	}
	for j := 0; j < 300; j++ {
		w.Has(u, "haul")
		w.Hint(u)
	}
	balances(7, 2, 61)
	if err := w.Clone().Validate(); err != nil {
		t.Fatal(err)
	}
	if w.Stats["Token 支出"] != 3 || w.Stats["Chip 支出"] != 8 || w.Stats["行动费"] != 7 {
		t.Fatal(w.Stats)
	}
}

func TestEmptyBalancesNeverSubstitute(t *testing.T) {
	w := fixture(t, "tutorial")
	p, u, h := w.Players["p1"], w.Units["u1"], w.Core(0)
	p.Chip = 0
	cmd := Command{Op: "generate", Mode: "mock", Actor: u.ID, Goal: "带回 30"}
	made := w.Command(p.ID, cmd, false)
	prior := *p
	if !made.OK || p.Token != 7 {
		t.Fatal(made)
	}
	i := one(p.ID, Command{Op: "load", Actor: u.ID, Cards: []string{made.Card}})
	if w.load(i).OK || prior != *p || !reflect.DeepEqual(u.Cards, []string{"gather", "return"}) {
		t.Fatal("load without chips")
	}
	p.Chip, p.Token = 2, 0
	cmd.Goal = "带回 28"
	if w.Command(p.ID, cmd, false).OK || p.Chip != 2 || p.Token != 0 || p.Generated != 1 {
		t.Fatal("generate without tokens")
	}
	if !w.load(i).OK || p.Chip != 0 || p.Token != 0 {
		t.Fatal("load with chips only")
	}
	w.Advance(14, false)
	if u.Trips < 2 || h.Bag[Money] <= 31 || p.Token != 0 || p.Chip != 0 {
		t.Fatal("loaded card must continue", *u, *p)
	}
}

func TestIndependentGrants(t *testing.T) {
	w, err := New("limits", Spec{Mode: "practice", TokenGrant: 3, ChipGrant: 9, GrantEvery: 7})
	if err != nil {
		t.Fatal(err)
	}
	p := w.Players["p1"]
	p.Token, p.Chip = w.Config.TokenMax-1, 0
	w.Advance(7, true)
	if p.Token != w.Config.TokenMax || p.Chip != 9 {
		t.Fatal(*p)
	}
	e := w.Events[len(w.Events)-1]
	if e.Token != 0 || e.Chip != 0 || e.TokenGrant != 1 || e.ChipGrant != 9 {
		t.Fatal(e)
	}
	w.Advance(14, false)
	if p.Token != w.Config.TokenMax || p.Chip != 18 || w.Stats["Token 补给"] != 1 || w.Stats["Chip 补给"] != 18 {
		t.Fatal(*p)
	}
}
