package sim

import "fmt"

func (w *World) plan(e *Entity) (Intent, bool) {
	action := func(op, rule string, p Pos, target string, n int) (Intent, bool) {
		if c := w.Equipped(e, rule); c != nil {
			rule = c.ID
		}
		return Intent{Player: e.Owner, Rule: rule, Cmd: Command{Op: op, Actor: e.ID, Target: target, At: p, Amount: n, Item: Money}}, true
	}
	wait := func(msg string) (Intent, bool) { e.Last = "等待"; e.Why = msg; return Intent{}, false }
	walk := func(p Pos, r int) (Intent, bool) {
		if !w.Has(e, "route") {
			return wait("未启用寻路卡")
		}
		path := w.plannedRoute(e, e.At, p, r)
		if path == nil {
			return wait("路径被占用或有障碍，无法抵达")
		}
		if len(path) == 0 {
			return wait("已到达目标")
		}
		return action("move", "route", path[0], "", 0)
	}
	if e.Core() && e.Auto && w.Has(e, "factory") {
		kind := "courier"
		p := w.Players[e.Owner]
		if p == nil {
			return wait("无管理者")
		}
		count := 0
		for _, u := range w.Units {
			if u.Home == e.ID && u.T2() && !u.Fixed {
				count++
			}
		}
		if p.Bot && count > 0 {
			kind = "raider"
		}
		if count >= 4 || w.Tick%8 != 1 {
			return Intent{}, false
		}
		cfg, _ := Plan(kind)
		card := w.Equipped(e, "factory")
		if e.Bag[Money] < card.Amount+cfg.BOM[Money]+cfg.Fuel+w.Cost() || p.Quota < len(cfg.Cards)*w.Config.LoadFee {
			return wait("达不到再生产保留额或装载额度不足")
		}
		for _, d := range Directions {
			at := e.At.Add(d)
			if w.Occupant(at) == nil && !w.Block(at) {
				return Intent{Player: e.Owner, Rule: card.ID, Cmd: Command{Op: "produce", Kind: kind, Actor: e.ID, At: at}}, true
			}
		}
		return wait("出生位已满")
	}
	if !e.T2() {
		return Intent{}, false
	}
	if o := e.Order; o != nil {
		switch o.Op {
		case "navigate":
			if e.At == o.At {
				e.Order = nil
				e.Hold = true
				return wait("已到达目标")
			}
			return walk(o.At, 0)
		case "break":
			if w.visibleAt(e.Owner, o.At) && w.peek(o.At)[Rock] == 0 {
				e.Order = nil
				e.Hold = true
				return wait("障碍已解除")
			}
			if e.At.Dist(o.At) > 1 {
				return walk(o.At, 1)
			}
			return action("break", "break", o.At, "", 0)
		case "attack", "invade":
			h := w.Units[o.Target]
			if h == nil || !w.visibleAt(e.Owner, h.At) {
				// A remembered target coordinate may be approached, but another
				// player's unseen movement cannot update this order.
				if !w.visibleAt(e.Owner, o.At) {
					return walk(o.At, 0)
				}
				e.Order = nil
				e.Hold = true
				return wait("已失去目标视野，停在最后可确认的位置")
			}
			o.At = h.At
			if h.Disabled {
				e.Order = nil
				e.Hold = true
				return wait("目标已失能")
			}
			if o.Op == "invade" {
				if e.At != h.At {
					return walk(h.At, 0)
				}
				return action("invade", "drop", h.At, h.ID, 0)
			}
			if e.At.Dist(h.At) > reach(e) || !w.Sees(e, h.At) {
				if e.Fixed {
					return wait("射程以外或视线受阻")
				}
				return walk(h.At, reach(e))
			}
			return action("attack", "strike", h.At, h.ID, 0)
		}
	}
	if e.Intercept && !e.Maintained && w.Has(e, "shield") {
		return wait("防御维护费不足")
	}
	if !e.Returning && !(e.Cargo > 0 && e.At == e.Source && w.Has(e, "haul")) && w.Has(e, "strike") {
		best := reach(e) + 1
		var enemy *Entity
		for _, id := range Keys(w.Units) {
			u := w.Units[id]
			if u.T2() && u.Owner != e.Owner && u.At.Dist(e.At) < best && w.Sees(e, u.At) {
				best = u.At.Dist(e.At)
				enemy = u
			}
		}
		if enemy != nil {
			return action("attack", "strike", enemy.At, enemy.ID, 0)
		}
		if e.Kind == "raider" && w.Players[e.Owner] != nil && w.Players[e.Owner].Bot {
			// Patrol an agreed map coordinate. A bot never uses an unseen enemy position.
			center := Pos{w.Width / 2, w.Height / 2}
			if e.At.Dist(center) > 1 {
				return walk(center, 1)
			}
			return wait("在交汇处警戒")
		}
	}
	if e.Fixed {
		return Intent{}, false
	}
	gather := w.Equipped(e, "gather")
	haul := w.Equipped(e, "haul")
	if gather == nil && haul == nil {
		return wait("待命，选定一格下达指令")
	}
	h := w.Units[e.Home]
	if !h.Active() {
		return wait("交付点已失能，货物保留在机体")
	}
	e.Cargo = min(e.Cargo, e.Bag[Money])
	if haul != nil && e.At == e.Source {
		ok, known := Eval(haul.When, w.facts(e))
		if known && ok && e.Cargo > 0 {
			e.Returning = true
		}
	}
	if e.Returning {
		if e.At.Dist(h.At) > 1 {
			path := w.plannedRoute(e, e.At, h.At, 1)
			if path != nil && e.Bag[Money] <= (len(path)+1)*w.Cost() {
				return wait("回程与交付费不足，保留货物等待相邻补给")
			}
			return walk(h.At, 1)
		}
		n := min(e.Cargo, e.Bag[Money]-w.Cost())
		if n <= 0 {
			return wait("缺少交付费，货物保留在机体")
		}
		return action("deposit", "haul", h.At, h.ID, n)
	}
	if gather == nil || !w.Has(e, "gather") {
		return wait("采集触发条件未满足")
	}
	if e.At != e.Source {
		route := w.plannedRoute(e, e.At, e.Source, 0)
		if len(route) == 0 {
			return wait("产点被占或不可达，等待路径开放")
		}
		toHome := w.plannedRoute(e, e.Source, h.At, 1)
		distance := max(0, e.Source.Dist(h.At)-1)
		if toHome != nil {
			distance = len(toHome)
		}
		budget := (len(route) + distance + 2) * w.Cost()
		if e.At.Dist(h.At) <= 1 && e.Bag[Money] < budget+w.Cost() {
			desired := max(budget+2*w.Cost(), 8)
			if e.Bag[Money] < w.Cost() {
				return wait("现场无取货费，需要友方相邻补给")
			}
			return action("withdraw", "gather", h.At, h.ID, desired-e.Bag[Money]+w.Cost())
		}
		if e.Bag[Money] < len(route)*w.Cost()+w.Cost() {
			return wait("启动资金不足以抵达并采集")
		}
		return walk(e.Source, 0)
	}
	amount := w.predicted(e.At, w.Tick)[Money]
	if amount == 0 {
		return wait("等待负熵点下一次发行")
	}
	capacity := w.free(e.Bag, Money)
	want := min(gather.Amount, amount, capacity)
	if haul != nil {
		want = min(want, haul.Amount-e.Cargo)
	}
	if want <= 0 {
		return wait(fmt.Sprintf("已携带 %d，未触发回运，检查卡片组合", e.Cargo))
	}
	return action("collect", "gather", e.At, "", want)
}
func (w *World) Hint(e *Entity) string {
	if e.Disabled {
		return "本体失能，无法发布指令"
	}
	if e.Hold {
		return "原地待命"
	}
	if e.Order != nil {
		return Verb(e.Order.Op) + " → " + e.Order.At.String()
	}
	if e.Core() {
		if e.Auto {
			return "保留余额后自动再生产"
		}
		return "等待生产指令"
	}
	if e.Kind == "tower" {
		return "扫描射程内的敌对目标"
	}
	if e.Fixed {
		return "固定占位"
	}
	if e.Returning || e.Cargo > 0 && e.At == e.Source && w.Has(e, "haul") {
		return "将货物交回生产点"
	}
	if w.Has(e, "gather") {
		if e.At == e.Source {
			return "采集已发行的 credit"
		}
		return "前往负熵点 " + e.Source.String()
	}
	return "待命与警戒"
}
