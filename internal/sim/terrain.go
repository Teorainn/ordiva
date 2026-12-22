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

// Choose each starting core near the map centre within its own T3V.
// A fixed seed reproduces positions across reloads and clients. Allow space
// for the starting courier and a three-step supply line inside that core.
func (w *World) startPosition(room int) Pos {
	o := w.Origin(room)
	t4 := w.Center()
	n := int(w.noise(o, 42) % 25)
	axis := func(center, jitter int) int {
		if center >= Side {
			return Side - 4 - jitter%3
		}
		if center <= 0 {
			return 3 + jitter%3
		}
		return Center + jitter - 2
	}
	x, y := axis(t4.X-o.X, n%5), axis(t4.Y-o.Y, n/5)
	if y == 4 && x <= 5 || y == 3 && x >= 6 && x <= 9 {
		y = 5
	}
	if o.Y+y == t4.Y && o.X+x <= t4.X && o.X+x+3 >= t4.X {
		y++
	}
	if p := w.secondary(room); p.Y == o.Y+y && p.X >= o.X+x && p.X <= o.X+x+3 {
		y--
	}
	return o.Add(Pos{x, y})
}

func (w *World) secondary(r int) Pos {
	o := w.Origin(r)
	return o.Add(Pos{2 + int(w.noise(o, 20)%3), 9 + int(w.noise(o, 93)%2)})
}
func (w *World) natural(p Pos) Stock {
	s := Stock{}
	r := w.RoomID(p)
	if r < 0 {
		return s
	}
	x, y := p.X%Side, p.Y%Side
	h := w.Core(r)
	if p == h.Source || p == w.secondary(r) {
		s[Node] = 1
		return s
	}
	// The two causeways, training pads, spawn ring and core are guaranteed clear.
	keep := x == Center || y == Center || p.X == h.At.X || p.Y == h.At.Y ||
		(abs(p.X-h.At.X) <= 2 && abs(p.Y-h.At.Y) <= 2) || (x == 9 && y == 3) ||
		y == 9 && x <= Center || x == w.secondary(r).X%Side && y >= Center ||
		x == 6 || y == 6 || p == w.Center()
	if x == 5 && y == 4 || !keep && w.noise(p, 88)%100 < 13 {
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
		c = &Cell{Values: w.natural(p), Last: w.Rooms[w.VolumeID(p)].Last, Next: w.Config.Period}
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
	for _, e := range w.Units {
		if !e.Owns(player) {
			continue
		}
		d := w.Range(e)
		if e.Disabled {
			d = 0
		}
		for y := max(0, e.At.Y-d); y <= min(w.Height-1, e.At.Y+d); y++ {
			for x := max(0, e.At.X-d); x <= min(w.Width-1, e.At.X+d); x++ {
				p := Pos{x, y}
				if e.At.Dist(p) <= d && w.Sight(e.At, p) {
					cells[w.Index(p)] = true
				}
			}
		}
	}
	return cells
}

// Route returns entered positions only. No teleport edges, even at a seam.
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
			origin := w.Origin(r)
			p := Pos{max(origin.X, min(u.At.X, origin.X+Side-1)), max(origin.Y, min(u.At.Y, origin.Y+Side-1))}
			if p.Dist(u.At) <= radius {
				w.Rooms[r].Sources = append(w.Rooms[r].Sources, u.ID)
			}
		}
	}
	for _, i := range w.Pending {
		if e := w.Units[i.Cmd.Actor]; e != nil {
			r := w.VolumeID(e.At)
			w.Rooms[r].Sources = append(w.Rooms[r].Sources, e.ID)
		}
	}
	for i := range w.Rooms {
		sort.Strings(w.Rooms[i].Sources)
		w.Rooms[i].Sources = slices.Compact(w.Rooms[i].Sources)
	}
}
