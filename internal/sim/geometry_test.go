package sim

import (
	"reflect"
	"slices"
	"testing"
)

func TestCentredWorldAndRoomRoundTrips(t *testing.T) {
	layouts := [][2]int{{1, 1}, {2, 1}, {3, 1}, {2, 2}, {3, 2}, {3, 2}, {3, 3}}
	for n, layout := range layouts {
		seen := make([]map[Pos]bool, layout[0]*layout[1])
		for id := range seen {
			seen[id] = map[Pos]bool{}
		}
		for seed := int64(1); seed <= 100; seed++ {
			w, err := New("map", Spec{Mode: "lab", Players: min(n+1, 6), Extra: n == 6, Seed: seed})
			if err != nil {
				t.Fatal(n, seed, err)
			}
			if w.Width != layout[0]*15 || w.Height != layout[1]*15 || len(w.Rooms) != len(seen) {
				t.Fatal("layout", layout, w.Width, w.Height)
			}
			root := w.Units["world"].At
			if r, local := w.ToLocal(root); r < 0 || root != (Pos{}) || local != (Pos{}) || w.Block(root) || w.Binds[ClockAddress].At != root {
				t.Fatal("world", seed, root, r, local)
			}
			for id := range w.Rooms {
				h := w.Core(id)
				r, local := w.ToLocal(h.At)
				if r != id || abs(local.X) > 2 || abs(local.Y) > 2 || h.At == root || h.At != w.startPosition(id) ||
					w.RoomID(h.Source) != id || w.peek(h.Source)[Node] != 1 || w.secondary(id) == h.Source {
					t.Fatal("spawn", seed, id, h.At, h.Source)
				}
				for x := 0; x <= 3; x++ {
					p := h.At.Add(Pos{x, 0})
					if w.Block(p) || p == root {
						t.Fatal("opening route blocked", seed, id, p)
					}
				}
				seen[id][local] = true
			}
			if seed != 1 {
				continue // Geometry is independent of the random spawn.
			}
			v := w.View(Viewer{Player: "p1", Debug: true, Vision: true, Intel: true})
			cells := map[int]bool{}
			for id, room := range v.Rooms {
				c := Pos{15 * (id%layout[0] - (layout[0]-1)/2), 15 * (id/layout[0] - (layout[1]-1)/2)}
				if room.Center != c || room.Known != 225 || v.Side != 15 || v.Min != w.Min() {
					t.Fatal("room view", id, room)
				}
				for y := -7; y <= 7; y++ {
					for x := -7; x <= 7; x++ {
						d := Pos{x, y}
						p, ok := w.ToWorld(id, d)
						r, local := w.ToLocal(p)
						i := w.Index(p)
						if !ok || p != c.Add(d) || r != id || local != d || w.RoomID(p) != id ||
							!w.In(p) || cells[i] || i < 0 || i >= w.Width*w.Height || w.XY(i) != p || v.Cells[i] == nil {
							t.Fatal("world / local / storage", id, d, p, r, local, i)
						}
						cells[i] = true
					}
				}
				for _, d := range []Pos{{-8, 0}, {8, 0}, {0, -8}, {0, 8}} {
					if _, ok := w.ToWorld(id, d); ok {
						t.Fatal("local coordinate escaped", id, d)
					}
				}
			}
			if len(cells) != w.Width*w.Height || w.XY(0) != w.Min() || w.XY(len(cells)-1) != w.Max() {
				t.Fatal("gap or overlap", len(cells))
			}
			for _, id := range []int{-1, len(w.Rooms)} {
				if _, ok := w.ToWorld(id, Pos{}); ok {
					t.Fatal("bad room", id)
				}
			}
			for _, p := range []Pos{w.Min().Add(Pos{-1, 0}), w.Min().Add(Pos{0, -1}), w.Max().Add(Pos{1, 0}), w.Max().Add(Pos{0, 1})} {
				if r, _ := w.ToLocal(p); r != -1 || w.Index(p) != -1 || w.In(p) || w.Route(root, p, 0) != nil {
					t.Fatal("outside world", p)
				}
			}
		}
		for id, samples := range seen {
			if len(samples) < 15 {
				t.Fatal("insufficient spawn variation", n, id, samples)
			}
		}
	}
}

func TestAdjacentRoomsEnforceOneStepAndLocalControl(t *testing.T) {
	w, err := New("rooms", Spec{Mode: "lab", Players: 1, Extra: true, Scenario: "duel", Seed: 731})
	if err != nil {
		t.Fatal(err)
	}
	left, right := Pos{7, 0}, Pos{8, 0}
	u := w.Occupant(left)
	h := w.Core(1)
	h.At = right
	h.Bag[Wood] = 1
	before := h.Bag.Clone()
	if w.produce(one("p1", Command{Kind: "wall", Actor: h.ID, At: left.Add(Pos{0, 1})})).OK ||
		w.regulate(one("p1", Command{Actor: h.ID, Mode: "hold", Targets: []Pos{right, left}}), nil).OK || !reflect.DeepEqual(h.Bag, before) {
		t.Fatal("cross-room write or partial charge")
	}
	if !w.regulate(one("p1", Command{Actor: h.ID, Mode: "hold"}), nil).OK || w.predicted(left, w.Tick)[Signal] != 0 || w.policy(right) != "hold" {
		t.Fatal("wrong policy")
	}
	if path := w.Route(left, right, 0); !reflect.DeepEqual(path, []Pos{right}) || !w.Sight(left, right) {
		t.Fatal("path", path)
	}
	cash := u.Bag[Money]
	u.Hold = false
	if !w.Command("p1", Command{Actor: u.ID, Op: "move", At: right}, false).Queued {
		t.Fatal("move not queued")
	}
	w.Step()
	if u.At != right || !u.Hold || u.Bag[Money] != cash-w.Cost() || u.Home != "h1" {
		t.Fatal("arrival", u)
	}
	v := w.View(Viewer{Player: "p1"})
	if _, ok := v.Cells[w.Index(right)]; !ok || v.Rooms[1].Units == 0 {
		t.Fatal("not visible")
	}
	if err := w.Validate(); err != nil {
		t.Fatal(err)
	}
	copy := w.Clone()
	copy.Core(1).At = left
	if copy.Validate() == nil {
		t.Fatal("T3 outside its room accepted")
	}
}

func TestWorldOriginIsARealTarget(t *testing.T) {
	w, err := New("zero", Spec{Mode: "lab", Players: 1})
	if err != nil {
		t.Fatal(err)
	}
	h := w.Core(0)
	h.At = Pos{-1, 0}
	result := w.produce(one("p1", Command{Op: "produce", Actor: h.ID, Kind: "worker", At: Pos{0, 0}}))
	if !result.OK || w.Events[len(w.Events)-1].At != (Pos{}) || w.Occupant(Pos{}) == nil {
		t.Fatal("production at the origin", result)
	}
	u := w.Units[result.ID]
	for _, target := range []Pos{{0, -1}, {0, 0}} {
		if !w.Command("p1", Command{Op: "assign", Mode: "navigate", Actor: u.ID, At: target}, false).OK {
			t.Fatal("order", target)
		}
		w.Step()
		if u.At != target || w.Events[len(w.Events)-1].At != target {
			t.Fatal("lost target", target)
		}
	}
	if err := w.Clone().Validate(); err != nil {
		t.Fatal(err)
	}
}

func TestLocalSignalsAndBindingsDoNotEscapeTheirRoom(t *testing.T) {
	w, err := New("signals", Spec{Mode: "lab", Players: 1, Extra: true, Scenario: "beacon", Seed: 731})
	if err != nil {
		t.Fatal(err)
	}
	beacon := w.Units["signal1"]
	r, local := w.ToLocal(beacon.At)
	other, ok := w.ToWorld(1, local)
	if !ok || r != 0 || w.signalAddress(other) == beacon.Binding {
		t.Fatal("aliased addresses")
	}
	// Both rooms have the same player. A shared owner never confers remote T1 access.
	cmd := Command{Actor: beacon.ID, Target: "h1", Op: "write", Mode: "resume", Name: Signal, At: other}
	before := beacon.Bag[Money]
	if w.localWrite(one("p1", cmd)).OK || beacon.Bag[Money] != before {
		t.Fatal("remote write")
	}
	cmd.At = beacon.At
	w.Pending = []Intent{
		one("p1", Command{Op: "regulate", Actor: "h1", Mode: "hold"}),
		one("p1", Command{Op: "regulate", Actor: "h2", Mode: "hold"}),
		one("p1", cmd),
	}
	w.Step()
	if w.policy(other) != "hold" || w.policy(beacon.At) != "resume" || beacon.Bag[Money] != before-w.Cost() {
		t.Fatal("signal crossed rooms")
	}
	for i := 0; i < w.Width*w.Height; i++ {
		p := w.XY(i)
		if p != beacon.At && w.policy(p) != "hold" {
			t.Fatal("unmanaged cell", p)
		}
	}
	if err := w.Clone().Validate(); err != nil {
		t.Fatal(err)
	}
	for _, corrupt := range []func(*World){
		func(v *World) { v.Units[beacon.ID].Home = "h2" },
		func(v *World) { v.Core(1).Home = "h1" },
		func(v *World) { v.Rooms[0].Targets = []Pos{other} },
		func(v *World) { v.Rooms[0].Overrides = map[int]string{v.Index(other): "hold"} },
		func(v *World) {
			v.Units["world"].At = Pos{1, 0}
			b := v.Binds[ClockAddress]
			b.At = Pos{1, 0}
			v.Binds[ClockAddress] = b
		},
		func(v *World) { v.RuleVersion = "orbit-2" },
	} {
		bad := w.Clone()
		corrupt(bad)
		if bad.Validate() == nil {
			t.Fatal("invalid nested world accepted")
		}
	}
}

func TestCrossEveryRoomEdgeBothWays(t *testing.T) {
	w, err := New("axes", Spec{Mode: "lab", Players: 6, Extra: true})
	if err != nil {
		t.Fatal(err)
	}
	u := w.addTarget(w.Center(), true)
	u.Owner, u.Home = "p1", "h1"
	transitions := 0
	for id := range w.Rooms {
		for _, d := range Directions {
			a := w.RoomCenter(id).Add(Pos{d.X * Radius, d.Y * Radius})
			b := a.Add(d)
			u.At = a
			if !w.In(b) {
				if w.Route(a, b, 0) != nil || w.Sight(a, b) || w.move(one(u.Owner, Command{Op: "move", Actor: u.ID, At: b})).OK || u.At != a {
					t.Fatal("walked outside", a, b)
				}
				continue
			}
			transitions++
			next, local := w.ToLocal(b)
			if next == id || local != (Pos{-d.X * Radius, -d.Y * Radius}) || !w.Sight(a, b) || !reflect.DeepEqual(w.Route(a, b, 0), []Pos{b}) {
				t.Fatal("adjacency", id, a, b, next, local)
			}
			before := u.Bag[Money]
			if !w.move(one(u.Owner, Command{Op: "move", Actor: u.ID, At: b})).OK || u.At != b || u.Bag[Money] != before-w.Cost() || !w.Vision("p1")[w.Index(a)] {
				t.Fatal("step or vision", a, b)
			}
			w.awaken()
			for _, room := range []int{id, next} {
				if !slices.Contains(w.Rooms[room].Sources, u.ID) {
					t.Fatal("inactive neighbour", room)
				}
			}
		}
	}
	if transitions != 24 {
		t.Fatal("missing transitions", transitions)
	}
	if err := w.Validate(); err != nil {
		t.Fatal(err)
	}
}
