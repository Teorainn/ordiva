package sim

import (
	"errors"
	"fmt"
	"strings"
	"unicode"
	"unicode/utf8"
)

func (w *World) initDefs(blank bool) {
	def := func(name, scope, kind, use string, cap, cents int, lock bool) {
		w.Defs[name] = Variable{Name: name, Scope: scope, Type: kind, Min: 0, Max: cap, IncludeMin: true, Cents: cents, Owner: "T4", Use: use, Protected: lock, Version: 1}
	}
	def(Money, "stock", "int", "本地行动与生产", w.Config.Cap, 100, true)
	def(Signal, "cell", "int", "0 无指令，1 待命，2 行动。全房规则可被同格信标覆盖", 3, 0, true)
	def(Node, "cell", "bool", "按期发行 credit", 2, 0, true)
	def(Rock, "cell", "int", "阻挡视线、弹道与移动", 100, 0, true)
	def("核心稳定度", "entity", "int", "T4 本体的世界内状态", 101, 0, true)
	def("风向", "global", "int", "全域风向编号", 8, 0, false)
	w.Globals["风向"] = 2
	if !blank {
		def(Wood, "stock", "int", "砌筑墙体或加工木板", w.Config.Cap, 1000, false)
		def(Stone, "stock", "int", "建造塔基", w.Config.Cap, 800, false)
		def(Board, "stock", "int", "组装本地 credit 库", w.Config.Cap, 1800, false)
		for _, r := range []Recipe{
			{Wood, "墙体原料", Stock{Money: 11}, Stock{Wood: 1}, 100},
			{Stone, "塔基原料", Stock{Money: 9}, Stock{Stone: 1}, 100},
			{Board, "库房原料", Stock{Wood: 2}, Stock{Board: 1}, 200},
			{"回收木材", "销毁原料，按世界规则回收", Stock{Wood: 1}, Stock{Money: 9}, 100},
		} {
			w.Recipes[r.Name] = r
		}
	}
}
func safeName(s string) bool {
	if strings.TrimSpace(s) != s || s == "" || utf8.RuneCountInString(s) > 28 || reserved(s) {
		return false
	}
	for _, ch := range s {
		if !unicode.IsLetter(ch) && !unicode.IsNumber(ch) && ch != '_' && ch != '-' && ch != '·' && ch != ' ' {
			return false
		}
	}
	return true
}
func (w *World) register(d Variable) error {
	if !safeName(d.Name) {
		return errors.New("名称无效，tick 及底层地址受保留")
	}
	if _, ok := w.Defs[d.Name]; ok {
		return errors.New("已注册同名变量")
	}
	if d.Min < -1000000 || d.Max > 1000000 || d.Min > d.Max || !d.Valid(d.Default) {
		return errors.New("默认值或端点无效")
	}
	if d.Type != "bool" && d.Type != "int" {
		return errors.New("类型须为布尔或整数")
	}
	if d.Type == "bool" && (d.Low() != 0 || d.High() != 1) {
		return errors.New("布尔值仅允许 0 和 1")
	}
	if d.Scope == "stock" {
		if d.Type != "int" || d.Low() != 0 || d.Default != 0 || d.Cents < 1 || d.Cents > 100000000 || d.Use == "" || d.Evolution != nil {
			return errors.New("资源需要正单价、用途和零初始库存")
		}
	} else if d.Scope != "global" && d.Scope != "cell" && d.Scope != "entity" {
		return errors.New("作用域不支持")
	}
	if d.Evolution != nil {
		a := d.Evolution
		if d.Scope != "cell" && d.Scope != "global" || a.Mode != "linear" || a.Period < 1 || a.Period > 1000000 || a.Delta < -1000000 || a.Delta > 1000000 || a.Delta == 0 || !d.Valid(a.Limit) || a.Delta > 0 && a.Limit < d.Default || a.Delta < 0 && a.Limit > d.Default {
			return errors.New("无决策 T1 必须提供可验证的定速演化与上限")
		}
		a.Start = w.Tick
		d.Protected = true
	}
	d.Owner = "T4"
	d.Version = 1
	w.Defs[d.Name] = d
	if d.Scope == "global" {
		w.Globals[d.Name] = d.Default
	}
	return nil
}
func (w *World) Read(name string, values Stock, tick int) (int, bool) {
	if reserved(name) {
		return 0, false
	}
	d, ok := w.Defs[name]
	if !ok {
		return 0, false
	}
	v, has := values[name]
	if !has {
		v = d.Default
	}
	if a := d.Evolution; a != nil {
		v = d.Default + (max(0, tick-a.Start)/a.Period)*a.Delta
		if a.Delta > 0 {
			v = min(v, a.Limit)
		} else {
			v = max(v, a.Limit)
		}
	}
	return v, true
}
func (w *World) restrictedStock(s Stock) bool {
	for k := range s {
		if w.Restricted[k] {
			return true
		}
	}
	return false
}
func (w *World) validStock(s Stock) bool {
	for k, n := range s {
		d, ok := w.Defs[k]
		if !ok || !d.Valid(n) {
			return false
		}
	}
	return true
}
func (w *World) free(s Stock, k string) int { return w.Defs[k].High() - s[k] }

// All prices are in hundredths of credit, never binary floats. Inventory steps are integers.
func (w *World) valuation(s Stock) (int, error) {
	if len(s) > 24 {
		return 0, errors.New("配方种类过多")
	}
	total := 0
	for k, n := range s {
		d, ok := w.Defs[k]
		if !ok || d.Scope != "stock" || n <= 0 || n > 1000000 {
			return 0, errors.New("配方包含未知资源或数量无效")
		}
		total += n * d.Cents
	}
	return total, nil
}
func (w *World) Quote(r Recipe) (int, int, error) {
	in, err := w.valuation(r.In)
	if err != nil {
		return 0, 0, err
	}
	out, err := w.valuation(r.Out)
	if err != nil {
		return 0, 0, err
	}
	if !safeName(r.Name) || r.Use == "" || r.Loss <= 0 || in <= out || out <= 0 || in-out < r.Loss {
		return in, out, errors.New("全部产物必须严格折损，并满足正损耗与用途约束")
	}
	return in, out, nil
}
func Price(cents, loss int) (up, minCharge, down, recover int) {
	return (cents + 99) / 100, max((cents+loss+99)/100, cents/100+1), cents / 100, max(0, min((cents-loss)/100, (cents-1)/100))
}
func (w *World) craft(i Intent) Result {
	c := i.Cmd
	h := w.Units[c.Actor]
	r, ok := w.Recipes[c.Name]
	if !h.Core() || !h.Active() || !h.Owns(i.Player) || !ok || w.restrictedStock(r.In) || w.restrictedStock(r.Out) {
		return w.Reject(i, "需要可用的本房生产点与有效配方")
	}
	in, out, err := w.Quote(r)
	if err != nil {
		return w.Reject(i, err.Error())
	}
	cost := r.In.Clone()
	cost.Add(Money, w.Cost())
	if !h.Bag.Has(cost) {
		return w.Reject(i, "生产点的本地原料或行动费不足")
	}
	after := h.Bag.Changed(cost, r.Out)
	if !w.validStock(after) {
		return w.Reject(i, "产物库存将越界，全部回退")
	}
	prev := h.Bag
	h.Bag = after
	return w.logActor(Event{OK: true, Actor: h.ID, Action: "制造", Fee: w.Cost(), Rule: c.Name, Request: c.Request, Reason: fmt.Sprintf("%s · 投入 %d.%02d，产出 %d.%02d，另付行动费 %d", r.Name, in/100, in%100, out/100, out%100, w.Cost()), Before: prev, After: after.Clone()})
}
func (w *World) transfer(i Intent) Result {
	c := i.Cmd
	e := w.Units[c.Actor]
	u := w.Units[c.Target]
	p := c.At
	if !e.T2() || !e.Active() || !e.Owns(i.Player) || e.Fixed {
		return w.Reject(i, "只有本方移动 T2 可搬运")
	}
	if c.Target != "" && (u == nil || u.ID == e.ID || u.Level == "T4" || u.Level == "T1" || !u.Active()) {
		return w.Reject(i, "不合法的交接对象")
	}
	if u != nil {
		p = u.At
	}
	if !w.In(p) || u == nil && p != e.At || u != nil && (e.At.Dist(p) > 1 || !w.Sight(e.At, p)) {
		return w.Reject(i, "须站在货物所在格，或抵达目标的相邻可通行位置")
	}
	if c.Op == "collect" && (!w.Has(e, "gather") || u != nil || w.peek(p)[Node] != 1) {
		return w.Reject(i, "需要采集策略及脚下的负熵点")
	}
	if c.Op == "withdraw" && (u == nil || !u.Owns(e.Owner)) {
		return w.Reject(i, "无权从对方库存取货")
	}
	if c.Op != "deposit" && c.Op != "withdraw" && c.Op != "collect" {
		return w.Reject(i, "不支持的交接动作")
	}
	goods := c.Goods
	if len(goods) == 0 {
		k := c.Item
		if k == "" {
			k = Money
		}
		goods = Stock{k: c.Amount}
	}
	if w.restrictedStock(goods) {
		return w.Reject(i, "没有此资源的交接权限")
	}
	if _, err := w.valuation(goods); err != nil {
		return w.Reject(i, err.Error())
	}
	if c.Op == "collect" && (len(goods) != 1 || goods[Money] <= 0) {
		return w.Reject(i, "采集仅可取走已发行的 credit")
	}
	if u != nil && u.Core() && u.Block && u.Maintained && !(c.Op == "deposit" && u.Allowed == e.ID && e.Owner == u.Owner && w.Has(u, "allow")) {
		i.Rule = "lock"
		return w.Reject(i, fmt.Sprintf("「封锁外部写入」拦住了%s，%s 仍带着 %d。可在生产点放行指定运输员。", Verb(c.Op), e.Name, e.Bag[Money]))
	}
	var other Stock
	if u != nil {
		other = u.Bag
	} else {
		w.settleCell(p, w.Tick)
		other = w.peek(p)
	}
	mine := e.Bag
	fee := w.Cost()
	pay := Stock{Money: fee}
	if c.Op == "deposit" {
		for k, n := range goods {
			pay.Add(k, n)
		}
	}
	if !mine.Has(pay) {
		return w.Reject(i, "携带的货物或本地行动费不足，须先预留交付费")
	}
	next := mine.Changed(pay, nil)
	nextOther := other.Clone()
	if c.Op == "deposit" {
		for _, k := range Keys(goods) {
			n := goods[k]
			if n > w.free(other, k) {
				if u != nil && !u.Owns(e.Owner) {
					return w.Reject(i, "对方无法接收这笔交付，物资未变")
				}
				return w.Reject(i, fmt.Sprintf("当前携带 %d %s，目标只能再放 %d，本次交付 %d 已取消", mine[k], k, w.free(other, k), n))
			}
			nextOther.Add(k, n)
		}
	} else {
		if !other.Has(goods) {
			return w.Reject(i, "来源余量不足，整笔未取走")
		}
		for k, n := range goods {
			next.Add(k, n)
			nextOther.Add(k, -n)
		}
		if c.Op == "collect" {
			home := w.Units[e.Home]
			if home == nil {
				return w.Reject(i, "尚未绑定交付点")
			}
			route := w.Route(e.At, home.At, 1)
			if route == nil || next[Money] <= (len(route)+2)*fee {
				return w.Reject(i, "回程不通或无法预留交付和下次取货费")
			}
		}
	}
	if !w.validStock(next) || !w.validStock(nextOther) {
		return w.Reject(i, "交接后将超出库存范围，全部回退")
	}
	e.Bag = next
	if c.Op == "collect" {
		e.Cargo += goods[Money]
	} else if c.Op == "deposit" {
		e.Cargo = max(0, e.Cargo-goods[Money])
	}
	e.Cargo = min(e.Cargo, e.Bag[Money])
	if u != nil {
		u.Bag = nextOther
		if u.T2() {
			u.Cargo = min(u.Cargo, u.Bag[Money])
		}
	} else {
		w.cell(p).Values = nextOther
	}
	if c.Op == "deposit" && u != nil && u.Core() {
		// On an automatic delivery any remainder was reserved for the next
		// withdrawal. Do not count that same credit a second time as cargo.
		if e.Returning && u.ID == e.Home && i.Rule != "manual" {
			e.Cargo = 0
		}
		e.Returning = false
		e.Trips++
		w.Stats["已交付"] += goods[Money]
	}
	labels := []string{}
	for _, k := range Keys(goods) {
		labels = append(labels, fmt.Sprintf("%d %s", goods[k], k))
	}
	return w.logActor(Event{Actor: e.ID, Target: c.Target, Action: Verb(c.Op), Reason: fmt.Sprintf("%s · %s %s", p, Verb(c.Op), strings.Join(labels, "、")), Rule: i.Rule, Request: c.Request, OK: true, Fee: fee, Before: mine.Clone(), After: next.Clone(), OtherBefore: other.Clone(), OtherAfter: nextOther.Clone()})
}
