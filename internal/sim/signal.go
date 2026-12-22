package sim

import (
	"fmt"
	"slices"
)

// A room-wide order is stored once, not copied into every cell. This makes the
// result independent of whether that part of the room has materialized yet.
func (w *World) policy(p Pos) string {
	r := w.RoomID(p)
	if r < 0 {
		return ""
	}
	if mode, ok := w.Rooms[r].Overrides[w.Index(p)]; ok {
		return mode
	}
	return w.Rooms[r].Policy
}
func signalValue(mode string) int {
	if mode == "hold" {
		return 1
	}
	if mode == "resume" {
		return 2
	}
	return 0
}
func (w *World) signalAddress(p Pos) string { return fmt.Sprintf("cell/%d/%s", w.Index(p), Signal) }
func (w *World) setSignal(p Pos, mode string) {
	r := w.RoomID(p)
	if r < 0 {
		return
	}
	room := &w.Rooms[r]
	if room.Overrides == nil {
		room.Overrides = map[int]string{}
	}
	room.Overrides[w.Index(p)] = mode
}
func (w *World) applySignal(e *Entity) {
	if !e.T2() || e.Fixed {
		return
	}
	base := w.Core(w.RoomID(e.At))
	if !base.Active() || !base.Owns(e.Owner) {
		return
	}
	if mode := w.policy(e.At); mode != "" {
		e.Hold = mode == "hold"
	}
}

func (w *World) localWrite(i Intent) Result {
	c := i.Cmd
	u, h := w.Units[c.Actor], w.Units[c.Target]
	if !u.Active() || !h.Active() || !u.Owns(i.Player) || !h.Owns(i.Player) || u.Level != "T1" || !h.Core() || u.Home != h.ID || w.RoomID(u.At) != w.RoomID(h.At) || c.At != u.At || u.Binding != w.signalAddress(c.At) || w.Binds[u.Binding].ID != u.ID || !w.Has(u, "beacon") || c.Name != Signal || signalValue(c.Mode) == 0 {
		return w.Reject(i, "信标只能修改其绑定小格的调度信号，不能远程触及其他状态")
	}
	if u.Bag[Money] < w.Cost() {
		return w.Reject(i, "信标本地余额不足")
	}
	pay := u.Bag.Clone()
	before := Stock{Signal: signalValue(w.policy(c.At))}
	u.Bag[Money] -= w.Cost()
	w.setSignal(c.At, c.Mode)
	w.applySignal(w.Occupant(c.At))
	return w.paid(i, fmt.Sprintf("同格信标优先 · %s", c.At), u, pay, before, Stock{Signal: signalValue(c.Mode)})
}
func (w *World) regulate(i Intent, local map[int]bool) Result {
	e, c := w.Units[i.Cmd.Actor], i.Cmd
	if !e.Core() || !w.Has(e, "base") {
		return w.Reject(i, "仅本房 T3 能发布管理策略")
	}
	if signalValue(c.Mode) == 0 {
		return w.Reject(i, "不支持的房间策略")
	}
	r := w.RoomID(e.At)
	if r < 0 || w.Core(r) != e {
		return w.Reject(i, "仅本房 T3 能发布管理策略")
	}
	a := &w.Rooms[r]
	seen := map[int]bool{}
	for _, p := range c.Targets {
		if w.RoomID(p) != r || seen[w.Index(p)] {
			return w.Reject(i, "房间指令不能越界或重复选格")
		}
		seen[w.Index(p)] = true
	}
	if e.Bag[Money] < w.Cost() {
		return w.Reject(i, "本地费用不足")
	}
	count := len(c.Targets)
	if count == 0 {
		count = Side * Side
	}
	exceptions := map[int]string{}
	for index := range local {
		p := w.XY(index)
		if w.RoomID(p) == r && (len(seen) == 0 || seen[index]) {
			exceptions[index] = w.policy(p)
		}
	}
	if len(exceptions) == count {
		return w.Reject(i, "所选位置本步均由合法同格信标决定")
	}
	prev := e.Bag.Clone()
	e.Bag[Money] -= w.Cost()
	a.Targets = slices.Clone(c.Targets)
	if len(seen) == 0 {
		a.Policy = c.Mode
		a.Overrides = exceptions
	} else {
		for _, p := range c.Targets {
			if !local[w.Index(p)] {
				w.setSignal(p, c.Mode)
			}
		}
	}
	for _, u := range w.Units {
		if w.RoomID(u.At) == r && (len(seen) == 0 || seen[w.Index(u.At)]) {
			w.applySignal(u)
		}
	}
	return w.paid(i, fmt.Sprintf("房间规则覆盖 %d 格，同格信标保留 %d 格", count-len(exceptions), len(exceptions)), e, prev, nil, nil)
}
