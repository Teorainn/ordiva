package sim

import (
	"errors"
	"fmt"
)

// Crossing is an opt-in setup for a real, simultaneous two-seat order.
// Both units are paid for at their bases and walk to the meeting point in world time.
// After arrival the players choose when to release their orders together.
// It does not decide the winner or bypass the normal movement resolver.
type Crossing struct {
	Target Pos
	Units  map[string]string
	Ready  map[string]bool
	Winner string
	Seq    int
}

// Contest the western edge of room 2. Both starting cells are a step away,
// with one contender in each room. There is no intervening strip of cells.
func (w *World) crossingTarget() Pos { return w.RoomCenter(1).Add(Pos{-Radius, 0}) }
func (w *World) crossingStarts() [2]Pos {
	p := w.crossingTarget()
	return [2]Pos{p.Add(Pos{-1, 0}), p.Add(Pos{1, 0})}
}

func (w *World) prepareCrossing() error {
	d := &Crossing{Target: w.crossingTarget(), Units: map[string]string{}, Ready: map[string]bool{}}
	for j := 0; j < 2; j++ {
		h := w.Core(j)
		dir := 1 - 2*j
		spawn := h.At.Add(Pos{dir, 0})
		res := w.produce(Intent{Player: h.Owner, Rule: "crossing", Cmd: Command{Actor: h.ID, Kind: "raider", Op: "produce", At: spawn}})
		if !res.OK {
			return errors.New("争格演练无法生产先锋机 · " + res.Message)
		}
		d.Units[h.Owner] = res.ID
		unit := w.Units[res.ID]
		unit.Order = &Command{Op: "navigate", At: w.crossingStarts()[j]}
	}
	// The shorter route waits on its own side. Both finish with Hold set.
	for w.Tick < Side*2 {
		if w.Units[d.Units["p1"]].Hold && w.Units[d.Units["p2"]].Hold {
			break
		}
		w.Step()
	}
	for _, id := range d.Units {
		u := w.Units[id]
		if !u.Active() || !u.Hold || u.At.Dist(d.Target) != 1 {
			return errors.New("前哨未抵达，无法创建对照场景")
		}
	}
	w.Crossing = d
	return nil
}

func (w *World) crossingReady(player string, ready bool) Result {
	d := w.Crossing
	if d == nil || w.Mode != "network" || d.Units[player] == "" || d.Seq != 0 {
		return No("本席位没有待决的争格")
	}
	if d.Ready["p1"] && d.Ready["p2"] {
		return No("双方已锁定，等待下一步裁决")
	}
	if !ready {
		delete(d.Ready, player)
		return Yes("已取消准备")
	}
	if w.Occupant(d.Target) != nil || w.Block(d.Target) {
		return No("争格位置已被占用")
	}
	for _, p := range []string{"p1", "p2"} {
		u := w.Units[d.Units[p]]
		if !u.Active() || !u.Owns(p) || !u.Hold || u.At.Dist(d.Target) != 1 || u.Bag[Money] < w.Cost() || !w.Has(u, "route") {
			return No("请让双方先锋机在目标的相邻位置待命，备好移动费和寻路卡")
		}
		for _, i := range w.Pending {
			if i.Cmd.Actor == u.ID {
				return No("双方先锋机仍有未结算的指令")
			}
		}
	}
	d.Ready[player] = true
	if !d.Ready["p1"] || !d.Ready["p2"] {
		return Yes("已准备，等待另一席位")
	}
	for _, p := range []string{"p1", "p2"} {
		w.Pending = append(w.Pending, Intent{Player: p, Rule: "crossing", Cmd: Command{Actor: d.Units[p], Op: "move", At: d.Target}})
	}
	return Yes("双方已准备，下一步同步裁决")
}

func (w *World) recordCrossing() {
	d := w.Crossing
	if d == nil || d.Seq != 0 || !d.Ready["p1"] || !d.Ready["p2"] {
		return
	}
	winner := w.Occupant(d.Target)
	var actor string
	if winner != nil {
		actor = winner.ID
		d.Winner = winner.Owner
	}
	d.Seq = w.Log(Event{Actor: actor, At: d.Target, OK: true, Action: "争格裁定", Rule: "crossing", Reason: fmt.Sprintf("目标 %s · 最终占位 %s", d.Target, actor)}).Seq
}
