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
		if e.Bag[Money] < card.Amount+cfg.BOM[Money]+cfg.Fuel+w.Cost() || p.Chip < len(cfg.Cards)*w.Config.LoadFee {
			return wait("达不到再生产保留额或Chip 不足")
		}
		for _, d := range Directions {
			at := e.At.Add(d)
			if w.RoomID(at) == w.RoomID(e.At) && w.Occupant(at) == nil && !w.Block(at) {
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
			if w.visibleAt(e.Owner, o.At) && !w.obstacle(e, o.At, o.Target) {
				e.Order = nil
				e.Hold = true
				return wait("障碍已解除")
			}
			if e.At.Dist(o.At) > 1 {
				return walk(o.At, 1)
			}
			return action("break", "break", o.At, o.Target, 0)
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
			if h.Owner == e.Owner {
				e.Order = nil
				e.Hold = true
				return wait("目标已是友方，指令已取消")
			}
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
				return walk(h.At, min(reach(e), w.Range(e)))
			}
			return action("attack", "strike", h.At, h.ID, 0)
		}
	}
	if e.Intercept && !e.Maintained && w.Has(e, "shield") {
		return wait("防御维护费不足")
	}
	// Automatic combat may not spend a hauler's return or refuelling reserve.
	if !e.Returning && e.Cargo == 0 && w.Has(e, "strike") && w.canAffordPatrol(e) {
		best := reach(e) + 1
		var enemy *Entity
		for _, id := range Keys(w.Units) {
			u := w.Units[id]
			if enemyT2(e, u) && u.At.Dist(e.At) < best && w.Sees(e, u.At) {
				best = u.At.Dist(e.At)
				enemy = u
			}
		}
		if enemy != nil {
			return action("attack", "strike", enemy.At, enemy.ID, 0)
		}
		if e.Kind == "raider" && w.Players[e.Owner] != nil && w.Players[e.Owner].Bot {
			// Patrol an agreed map coordinate. A bot never uses an unseen enemy position.
			center := w.Center()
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
	fee := w.Cost()
	cash := e.Bag[Money]
	// Cargo is part of the same inventory, not a second source of funds.
	// Keep a paid route back, one handoff and the next withdrawal in reserve.
	if haul != nil && e.Cargo > 0 && e.At == e.Source {
		allowed, known := Eval(haul.When, w.facts(e))
		back := w.plannedRoute(e, e.At, h.At, 1)
		if back == nil {
			return wait("回程受阻，保留货物和行动费")
		}
		safe := cash - e.Cargo - (len(back)+2)*fee
		if known && allowed || haul.ID == "return" && (safe < fee || w.free(e.Bag, Money) < 1) {
			e.Returning = true
		}
	}
	if e.Returning {
		back := w.plannedRoute(e, e.At, h.At, 1)
		if back == nil {
			return wait("回程受阻，保留货物和行动费")
		}
		if cash <= (len(back)+2)*fee {
			return wait("回程、交付和下次取货费不足，等待相邻补给")
		}
		if len(back) > 0 {
			if !w.Has(e, "route") {
				return wait("未启用寻路卡")
			}
			return action("move", "route", back[0], "", 0)
		}
		return action("deposit", "haul", h.At, h.ID, min(e.Cargo, cash-2*fee))
	}
	if gather == nil || !w.Has(e, "gather") {
		return wait("采集触发条件未满足")
	}
	if haul == nil && e.Cargo > 0 {
		return wait("已保留货物，请装载运输卡或手动交付")
	}
	// An empty source may refill. A ceiling below the cost of transporting
	// one full load cannot be fixed by waiting for more issuance at the source.
	standardTrip := gather.ID == "gather" && haul != nil && haul.ID == "return" && e.Cargo == 0
	cycleCost := func(back []Pos) int { return (2*len(back) + 3) * fee }
	const tooFar = "满载收入无法覆盖往返费用，请清障或改选较近的产点"
	if e.At != e.Source {
		route := w.plannedRoute(e, e.At, e.Source, 0)
		if len(route) == 0 {
			return wait("产点被占或不可达，等待路径开放")
		}
		back := w.plannedRoute(e, e.Source, h.At, 1)
		if back == nil {
			return wait("回程受阻，等待通路恢复")
		}
		// One collection, one deposit and one withdrawal, beyond both legs.
		minimum := (len(route) + len(back) + 3) * fee
		if standardTrip && min(gather.Amount, haul.Amount) <= cycleCost(back) {
			return wait(tooFar)
		}
		if cash < minimum {
			if e.At.Dist(h.At) <= 1 {
				if cash < fee {
					return wait("现场无取货费，需要友方相邻补给")
				}
				desired := min(w.Defs[Money].High(), max(8, minimum+fee))
				take := min(h.Bag[Money], desired-cash+fee)
				// A high action price can consume part of the first yield.
				// Never debit the base repeatedly for an unaffordable departure.
				if take > fee && cash+take-fee >= minimum-fee {
					return action("withdraw", "gather", h.At, h.ID, take)
				}
				if cash < minimum-fee {
					return wait("生产点余额不足以预付往返费用")
				}
			} else if cash < minimum-fee {
				home := w.plannedRoute(e, e.At, h.At, 1)
				if len(home) > 0 && cash >= (len(home)+1)*fee {
					return walk(h.At, 1)
				}
				return wait("路线费用增加，保留取货费等待通路或补给")
			}
		}
		return walk(e.Source, 0)
	}
	amount := w.predicted(e.At, w.Tick)[Money]
	if amount == 0 {
		return wait("等待负熵点下一次发行")
	}
	back := w.plannedRoute(e, e.At, h.At, 1)
	if back == nil {
		return wait("回程受阻，等待通路恢复")
	}
	want := min(gather.Amount, amount, w.free(e.Bag, Money)+fee)
	if haul != nil {
		want = min(want, haul.Amount-e.Cargo)
	}
	if want <= 0 {
		return wait(fmt.Sprintf("已携带 %d，未触发回运，检查卡片组合", e.Cargo))
	}
	if standardTrip && want <= cycleCost(back) {
		if min(gather.Amount, haul.Amount) <= cycleCost(back) {
			return wait(tooFar)
		}
		return wait("产量不足以覆盖一轮费用，等待下一次发行")
	}
	if cash < fee || cash-fee+want <= (len(back)+2)*fee {
		return wait("本次采集不足以支付回程、交付和下次取货费")
	}
	return action("collect", "gather", e.At, "", want)
}

func (w *World) canAffordPatrol(e *Entity) bool {
	if w.Equipped(e, "gather") == nil || w.Equipped(e, "haul") == nil {
		return true
	}
	h := w.Units[e.Home]
	if !h.Active() {
		return false
	}
	back := w.plannedRoute(e, e.At, h.At, 1)
	return back != nil && e.Bag[Money] >= (len(back)+4)*w.Cost()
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
