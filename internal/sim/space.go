package sim

// All positions in the simulation, player commands and saves are world positions.
// T4 is the origin. Each complete 15×15 room has a fixed centre independent of
// its T3's spawn. For an even number of rows/columns choose the earlier of the
// two middle ones so that T4 is still at a room centre, without adding rooms.
const (
	Side   = 15
	Radius = Side / 2
)

func (w *World) Center() Pos { return Pos{} }

func (w *World) RoomCenter(room int) Pos {
	cols, rows := w.Width/Side, w.Height/Side
	return Pos{(room%cols - (cols-1)/2) * Side, (room/cols - (rows-1)/2) * Side}
}

// Bounds are inclusive. Only the dense storage index starts at the first cell.
func (w *World) Min() Pos { return w.RoomCenter(0).Add(Pos{-Radius, -Radius}) }
func (w *World) Max() Pos { return w.Min().Add(Pos{w.Width - 1, w.Height - 1}) }

func (w *World) In(p Pos) bool {
	lo := w.Min()
	return p.X >= lo.X && p.X < lo.X+w.Width && p.Y >= lo.Y && p.Y < lo.Y+w.Height
}

func (w *World) Index(p Pos) int {
	if !w.In(p) {
		return -1
	}
	lo := w.Min()
	return p.X - lo.X + (p.Y-lo.Y)*w.Width
}

func (w *World) XY(index int) Pos {
	return w.Min().Add(Pos{index % w.Width, index / w.Width})
}

// RoomID is both spatial membership and T3 jurisdiction. Shift before division
// so that negative world coordinates fall in the correct room on both axes.
func (w *World) RoomID(p Pos) int {
	if !w.In(p) {
		return -1
	}
	lo := w.Min()
	return (p.X-lo.X)/Side + (p.Y-lo.Y)/Side*(w.Width/Side)
}

// ToLocal returns -1 for a position outside the world.
func (w *World) ToLocal(p Pos) (int, Pos) {
	r := w.RoomID(p)
	if r < 0 {
		return -1, Pos{}
	}
	c := w.RoomCenter(r)
	return r, Pos{p.X - c.X, p.Y - c.Y}
}

// ToWorld rejects out-of-room local positions instead of spilling into a neighbour.
func (w *World) ToWorld(room int, local Pos) (Pos, bool) {
	if room < 0 || room >= w.Width/Side*(w.Height/Side) ||
		local.X < -Radius || local.X > Radius || local.Y < -Radius || local.Y > Radius {
		return Pos{}, false
	}
	return w.RoomCenter(room).Add(local), true
}
