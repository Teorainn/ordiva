package sim

import (
	"fmt"
	"testing"
)

func TestCourierSustainsBudget(t *testing.T) {
	for _, tc := range []struct {
		fee, yield, initial int
		detour              bool
	}{
		{1, 100, 100, false}, {2, 100, 100, false}, {3, 100, 100, false}, {4, 100, 100, false}, {5, 100, 100, false},
		{1, 1, 1, false}, {2, 5, 2, false}, {1, 100, 100, true}, {3, 100, 100, true},
	} {
		t.Run(fmt.Sprint(tc), func(t *testing.T) {
			w, err := New("test", Spec{Seed: 731, Mode: "tutorial", Cap: 1000000, Fee: tc.fee, Amount: tc.yield, SourceInitial: tc.initial, Period: 2})
			if err != nil {
				t.Fatal(err)
			}
			u, h := w.Units["u1"], w.Core(0)
			if tc.detour {
				w.cell(h.At.Add(Pos{2, 0})).Values[Rock] = 2
			}
			initial := u.Bag[Money] + h.Bag[Money]
			for j := 0; j < 10000 && u.Trips < 100; j++ {
				trips := u.Trips
				w.Step()
				if u.Bag[Money] < tc.fee || u.Bag[Money] < u.Cargo || h.Bag[Money] < 0 {
					t.Fatalf("lost reserve at %d: %+v", w.Tick, u)
				}
				if u.Trips != trips && (u.Cargo != 0 || u.At.Dist(h.At) != 1 || u.Returning) {
					t.Fatal("invalid handoff", u)
				}
			}
			if u.Trips < 100 || u.Bag[Money]+h.Bag[Money] <= initial {
				t.Fatalf("trips %d, tick %d, home %v, unit %+v", u.Trips, w.Tick, h.Bag, u)
			}
			if err := w.Validate(); err != nil {
				t.Fatal(err)
			}
		})
	}
}

func TestCourierWaitsInsteadOfSpendingReserve(t *testing.T) {
	w := fixture(t, "tutorial")
	u, h := w.Units["u1"], w.Core(0)
	u.Bag[Money] = w.Cost()
	h.Bag[Money] = 2
	w.Advance(30, false)
	if u.Bag[Money] != 1 || h.Bag[Money] != 2 || u.At.Dist(h.At) != 1 {
		t.Fatal("repeated withdrawals", u, h.Bag)
	}
	h.Bag[Money] += 20
	w.Advance(50, false)
	if u.Trips < 2 {
		t.Fatal("did not resume", u)
	}
	w = fixture(t, "tutorial")
	u = w.Units["u1"]
	u.Cards = []string{"gather"}
	w.Advance(40, false)
	if u.Cargo != 50 || u.Bag[Money] != 55 {
		t.Fatal("repeated collection with no haul", u)
	}
}

func TestFriendlyFireAtSettlement(t *testing.T) {
	for _, kind := range []string{"wall", "bank", "tower", "courier", "raider"} {
		t.Run(kind, func(t *testing.T) {
			w := fixture(t, "practice")
			h := w.Core(0)
			h.Bag = Stock{Money: 500, Wood: 1, Stone: 1, Board: 1}
			for j, k := range []string{"raider", kind} {
				r := w.produce(Intent{Player: h.Owner, Cmd: Command{Op: "produce", Kind: k, Actor: h.ID, At: h.At.Add([]Pos{{1, 0}, {0, 1}}[j])}})
				if !r.OK {
					t.Fatal(r)
				}
			}
			u, v := w.Units["u1"], w.Units["u2"]
			v.Home = "other"
			u.Hold, v.Hold = true, true
			hp, money := v.HP, u.Bag[Money]
			cmd := Command{Op: "attack", Actor: u.ID, Target: v.ID, At: v.At}
			if w.Command(u.Owner, cmd, false).OK || w.Command(u.Owner, Command{Op: "assign", Mode: "attack", Actor: u.ID, Target: v.ID, At: v.At}, false).OK {
				t.Fatal("accepted friendly attack")
			}
			if w.attack(Intent{Player: u.Owner, Cmd: cmd}).OK {
				t.Fatal("direct attack succeeded")
			}
			v.Owner = "training"
			if !w.Command(u.Owner, cmd, false).Queued {
				t.Fatal("expected a queued attack")
			}
			v.Owner = u.Owner
			w.Step()
			if v.HP != hp || u.Bag[Money] != money || w.Units[v.ID] == nil {
				t.Fatal("friendly fire during settlement", u, v)
			}
			v.Owner = "training"
			if w.attack(Intent{Player: "training", Cmd: cmd}).OK {
				t.Fatal("forged identity")
			}
			if r := w.attack(Intent{Player: u.Owner, Cmd: cmd}); !r.OK || v.HP != hp-2 || u.Bag[Money] != money-w.Cost() {
				t.Fatal("hostile control case", r)
			}
		})
	}
}

func TestTutorialProgressFromSettledGoals(t *testing.T) {
	w := fixture(t, "tutorial")
	if len(w.Lessons) != lessonCount || w.Lessons[0] || w.Lessons[1] {
		t.Fatal("demo is not a completed goal", w.Lessons)
	}
	w.Advance(5, false)
	if w.Lessons[0] {
		t.Fatal("not delivered")
	}
	w.Step()
	if !w.Lessons[0] {
		t.Fatal("missed delivery")
	}
	practice := fixture(t, "practice")
	if !practice.produce(Intent{Player: "p1", Cmd: Command{Op: "produce", Actor: "h1", At: practice.Core(0).At.Add(Pos{1, 0}), Kind: "courier"}}).OK || !practice.Lessons[1] {
		t.Fatal("preset")
	}
	practice.Advance(6, false)
	if practice.Lessons[lessonPractice] {
		t.Fatal("need two deliveries")
	}
	practice.Advance(14, false)
	if !practice.Lessons[lessonPractice] {
		t.Fatal("final lesson")
	}
}

func TestDefaultTripAcrossSeedsAndPrices(t *testing.T) {
	if testing.Short() {
		t.Skip("500 tutorial starts")
	}
	for fee := 1; fee <= 5; fee++ {
		for seed := int64(1); seed <= 100; seed++ {
			w, err := New("budget", Spec{Mode: "tutorial", Fee: fee, Seed: seed})
			if err != nil {
				t.Fatal(err)
			}
			u := w.Units["u1"]
			for j := 0; j < 500 && u.Trips < 12; j++ {
				w.Step()
				if u.Bag[Money] < fee {
					t.Fatalf("lost reserve: seed=%d fee=%d step=%d balance=%d", seed, fee, w.Tick, u.Bag[Money])
				}
			}
			if u.Trips != 12 {
				t.Fatalf("stalled: seed=%d fee=%d trips=%d reason=%s", seed, fee, u.Trips, u.Why)
			}
			if err = w.Validate(); err != nil {
				t.Fatal(err)
			}
		}
	}
}

func TestUnprofitableDetourWaitsBeforeRefuelling(t *testing.T) {
	w, err := New("detour", Spec{Seed: 731, Mode: "tutorial", Fee: 5, Initial: 500})
	if err != nil {
		t.Fatal(err)
	}
	u, h := w.Units["u1"], w.Core(0)
	before, home, here := u.Bag[Money], h.Bag[Money], u.At
	// Four paid moves each way, collection, handoff and withdrawal cost 55.
	// Even the full 50-credit default load would lose money on every journey.
	block := w.cell(h.At.Add(Pos{2, 0}))
	block.Values[Rock] = 2
	w.Advance(100, false)
	if u.At != here || u.Bag[Money] != before || h.Bag[Money] != home || u.Trips != 0 {
		t.Fatal("paid for a loss-making trip", u.At, u.Bag, h.Bag)
	}
	block.Values[Rock] = 0
	w.Advance(200, false)
	if u.Trips < 10 || u.Bag[Money] < w.Cost() || u.Bag[Money]+h.Bag[Money] <= before+home {
		t.Fatal("did not resume profitable deliveries", u.Trips, u.Why, h.Bag)
	}
}
