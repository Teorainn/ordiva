package sim

import (
	"fmt"
	"slices"
)

type Blueprint struct {
	Kind, Name      string
	BOM             Stock
	Value, Fuel, HP int
	Cards           []string
}

func Blueprints() []Blueprint {
	return []Blueprint{
		{"courier", "采运机", Stock{Money: 60}, 50, 8, 6, []string{"gather", "return"}},
		{"scout", "全能机", Stock{Money: 75}, 65, 25, 12, []string{"gather", "return", "strike", "shield", "sight", "route", "scan", "break", "drop"}},
		{"raider", "先锋机", Stock{Money: 65}, 55, 36, 9, []string{"strike", "sight", "route", "drop", "break"}},
		{"worker", "工程机", Stock{Money: 45}, 38, 18, 6, []string{"route", "break", "scan"}},
		{"wall", "城墙", Stock{Money: 8, Wood: 1}, 14, 0, 20, []string{"wall"}},
		{"tower", "哨塔", Stock{Money: 24, Stone: 1}, 28, 20, 16, []string{"sight", "strike"}},
		{"bank", "credit 库", Stock{Money: 12, Board: 1}, 25, 0, 18, []string{"storage"}},
	}
}
func Plan(kind string) (Blueprint, bool) {
	for _, b := range Blueprints() {
		if b.Kind == kind {
			return b, true
		}
	}
	return Blueprint{}, false
}
func isFixed(kind string) bool { return kind == "bank" || kind == "tower" || kind == "wall" }
func (w *World) produce(i Intent) Result {
	c := i.Cmd
	h := w.Units[c.Actor]
	p := w.Players[i.Player]
	if !h.Core() || !h.Active() || !h.Owns(i.Player) || p == nil || !w.Has(h, "base") {
		return w.Reject(i, "生产点不可用")
	}
	b, ok := Plan(c.Kind)
	if !ok || w.restrictedStock(b.BOM) {
		return w.Reject(i, "机型未知或材料受限")
	}
	if !w.In(c.At) || w.RoomID(c.At) != w.RoomID(h.At) || c.At == h.At || (!isFixed(c.Kind) && h.At.Dist(c.At) != 1) || (isFixed(c.Kind) && h.At.Dist(c.At) > 5) {
		return w.Reject(i, "移动单位请选相邻空格，建筑限本房五格内")
	}
	if w.Block(c.At) || w.Occupant(c.At) != nil || !w.Sight(h.At, c.At) {
		return w.Reject(i, "出生格被占用、被阻挡或不在视线内")
	}
	if c.Cards == nil {
		c.Cards = b.Cards
	}
	if len(c.Cards) == 0 || isFixed(c.Kind) && !slices.Equal(c.Cards, b.Cards) {
		return w.Reject(i, "请检查装载组合和建筑类型")
	}
	quota, err := w.loadCost(i.Player, "T2", b.Kind, c.Cards)
	if err != nil {
		return w.Reject(i, err.Error())
	}
	if p.Quota < quota {
		return w.Reject(i, fmt.Sprintf("装载需 %d 额度，尚缺 %d", quota, quota-p.Quota))
	}
	if c.Amount < 0 || c.Amount > w.Defs[Money].High() {
		return w.Reject(i, "启动资金无效")
	}
	if c.Amount > 0 && !isFixed(c.Kind) {
		b.Fuel = c.Amount
	}
	v, err := w.valuation(b.BOM)
	if err != nil || v <= b.Value*100 {
		return w.Reject(i, "原料未注册或制造不满足严格折损")
	}
	local := b.BOM.Clone()
	local.Add(Money, w.Cost()+b.Fuel)
	if !h.Bag.Has(local) {
		for _, k := range Keys(local) {
			if h.Bag[k] < local[k] {
				return w.Reject(i, fmt.Sprintf("本地还缺 %d %s，须先运抵生产点", local[k]-h.Bag[k], k))
			}
		}
	}
	after := h.Bag.Changed(local, nil)
	bag := Stock{Money: b.Fuel}
	if !w.validStock(after) || !w.validStock(bag) {
		return w.Reject(i, "制造后超过世界容量")
	}
	// Commit occupancy, material bill, initial balance and actual loads together.
	w.Counter++
	id := fmt.Sprintf("u%d", w.Counter)
	e := &Entity{ID: id, Owner: p.ID, Kind: b.Kind, Level: "T2", Name: fmt.Sprintf("%d 号%s", w.Counter, b.Name), Home: h.ID, Source: h.Source, Destination: h.At, At: c.At, Bag: bag, Value: b.Value, HP: b.HP, MaxHP: b.HP, Fixed: isFixed(b.Kind), SpawnTick: w.Tick, Cards: slices.Clone(c.Cards)}
	w.applySignal(e)
	before := h.Bag
	h.Bag = after
	p.Quota -= quota
	p.Spent += quota
	p.Loaded += len(c.Cards)
	w.Units[id] = e
	return w.Log(Event{Actor: h.ID, Target: id, At: e.At, Action: "生产", OK: true, Rule: i.Rule + " · " + cardsLabel(c.Cards), Request: c.Request, Reason: fmt.Sprintf("%s 出生 · 制造投入 %d，内含价值 %d，启动转账 %d", e.Name, b.BOM[Money], b.Value, b.Fuel), Before: before, After: after.Clone(), OtherAfter: bag.Clone(), Fee: w.Cost(), Quota: quota})
}
func (w *World) paid(i Intent, reason string, e *Entity, prev Stock, other, after Stock) Result {
	return w.Log(Event{Actor: e.ID, Target: i.Cmd.Target, Action: Verb(i.Cmd.Op), Request: i.Cmd.Request, Rule: i.Rule, Reason: reason, Fee: w.Cost(), Before: prev, After: e.Bag.Clone(), OtherBefore: other, OtherAfter: after, OK: true})
}
func (w *World) move(i Intent) Result {
	c := i.Cmd
	e := w.Units[c.Actor]
	if !e.T2() || e.Fixed || !w.Has(e, "route") {
		return w.Reject(i, "固定建筑不可移动，或未启用寻路")
	}
	if !w.In(c.At) || c.At.Dist(e.At) != 1 || w.Block(c.At) || w.Occupant(c.At) != nil {
		return w.Reject(i, "目标已占用、受阻或距离超过一步")
	}
	if e.Bag[Money] < w.Cost() {
		return w.Reject(i, fmt.Sprintf("%s 本地还缺 %d credit，无法移动", e.At, w.Cost()-e.Bag[Money]))
	}
	prev := e.Bag.Clone()
	e.At = c.At
	w.applySignal(e)
	e.Bag[Money] -= w.Cost()
	return w.paid(i, fmt.Sprintf("前进到 %s · 消耗 %d credit", e.At, w.Cost()), e, prev, nil, nil)
}
func (w *World) breakRock(i Intent) Result {
	e := w.Units[i.Cmd.Actor]
	p := i.Cmd.At
	if !e.T2() || e.Fixed || !w.Has(e, "break") || !w.In(p) || e.At.Dist(p) != 1 || w.peek(p)[Rock] <= 0 {
		return w.Reject(i, "需要相邻的自然障碍和破障策略")
	}
	if e.Bag[Money] < w.Cost() {
		return w.Reject(i, "破障费不足，耐久保持不变")
	}
	c := w.cell(p)
	prev, rock := e.Bag.Clone(), c.Values.Clone()
	e.Bag[Money] -= w.Cost()
	c.Values[Rock]--
	msg := fmt.Sprintf("%s 障碍耐久剩余 %d", p, c.Values[Rock])
	if c.Values[Rock] == 0 {
		msg += "，通路和视线恢复"
	}
	return w.paid(i, msg, e, prev, rock, c.Values.Clone())
}
func reach(e *Entity) int {
	if e.Kind == "tower" {
		return 5
	}
	return 3
}
func enemyT2(actor, target *Entity) bool {
	return actor.Active() && target.Active() && target.T2() && actor.Owner != "" && target.Owner != "" && actor.Owner != target.Owner
}

func (w *World) attack(i Intent) Result {
	e, u := w.Units[i.Cmd.Actor], w.Units[i.Cmd.Target]
	// Recheck both identities at settlement, even for orders that were
	// already accepted or planned before ownership changed.
	if !e.Owns(i.Player) || !enemyT2(e, u) {
		return w.Reject(i, "只能攻击敌方单位或建筑")
	}
	if !e.T2() || !w.Has(e, "strike") || e.At.Dist(u.At) > reach(e) || !w.Sees(e, u.At) {
		return w.Reject(i, "目标非敌方、超出射程或弹道受阻")
	}
	if e.Bag[Money] < w.Cost() {
		return w.Reject(i, "攻击费不足，未造成伤害")
	}
	prev, hp := e.Bag.Clone(), u.HP
	e.Bag[Money] -= w.Cost()
	u.HP = max(0, u.HP-2)
	msg := fmt.Sprintf("击中%s，耐久 %d → %d", u.Name, hp, u.HP)
	if u.HP == 0 {
		e.Kills++
		delete(w.Units, u.ID)
		msg += "，已摧毁并释放占位"
		w.Log(Event{Owner: u.Owner, Actor: u.ID, Target: e.ID, At: u.At, Action: "损毁", OK: true, Reason: "单位损毁，随身物资损失", Before: u.Bag.Clone()})
	}
	return w.paid(i, msg, e, prev, Stock{"耐久": hp}, Stock{"耐久": u.HP})
}
func (w *World) Protects(h *Entity) bool {
	if !h.Active() {
		return false
	}
	if h.Level == "T4" {
		return h.Intercept && h.Maintained && w.Has(h, "aegis")
	}
	if h.Intercept && h.Maintained && w.Has(h, "intercept") {
		return true
	}
	for _, e := range w.Units {
		if e.T2() && e.Owner == h.Owner && e.Maintained && e.Intercept && e.At.Dist(h.At) <= 1 && w.Has(e, "shield") {
			return true
		}
	}
	return false
}
func (w *World) invade(i Intent) Result {
	e, h := w.Units[i.Cmd.Actor], w.Units[i.Cmd.Target]
	if !e.T2() || e.Fixed || !w.Has(e, "drop") || !h.Active() || !h.Core() && h.Level != "T4" || e.Owner == h.Owner || e.At != h.At || e.SpawnTick >= w.Tick {
		return w.Reject(i, "需先抵达敌方本体，再用独立动作投放 T1")
	}
	addr := "control/" + h.ID
	if _, exists := w.Binds[addr]; exists {
		return w.Reject(i, "T1V 已绑定")
	}
	if w.Protects(h) {
		i.Rule = "intercept"
		if h.Level == "T4" {
			i.Rule = "aegis"
		}
		w.Log(Event{Actor: h.ID, Target: e.ID, Rule: i.Rule, Action: "拦截", OK: true, At: h.At, Reason: "已生效的防御阻止了同格投放，未生成入侵绑定"})
		return w.Reject(i, "投放已被预先生效的防御拦截")
	}
	if e.Bag[Money] < w.Cost() {
		return w.Reject(i, "缺少投放费")
	}
	id := "t1-" + h.ID
	t := &Entity{ID: id, Level: "T1", Name: "局部接管", At: h.At, Home: h.ID, Owner: e.Owner, Fixed: true, Bag: Stock{}, Binding: addr, Cards: []string{"local"}, SpawnTick: w.Tick}
	// Check the local T1 program and exact destination before committing
	// any charge, binding or change of control. Reaching the tile alone is inert.
	if w.Units[id] != nil || !w.Has(t, "local") || w.CheckCard(w.Cards["local"], true) != nil {
		return w.Reject(i, "同格干预策略无效，未完成投放")
	}
	if h.Level == "T4" {
		d := w.Defs["核心稳定度"]
		if d.Owner != "T4" || !d.Protected || d.Scope != "entity" || !d.Valid(0) || h.Bag[d.Name] <= 0 {
			return w.Reject(i, "中枢本体绑定无效")
		}
	}
	before := e.Bag.Clone()
	e.Bag[Money] -= w.Cost()
	h.Disabled = true
	h.Invader = id
	h.Maintained = false
	w.Units[id] = t
	w.Binds[addr] = Binding{ID: id, Rule: "local", At: e.At}
	var pre, post Stock
	if h.Level == "T4" {
		pre = Stock{"核心稳定度": h.Bag["核心稳定度"]}
		h.Bag["核心稳定度"] = 0
		post = Stock{"核心稳定度": 0}
	}
	w.Log(Event{Actor: h.ID, Owner: h.Owner, At: h.At, Action: "失能", Rule: "local", Target: id, OK: true, Reason: "本体被攻入，未提交的主动动作取消。所有权和占位保留。"})
	i.Rule += " → local"
	msg := "T1 已绑定同格本体，完成攻入"
	if h.Level == "T4" {
		msg += fmt.Sprintf("，核心稳定度 %d → 0", pre["核心稳定度"])
	}
	return w.paid(i, msg, e, before, pre, post)
}
func (w *World) defense(i Intent) Result {
	e := w.Units[i.Cmd.Actor]
	c := i.Cmd
	if !e.Core() && !e.T2() || c.Mode != "open" && c.Mode != "lock" && c.Mode != "allow" && c.Mode != "intercept" && c.Mode != "both" {
		return w.Reject(i, "无效的防御请求")
	}
	lock := c.Mode == "lock" || c.Mode == "allow" || c.Mode == "both"
	intercept := c.Mode == "intercept" || c.Mode == "both"
	allow := ""
	if lock && (!e.Core() || !w.Has(e, "lock")) || intercept && (e.Core() && !w.Has(e, "intercept") || e.T2() && !w.Has(e, "shield")) {
		return w.Reject(i, "请先装载匹配的防御策略")
	}
	if c.Mode == "allow" {
		u := w.Units[c.Target]
		if !w.Has(e, "allow") || !u.T2() || u.Fixed || !u.Owns(e.Owner) {
			return w.Reject(i, "须有放行卡并指定一个己方运输员")
		}
		allow = u.ID
	}
	fee := w.Cost()
	if (lock || intercept) && !e.Maintained {
		fee += w.Config.Upkeep
	}
	if e.Bag[Money] < fee {
		return w.Reject(i, "不足以支付设置与首期维护费")
	}
	prev := e.Bag.Clone()
	e.Bag[Money] -= fee
	e.Block = lock
	e.Intercept = intercept
	e.Maintained = lock || intercept
	e.Allowed = allow
	return w.Log(Event{Actor: e.ID, Action: "布防", Rule: c.Mode, Request: c.Request, OK: true, Reason: "新策略于下一步拦截，维护费按世界周期结算", Before: prev, After: e.Bag.Clone(), Fee: fee})
}
