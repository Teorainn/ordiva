package sim

import (
	"fmt"
	"slices"
	"sort"
)

// Clock keeps the unused fraction. Monotonic in the face of a backwards wall clock.
type Clock struct {
	AnchorMS int64
	CarryMS  int64
	Running  bool
	Speed    int
}

func (c *Clock) Due(now int64, step int) int {
	if now <= c.AnchorMS || step < 1 {
		return 0
	}
	if !c.Running {
		c.AnchorMS = now
		return 0
	}
	elapsed := now - c.AnchorMS
	c.AnchorMS = now
	total := elapsed*int64(max(c.Speed, 1)) + c.CarryMS
	c.CarryMS = total % int64(step)
	return int(total / int64(step))
}
func (w *World) TickRef(p Pos) (Binding, int, bool) {
	if w.ClockHidden || !w.In(p) {
		return Binding{}, 0, false
	}
	return w.Binds[ClockAddress], w.Tick, true
}
func nextDue(t, period int) int { return (t/period + 1) * period }
func (w *World) predicted(p Pos, t int) Stock {
	values := w.peek(p).Clone()
	if values[Node] == 1 {
		c := w.Cells[w.Index(p)]
		last := 0
		if c != nil {
			last = c.Last
		}
		values[Money] += max(0, min(w.free(values, Money), (t/w.Config.Period-last/w.Config.Period)*w.Config.Amount))
	}
	return values
}
func (w *World) settleCell(p Pos, t int) {
	if !w.In(p) {
		return
	}
	c := w.Cells[w.Index(p)]
	if c == nil || t <= c.Last {
		return
	}
	if c.Values[Node] == 1 && w.Units["world"].Active() && w.Has(w.Units["world"], "issue") {
		amount := w.predicted(p, t)[Money] - c.Values[Money]
		if amount > 0 {
			pre := c.Values.Clone()
			c.Values[Money] += amount
			c.Issued += amount
			w.Stats["累计发行"] += amount
			w.Log(Event{Action: "发行", Actor: "world", At: p, Rule: "issue", OK: true, Reason: fmt.Sprintf("%s 新增 %d credit", p, amount), Before: pre, After: c.Values.Clone()})
		}
	}
	c.Last = t
	c.Next = nextDue(t, w.Config.Period)
}
func (w *World) maintenance() {
	if w.Tick%w.Config.MaintainEvery != 0 {
		return
	}
	for _, id := range Keys(w.Units) {
		e := w.Units[id]
		if !e.Active() || !e.Intercept && !e.Block {
			continue
		}
		fee := w.Config.Upkeep
		if e.Level == "T4" && w.Has(e, "issue") && e.Bag[Money] < fee {
			n := min(w.Config.Amount, w.free(e.Bag, Money))
			before := e.Bag.Clone()
			e.Bag[Money] += n
			w.Log(Event{Actor: id, Action: "中枢发行", Rule: "issue", OK: true, Reason: "T4 维护专项发行", Before: before, After: e.Bag.Clone()})
		}
		if e.Bag[Money] < fee {
			e.Maintained = false
			w.Log(Event{Actor: id, Action: "维护", Rule: "upkeep", Reason: "本地维护费不足，当期防御失效"})
		} else {
			pre := e.Bag.Clone()
			e.Bag[Money] -= fee
			e.Maintained = true
			w.Log(Event{Actor: id, Action: "维护", Rule: "upkeep", OK: true, Reason: "本期防御生效", Fee: fee, Before: pre, After: e.Bag.Clone()})
		}
	}
}
func (w *World) periodic() {
	if w.Tick%w.Config.Period == 0 {
		for r := range w.Rooms {
			for _, pos := range []Pos{w.Origin(r).Add(Pos{9, 6}), w.secondary(r)} {
				w.settleCell(pos, w.Tick)
			}
		}
	}
	if w.Tick%w.Config.GrantEvery == 0 {
		for _, id := range Keys(w.Players) {
			p := w.Players[id]
			grant := min(w.Config.Grant, max(0, w.Config.QuotaMax-p.Quota))
			if grant > 0 {
				p.Quota += grant
				w.Log(Event{Owner: p.ID, Action: "额度补发", Rule: "host", OK: true, Reason: fmt.Sprintf("Host 发放 %d，余额 %d", grant, p.Quota)})
			}
		}
	}
	w.maintenance()
}
func (w *World) nextEvent() int {
	t := min(nextDue(w.Tick, w.Config.Period), nextDue(w.Tick, w.Config.GrantEvery), nextDue(w.Tick, w.Config.MaintainEvery))
	if len(w.Pending) > 0 {
		return w.Tick + 1
	}
	for i := range w.Rooms {
		if len(w.Rooms[i].Sources) > 0 {
			return w.Tick + 1
		}
	}
	for _, e := range w.Units {
		if e.Order != nil && !e.Hold {
			return w.Tick + 1
		}
	}
	return t
}
func (w *World) Advance(t int, fast bool) int {
	processed := 0
	for w.Tick < t {
		if fast {
			w.awaken()
			next := min(w.nextEvent(), t) - 1
			w.Revision += next - w.Tick
			w.Tick = next
		}
		w.Step()
		processed++
	}
	return processed
}
func stage(i Intent) int {
	switch i.Cmd.Op {
	case "move":
		return 0
	case "attack", "break":
		return 1
	case "invade", "write":
		return 2
	case "collect", "withdraw", "deposit", "craft", "produce", "regulate":
		return 3
	case "defense":
		return 4
	case "load", "unload":
		return 5
	}
	return 6
}
func (w *World) rank(id string) int {
	if e := w.Units[id]; e != nil {
		switch e.Level {
		case "T1":
			return 1
		case "T2":
			return 2
		case "T3":
			return 3
		case "T4":
			return 4
		}
	}
	return 5
}

// Resolve intentions in one deterministic order, independent of network arrival.
// A failed move never preemptively reserves its target.
func (w *World) resolve(intents []Intent) {
	ids := Keys(w.Units)
	order := map[string]int{}
	for j, id := range ids {
		order[id] = (j + (w.Tick+int(w.Spec.Seed%997)+997)%len(ids)) % len(ids)
	}
	sort.SliceStable(intents, func(a, b int) bool {
		i, j := intents[a], intents[b]
		if stage(i) != stage(j) {
			return stage(i) < stage(j)
		}
		if w.rank(i.Cmd.Actor) != w.rank(j.Cmd.Actor) {
			return w.rank(i.Cmd.Actor) < w.rank(j.Cmd.Actor)
		}
		if i.Cmd.Actor != j.Cmd.Actor {
			return order[i.Cmd.Actor] < order[j.Cmd.Actor]
		}
		return i.Cmd.Request < j.Cmd.Request
	})
	for _, i := range intents {
		u := w.Units[i.Cmd.Actor]
		if !u.Active() || !u.Owns(i.Player) {
			w.Reject(i, "执行者已失能或不属于本身份，订单取消")
			continue
		}
		if u.T2() && u.SpawnTick >= w.Tick {
			w.Reject(i, "新单位下一步才能行动")
			continue
		}
		c := i.Cmd
		var result Result
		switch c.Op {
		case "move":
			result = w.move(i)
		case "collect", "withdraw", "deposit":
			result = w.transfer(i)
		case "produce":
			result = w.produce(i)
		case "craft":
			result = w.craft(i)
		case "attack":
			result = w.attack(i)
		case "break":
			result = w.breakRock(i)
		case "invade":
			result = w.invade(i)
		case "defense":
			result = w.defense(i)
		case "load":
			result = w.load(i)
		case "unload":
			result = w.unload(i)
		case "regulate":
			result = w.regulate(i)
		case "write":
			result = w.localWrite(i)
		default:
			result = w.Reject(i, "未知动作")
		}
		if u.Order != nil {
			if u.Order.Op == "navigate" && result.OK && u.At == u.Order.At || u.Order.Op == "break" && result.OK && c.Op == "break" && w.peek(c.At)[Rock] == 0 || c.Op == "invade" || c.Op == "attack" && w.Units[c.Target] == nil {
				u.Order = nil
				u.Hold = true
			}
		}
	}
}
func (w *World) Step() {
	w.Tick++
	w.periodic()
	intents := w.Pending
	w.Pending = nil
	busy := map[string]bool{}
	for _, i := range intents {
		busy[i.Cmd.Actor] = true
	}
	for _, id := range Keys(w.Units) {
		e := w.Units[id]
		if busy[id] || !e.Active() || e.Hold || e.SpawnTick >= w.Tick {
			continue
		}
		if i, ok := w.plan(e); ok {
			intents = append(intents, i)
		}
	}
	w.resolve(intents)
	w.awaken()
	for r := range w.Rooms {
		a := &w.Rooms[r]
		if len(a.Sources) > 0 {
			a.Last = w.Tick
		}
		a.Next = nextDue(w.Tick, w.Config.Period)
	}
	w.Revision++
}

func (w *World) localWrite(i Intent) Result {
	u := w.Units[i.Cmd.Actor]
	h := w.Units[i.Cmd.Target]
	if u == nil || h == nil || u.Level != "T1" || u.Home != h.ID || h.Invader != u.ID || u.At != h.At || i.Cmd.At != h.At || !w.Has(u, "local") || h.Level != "T4" || i.Cmd.Name != "核心稳定度" || !w.Defs["核心稳定度"].Valid(i.Cmd.Value) {
		return w.Reject(i, "局部例外仅限已攻入本体的同格受控状态")
	}
	return w.Reject(i, "本体失活，局部干预已在攻入时原子结算")
}
func (w *World) regulate(i Intent) Result {
	e := w.Units[i.Cmd.Actor]
	c := i.Cmd
	if !e.Core() || !w.Has(e, "base") {
		return w.Reject(i, "仅本房 T3 能发布管理策略")
	}
	if c.Mode != "hold" && c.Mode != "resume" {
		return w.Reject(i, "不支持的房间策略")
	}
	r := w.RoomID(e.At)
	for _, p := range c.Targets {
		if w.RoomID(p) != r {
			return w.Reject(i, "房间指令不能越界")
		}
	}
	if e.Bag[Money] < w.Cost() {
		return w.Reject(i, "本地费用不足")
	}
	prev := e.Bag.Clone()
	e.Bag[Money] -= w.Cost()
	w.Rooms[r].Policy = c.Mode
	w.Rooms[r].Targets = slices.Clone(c.Targets)
	for _, u := range w.Units {
		if u.T2() && u.Owns(e.Owner) && w.RoomID(u.At) == r && (len(c.Targets) == 0 || slices.Contains(c.Targets, u.At)) {
			u.Hold = c.Mode == "hold"
		}
	}
	count := len(c.Targets)
	if count == 0 {
		count = Side * Side
	}
	return w.paid(i, fmt.Sprintf("房间规则覆盖 %d 格", count), e, prev, nil, nil)
}
func (w *World) unload(i Intent) Result {
	e := w.Units[i.Cmd.Actor]
	id := i.Cmd.Card
	if !slices.Contains(e.Cards, id) || isFixed(e.Kind) || id == "base" {
		return w.Reject(i, "此卡未装载或属于固定预设")
	}
	e.Cards = slices.DeleteFunc(e.Cards, func(s string) bool { return s == id })
	if !w.Has(e, "lock") {
		e.Block = false
	}
	if !w.Has(e, "allow") {
		e.Allowed = ""
	}
	if !w.Has(e, "intercept") && !w.Has(e, "shield") {
		e.Intercept = false
	}
	return w.Log(Event{Actor: e.ID, Request: i.Cmd.Request, Action: "卸载", Rule: id, OK: true, Reason: "已卸载，再装将产生装载费"})
}
