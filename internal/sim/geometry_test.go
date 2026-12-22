package sim

import (
	"reflect"
	"testing"
)

func TestVolumeOwnershipAndGeneration(t *testing.T) {
	seen := map[Pos]bool{}
	for seed := int64(1); seed <= 100; seed++ {
		for _, n := range []int{1, 2, 3, 4, 5, 6, 7} {
			w, err := New("map", Spec{Mode: "lab", Players: min(n, 6), Extra: n == 7, Seed: seed})
			if err != nil {
				t.Fatal(n, seed, err)
			}
			root := w.Units["world"].At
			if root != (Pos{w.Width / 2, w.Height / 2}) || w.Block(root) || w.Binds[ClockAddress].At != root {
				t.Fatal("world", seed, root)
			}
			if n == 1 {
				if w.Width != 16 || w.Height != 16 || w.Core(0).At.Dist(root) > 4 {
					t.Fatal("single volume size or spawn", w.Core(0))
				}
				seen[w.Core(0).At] = true
			}
			for id := range w.Rooms {
				h := w.Core(id)
				if root == h.At || w.RoomID(h.At) != id || w.RoomID(h.Source) != id || h.At != w.startPosition(id) || w.Block(h.At) || w.peek(h.Source)[Node] != 1 || w.Block(h.At.Add(Pos{1, 0})) || w.secondary(id) == h.Source {
					t.Fatal(seed, id, n, h)
				}
				if seed > 1 {
					continue
				}
				o := w.Origin(id)
				inside, edge := 0, 0
				for x := 0; x < 16; x++ {
					for y := 0; y < 16; y++ {
						p := o.Add(Pos{x, y})
						if !w.In(p) || w.VolumeID(p) != id || w.XY(w.Index(p)) != p {
							t.Fatal("invalid volume", p)
						}
						r := w.RoomID(p)
						if x*y == 0 {
							if r != -1 || w.policy(p) != "" || w.Block(p) {
								t.Fatal("seam", p)
							}
							edge++
						} else {
							if r != id {
								t.Fatal("bad core", p)
							}
							inside++
						}
					}
				}
				if inside != 225 || edge != 31 || w.RoomID(o.Add(Pos{8, 8})) != id {
					t.Fatal(inside, edge)
				}
			}
			if w.VolumeID(Pos{w.Width, 0}) != -1 || w.RoomID(Pos{-1, 1}) != -1 || w.In(Pos{0, w.Height}) {
				t.Fatal("extra ring")
			}
		}
	}
	if len(seen) < 15 {
		t.Fatal("not enough distinct spawns", seen)
	}
}

func TestSeamPermissionsMovementAndSight(t *testing.T) {
	w, err := New("seam", Spec{Mode: "lab", Players: 1, Extra: true, Scenario: "duel", Seed: 731})
	if err != nil {
		t.Fatal(err)
	}
	left, right := seamStarts()[0], seamStarts()[1]
	u := w.Occupant(left)
	delete(w.Units, w.Occupant(right).ID)
	edge := seamTarget()
	h := w.Core(1)
	h.At = right
	h.Bag[Wood] = 1
	before := h.Bag.Clone()
	if w.produce(one("p1", Command{Kind: "wall", Actor: h.ID, At: edge})).OK || w.produce(one("p1", Command{Kind: "courier", Actor: h.ID, At: edge})).OK {
		t.Fatal("T3 built on seam")
	}
	if w.regulate(one("p1", Command{Actor: h.ID, Mode: "hold", Targets: []Pos{right, edge}}), nil).OK || !reflect.DeepEqual(h.Bag, before) {
		t.Fatal("seam write or partial charge")
	}
	if !w.regulate(one("p1", Command{Actor: h.ID, Mode: "hold"}), nil).OK || w.predicted(edge, w.Tick)[Signal] != 0 || w.policy(right) != "hold" {
		t.Fatal("wrong policy")
	}
	path := w.Route(left, right, 0)
	if !reflect.DeepEqual(path, []Pos{edge, right}) || !w.Sight(left, right) {
		t.Fatal("path", path)
	}
	cash := u.Bag[Money]
	u.Hold = false
	for j, p := range path {
		if !w.Command("p1", Command{Actor: u.ID, Op: "move", At: p}, false).Queued {
			t.Fatal("move not queued")
		}
		w.awaken()
		w.Step()
		if u.At != p || u.Hold != (j == 1) || u.Bag[Money] != cash-(j+1)*w.Cost() {
			t.Fatal("step", p, u)
		}
		v := w.View(Viewer{Player: "p1"})
		if _, ok := v.Cells[w.Index(p)]; !ok || v.Rooms[w.VolumeID(p)].Units == 0 {
			t.Fatal("not visible")
		}
	}
	copy := w.Clone()
	copy.Core(1).At = edge
	if copy.Validate() == nil {
		t.Fatal("T3 on boundary accepted")
	}
}
