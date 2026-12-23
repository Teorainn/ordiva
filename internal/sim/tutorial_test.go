package sim

import (
	"slices"
	"testing"
)

func TestTrainingTargetVisible(t *testing.T) {
	for seed := int64(1); seed <= 200; seed++ {
		w, err := New("test", Spec{Mode: "tutorial", Seed: seed})
		if err != nil {
			t.Fatal(err)
		}
		var pad Pos
		for _, kind := range []string{"target", "raider"} {
			if kind == "raider" {
				if r := w.Command("p1", Command{Op: "train"}, true); !r.OK {
					t.Fatal(seed, r)
				}
			}
			found := false
			for _, u := range w.View(Viewer{Player: "p1"}).Units {
				if u.Owner == "training" && u.Kind == kind {
					if found || u.Level != "T2" || w.Block(u.At) || kind == "raider" && u.At != pad {
						t.Fatal(seed, kind, u.At, pad)
					}
					pad, found = u.At, true
				}
			}
			if !found {
				t.Fatal(seed, kind, "invisible in ordinary player view")
			}
		}
	}
}

func TestLessonMigrationAndResourceRegistration(t *testing.T) {
	w := fixture(t, "practice")
	w.Lessons = []bool{true, false, false, false, false, true, false, true, true}
	want := []bool{true, false, false, false, false, false, true, false, true, true}
	if !slices.Equal(w.View(Viewer{Player: "p1"}).Lessons, want) || len(w.Lessons) != 9 {
		t.Fatal("old progress must be projected without modifying the world")
	}
	register := func(d Variable) bool {
		return w.Command("p1", Command{Op: "register", Actor: w.Core(0).ID, Variable: &d}, false).OK
	}
	d := w.Defs[Wood]
	if register(d) {
		t.Fatal("duplicate definition")
	}
	d.Name, d.Scope, d.Cents = "气温", "cell", 0
	if !register(d) || !slices.Equal(w.Lessons, want) {
		t.Fatal("non-stock goal or migration error", w.Lessons)
	}
	d.Name, d.Scope, d.Use = "铜矿", "stock", "冶炼"
	if register(d) || w.Lessons[lessonResource] {
		t.Fatal("invalid price counted")
	}
	d.Cents = 1000
	want[lessonResource] = true
	if !register(d) || !slices.Equal(w.Lessons, want) || w.Defs[d.Name].Scope != "stock" || w.Core(0).Bag[d.Name] != 0 {
		t.Fatal("registration should only define the resource", w.Lessons)
	}
}
