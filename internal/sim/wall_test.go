package sim

import "testing"

func wallFixture(t *testing.T, kind string) (*World, *Entity, *Entity) {
	t.Helper()
	w := fixture(t, "practice")
	h := w.Core(0)
	h.Bag = Stock{Money: 500, Wood: 1}
	spawn := func(kind string, dx int) *Entity {
		r := w.produce(Intent{Player: h.Owner, Cmd: Command{Op: "produce", Actor: h.ID, Kind: kind, At: h.At.Add(Pos{dx, 0})}})
		if !r.OK {
			t.Fatal(r)
		}
		return w.Units[r.ID]
	}
	u := spawn(kind, 1)
	u.Hold = true
	return w, u, spawn("wall", 2)
}

func TestDestroyEnemyWall(t *testing.T) {
	for _, task := range []struct{ kind, mode string }{{"worker", "break"}, {"raider", "attack"}} {
		t.Run(task.mode, func(t *testing.T) {
			w, u, wall := wallFixture(t, task.kind)
			wall.Owner = "training"
			beyond := wall.At.Add(Pos{1, 0})
			if !w.Block(wall.At) || w.Sight(u.At, beyond) || len(w.Route(u.At, wall.At, 0)) != 0 {
				t.Fatal("wall should be solid")
			}
			order := Command{Op: "assign", Actor: u.ID, Mode: task.mode, At: wall.At}
			if task.mode == "attack" {
				order.Target = wall.ID
			}
			if r := w.Command("p1", order, false); !r.OK || u.Order.Target != wall.ID {
				t.Fatal(r)
			}
			before := u.Bag[Money]
			w.Advance(9, false)
			if wall.HP != 2 || !w.Block(wall.At) || u.Order == nil {
				t.Fatal("wall lost too early or undamaged", wall.HP, u.Why)
			}
			w.Step()
			if wall.HP != 0 || w.Block(wall.At) || w.Units[wall.ID] != nil || !w.Sight(u.At, beyond) || len(w.Route(u.At, wall.At, 0)) != 1 {
				t.Fatal("destroyed wall must release space, sight and routes")
			}
			if u.Order != nil || u.Kills != 1 || u.Bag[Money] != before-10*w.Cost() || w.Lessons[lessonRock] {
				t.Fatal("wrong cost, kill or lesson", u)
			}
			if r := w.Command("p1", Command{Op: "move", Actor: u.ID, At: wall.At}, false); !r.OK {
				t.Fatal(r)
			}
			w.Step()
			if u.At != wall.At {
				t.Fatal("failed to enter cleared tile", u.Why)
			}
		})
	}
}

func TestWallOwnershipAndDismantling(t *testing.T) {
	w, u, wall := wallFixture(t, "raider")
	h := w.Core(0)
	money, fuel, chips := h.Bag[Money], u.Bag[Money], w.Players["p1"].Chip
	for _, op := range []string{"break", "attack"} {
		c := Command{Op: op, Actor: u.ID, Target: wall.ID, At: wall.At}
		if w.Command("p1", c, false).OK || w.Command("p1", Command{Op: "assign", Mode: op, Actor: u.ID, Target: wall.ID, At: wall.At}, false).OK {
			t.Fatal("friendly fire", op)
		}
		wall.Owner = "training"
		if !w.Command("p1", c, false).Queued {
			t.Fatal("enemy order not queued", op)
		}
		wall.Owner = h.Owner
		w.Step()
		if wall.HP != wall.MaxHP || u.Bag[Money] != fuel {
			t.Fatal("settlement failed to recheck owner", op)
		}
	}
	c := Command{Op: "dismantle", Actor: h.ID, Target: wall.ID}
	for _, bad := range []Command{{Op: c.Op, Actor: u.ID, Target: wall.ID}, {Op: c.Op, Actor: h.ID, Target: u.ID}} {
		if w.Command("p1", bad, false).OK {
			t.Fatal(bad)
		}
	}
	wall.Home = "other"
	if w.Command("p1", c, false).OK {
		t.Fatal("other producer")
	}
	wall.Home = h.ID
	queue := func() {
		if r := w.Command("p1", c, false); !r.Queued {
			t.Fatal(r)
		}
	}
	queue()
	wall.Owner = "training"
	w.Step()
	if w.Command("p1", c, false).OK || !w.Block(wall.At) || h.Bag[Money] != money {
		t.Fatal("enemy dismantling")
	}
	wall.Owner = h.Owner
	h.Bag[Money] = 0
	queue()
	w.Step()
	if !w.Block(wall.At) || h.Bag[Money] != 0 {
		t.Fatal("unpaid demolition")
	}
	h.Bag[Money] = money
	queue()
	w.Step()
	if w.Block(wall.At) || h.Bag[Money] != money-w.Cost() || h.Bag[Wood] != 0 || h.Kills != 0 || chips != w.Players["p1"].Chip {
		t.Fatal("incorrect dismantle", h.Bag)
	}
}

func TestApproachWallWithinStrikeRange(t *testing.T) {
	w, u, wall := wallFixture(t, "raider")
	wall.Owner = "training"
	wall.At = wall.At.Add(Pos{4, 0})
	if !w.Sees(u, wall.At) || u.At.Dist(wall.At) != 5 {
		t.Fatal("sight fixture")
	}
	r := w.Command("p1", Command{Op: "assign", Actor: u.ID, Mode: "attack", Target: wall.ID}, false)
	if !r.OK || len(w.View(Viewer{Player: "p1"}).Units[u.ID].Path) != 2 {
		t.Fatal("path must end in range", r)
	}
	w.Advance(12, false)
	if u.Kills != 1 || w.Block(wall.At) || u.At.Dist(wall.At) != 3 {
		t.Fatal("failed to approach wall", u.Why)
	}
}
