package sim

import (
	"slices"
	"sort"
)

// Noise only uses immutable inputs. Viewing a patch must never draw an RNG value.
func (w *World) noise(p Pos, purpose uint64) uint64 {
	x := uint64(w.Spec.Seed) ^ uint64(p.X+1)*0x9e3779b97f4a7c15 ^ uint64(p.Y+1)*0xd1b54a32d192ed03 ^ purpose
	x = (x ^ (x >> 30)) * 0xbf58476d1ce4e5b9
	x = (x ^ (x >> 27)) * 0x94d049bb133111eb
	return x ^ (x >> 31)
}

// Draw a local offset for each T3 from its world seed and room number.
// Keep the centre free of the T3 and its three-step opening supply line.
func (w *World) startPosition(room int) Pos {
	for draw := uint64(42); ; draw++ {
		n := int(w.noise(Pos{room, 0}, draw) % 25)
		local := Pos{n%5 - 2, n/5 - 2}
		if local.Y == 0 && local.X <= 0 {
			continue
		}
		return w.RoomCenter(room).Add(local)
	}
}

var (
	trainingRock = Pos{-3, -4}
	trainingPad  = Pos{1, -5}
)

// Some seeds put a rock between the core and the usual target. The
// opening column through the T3 is clear by construction. Never reveal
// a target through fog or alter terrain when starting a drill.
func (w *World) trainingStart() Pos {
	h := w.Core(0)
	if !w.Sees(h, trainingPad) {
		return Pos{X: h.At.X, Y: trainingPad.Y}
	}
	return trainingPad
}

func (w *World) secondary(r int) Pos {
	c := w.RoomCenter(r)
	return c.Add(Pos{-6 + int(w.noise(c, 20)%3), 1 + int(w.noise(c, 93)%2)})
}

func (w *World) natural(p Pos) Stock {
	s := Stock{}
	r, local := w.ToLocal(p)
	if r < 0 {
		return s
	}
	h := w.Core(r)
	secondary := w.secondary(r)
	if p == h.Source || p == secondary {
		s[Node] = 1
		return s
	}
	// Keep the paths through room centres, training pads and opening routes clear.
	x, y := local.X, local.Y
	keep := x == 0 || y == 0 || p.X == h.At.X || p.Y == h.At.Y ||
		(abs(p.X-h.At.X) <= 2 && abs(p.Y-h.At.Y) <= 2) || local == trainingPad ||
		y == 1 && x <= 0 || p.X == secondary.X && y >= 0 || x == -2 || y == -2
	if local == trainingRock || !keep && w.noise(p, 88)%100 < 13 {
		s[Rock] = 2 + int(w.noise(p, 1)%3)
	}
	return s
}
func (w *World) cell(p Pos) *Cell {
	if !w.In(p) {
		panic("invalid cell access")
	}
	i := w.Index(p)
	c := w.Cells[i]
	if c == nil {
		c = &Cell{Values: w.natural(p), Last: w.Rooms[w.RoomID(p)].Last, Next: w.Config.Period}
		w.Cells[i] = c
	}
	return c
}
func (w *World) peek(p Pos) Stock {
	if !w.In(p) {
		return nil
	}
	if c := w.Cells[w.Index(p)]; c != nil {
		return c.Values
	}
	return w.natural(p)
}
func (w *World) Block(p Pos) bool {
	if !w.In(p) || w.peek(p)[Rock] > 0 {
		return true
	}
	x := w.Occupant(p)
	return x != nil && x.Kind == "wall"
}

// Sight and projectile traversal never clip to a room. At a diagonal corner
// two solid shoulders obstruct a ray. The tile at the end stays observable.
func (w *World) Sight(a, b Pos) bool {
	if !w.In(a) || !w.In(b) {
		return false
	}
	dx, dy := abs(a.X-b.X), abs(a.Y-b.Y)
	sx, sy := 1, 1
	if a.X > b.X {
		sx = -1
	}
	if a.Y > b.Y {
		sy = -1
	}
	ix, iy := 0, 0
	for a != b {
		test := (1+2*ix)*dy - (1+2*iy)*dx
		if test == 0 && w.Block(a.Add(Pos{sx, 0})) && w.Block(a.Add(Pos{0, sy})) {
			return false
		}
		if test <= 0 {
			a.X += sx
			ix++
		}
		if test >= 0 {
			a.Y += sy
			iy++
		}
		if a != b && w.Block(a) {
			return false
		}
	}
	return true
}
func (w *World) Range(e *Entity) int {
	if !e.Active() {
		return 0
	}
	if e.Core() {
		if w.Mode == "tutorial" || w.Mode == "practice" {
			return 16
		}
		return 6
	}
	if e.Level == "T1" {
		return 0
	}
	if w.Has(e, "sight") {
		if e.Kind == "tower" {
			return 6
		}
		return 5
	}
	return 2
}
func (w *World) Sees(e *Entity, p Pos) bool {
	return e.Active() && e.At.Dist(p) <= w.Range(e) && w.Sight(e.At, p)
}
func (w *World) Vision(player string) map[int]bool {
	cells := map[int]bool{}
	lo, hi := w.Min(), w.Max()
	for _, e := range w.Units {
		if !e.Owns(player) {
			continue
		}
		d := w.Range(e)
		if e.Disabled {
			d = 0
		}
		for y := max(lo.Y, e.At.Y-d); y <= min(hi.Y, e.At.Y+d); y++ {
			for x := max(lo.X, e.At.X-d); x <= min(hi.X, e.At.X+d); x++ {
				p := Pos{x, y}
				if e.At.Dist(p) <= d && w.Sight(e.At, p) {
					cells[w.Index(p)] = true
				}
			}
		}
	}
	return cells
}

// Route returns entered positions only. Entering an adjacent room is one normal step.
func (w *World) Route(start, goal Pos, radius int) []Pos {
	return w.route(start, goal, radius, nil)
}

// For a prospective return trip the traveller will already have left its start tile.
func (w *World) route(start, goal Pos, radius int, traveller *Entity) []Pos {
	return w.path(start, goal, radius, traveller, nil)
}

// Decide from the actor's own observations. Unseen terrain is tentatively
// traversable, with the next step rechecked when it enters sight. Debug map
// settings never affect planning. Actual moves always validate occupancy.
func (w *World) plannedRoute(e *Entity, start, goal Pos, radius int) []Pos {
	return w.path(start, goal, radius, e, func(p Pos) bool { return w.visibleAt(e.Owner, p) })
}
func (w *World) path(start, goal Pos, radius int, traveller *Entity, known func(Pos) bool) []Pos {
	if known == nil {
		known = func(Pos) bool { return true }
	}
	reached := func(p Pos) bool { return p.Dist(goal) <= radius && (!known(p) || !known(goal) || w.Sight(p, goal)) }
	if !w.In(start) || !w.In(goal) || radius < 0 {
		return nil
	}
	if reached(start) {
		return []Pos{}
	}
	q := []Pos{start}
	prev := map[Pos]Pos{start: start}
	for len(q) > 0 {
		p := q[0]
		q = q[1:]
		for _, d := range Directions {
			n := p.Add(d)
			if _, ok := prev[n]; ok || !w.In(n) {
				continue
			}
			if known(n) {
				if w.Block(n) {
					continue
				}
				if other := w.Occupant(n); other != nil && other != traveller {
					continue
				}
			}
			prev[n] = p
			if reached(n) {
				path := []Pos{}
				for v := n; v != start; v = prev[v] {
					path = append(path, v)
				}
				slices.Reverse(path)
				return path
			}
			q = append(q, n)
		}
	}
	return nil
}
func (w *World) awaken() {
	for i := range w.Rooms {
		w.Rooms[i].Sources = nil
	}
	for _, id := range Keys(w.Units) {
		u := w.Units[id]
		if !u.Active() || u.Level == "T4" || u.Level == "T1" || u.Owner == "" || u.Owner == "training" && u.Fixed {
			continue
		}
		radius := w.Range(u)
		for r := range w.Rooms {
			c := w.RoomCenter(r)
			// Manhattan distance to the nearest cell of this room.
			d := max(0, abs(u.At.X-c.X)-Radius) + max(0, abs(u.At.Y-c.Y)-Radius)
			if d <= radius {
				w.Rooms[r].Sources = append(w.Rooms[r].Sources, u.ID)
			}
		}
	}
	for _, i := range w.Pending {
		if e := w.Units[i.Cmd.Actor]; e != nil {
			r := w.RoomID(e.At)
			w.Rooms[r].Sources = append(w.Rooms[r].Sources, e.ID)
		}
	}
	for i := range w.Rooms {
		sort.Strings(w.Rooms[i].Sources)
		w.Rooms[i].Sources = slices.Compact(w.Rooms[i].Sources)
	}
}
