package sim

import "testing"

func TestCrossingBothOrdersAndReload(t *testing.T) {
	for _, seed := range []int64{17, 731, 1903} {
		w, err := New("double", Spec{Mode: "network", Players: 2, Seed: seed, Scenario: "crossing"})
		if err != nil {
			t.Fatal(err)
		}
		if w.Tick < 1 || w.Tick > Side*2 || w.Crossing == nil || w.Counter != 2 {
			t.Fatal("setup")
		}
		for _, p := range []string{"p1", "p2"} {
			if w.Players[p].ChipSpent != 10 || w.Units[w.Crossing.Units[p]].Bag[Money] < 36-w.Tick {
				t.Fatal("setup charges")
			}
		}
		previous := ""
		for _, order := range [][2]string{{"p1", "p2"}, {"p2", "p1"}} {
			a := w.Clone()
			for i, p := range order {
				if r := a.Command(p, Command{Op: "crossing", Enable: true}, false); !r.OK {
					t.Fatal(r)
				}
				if i == 0 {
					a.Advance(16, true)
				}
			}
			if len(a.Pending) != 2 {
				t.Fatal("not simultaneous")
			}
			if a.Command("p1", Command{Op: "crossing", Enable: false}, false).OK {
				t.Fatal("cancelled committed request")
			}
			a = a.Clone()
			a.Step()
			d := a.Crossing
			if d.Seq == 0 || d.Winner == "" || a.Occupant(d.Target).Owner != d.Winner || previous != "" && previous != d.Winner {
				t.Fatal(d)
			}
			previous = d.Winner
			for p, id := range d.Units {
				expect := 0
				if p == d.Winner {
					expect = 1
				}
				if w.Units[id].Bag[Money]-a.Units[id].Bag[Money] != expect {
					t.Fatal("unexpected charge")
				}
				view := a.View(Viewer{Player: p})
				if view.Crossing == nil || view.Crossing.Seq != d.Seq || view.Events[len(view.Events)-1].Seq != d.Seq {
					t.Fatal("missing common event")
				}
				for k, x := range view.Units {
					if x.Owner != p && x.Bag != nil {
						t.Fatal("balance leak", k)
					}
				}
			}
			if a.Command("p2", Command{Op: "crossing", Enable: true}, false).OK {
				t.Fatal("duplicate release")
			}
			if err = a.Validate(); err != nil {
				t.Fatal(err)
			}
		}
	}
}
