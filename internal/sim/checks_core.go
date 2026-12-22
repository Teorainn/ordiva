package sim

import (
	"reflect"
	"slices"
)

func (p *probe) lab() *World              { return p.start(Spec{Mode: "lab", Players: 2, Extra: true}) }
func (p *probe) tutorial() *World         { return p.start(Spec{Mode: "tutorial"}) }
func one(player string, c Command) Intent { return Intent{Player: player, Cmd: c, Rule: "probe"} }
func (p *probe) tick(player string, cmd Command) Result {
	w := p.w
	cmd.Request = uidInProbe(w, cmd.Actor)
	r := w.Command(player, cmd, true)
	if !r.Queued {
		return r
	}
	w.Step()
	return w.Results[cmd.Request]
}
func uidInProbe(w *World, id string) string {
	return id + "." + w.Core(0).At.String() + "." + Pos{w.Tick, w.Seq}.String()
}
func init() {
	cases[1] = func(p *probe) {
		w := p.lab()
		for _, pos := range []Pos{w.Core(0).At.Add(Pos{1, 0}), w.Core(0).At.Add(Pos{-1, 0})} {
			r := w.produce(one("p1", Command{Actor: "h1", At: pos, Kind: "courier"}))
			p.require(r.OK, "生产 %s · %s", pos, r.Message)
		}
		p.require(w.Validate() == nil, "不同格同时存在")
		bad := w.Clone()
		bad.Units["u2"].At = bad.Units["u1"].At
		p.require(bad.Validate() != nil, "拒绝 T2 叠放")
		bad = w.Clone()
		bad.Units["h2"].At = bad.Core(0).At
		p.require(bad.Validate() != nil, "拒绝 T3 重复绑定")
		bad = w.Clone()
		bad.Binds[ClockAddress] = Binding{ID: "second"}
		p.require(bad.Validate() != nil, "拒绝覆盖 T1 时钟绑定")
		p.require(!w.Command("p1", Command{Op: "move", Actor: "world", At: w.Units["u1"].At}, true).OK, "T4 无权覆盖占位")
	}
	cases[2] = func(p *probe) {
		w := p.start(Spec{Mode: "lab", Players: 2, Scenario: "race"})
		again := w.Clone()
		// Turn the same planned moves into queued player inputs in opposite order.
		for _, pos := range w.crossingStarts() {
			u := w.Occupant(pos)
			i := one(u.Owner, Command{Actor: u.ID, Op: "move", At: w.crossingTarget()})
			w.Pending = append(w.Pending, i)
			again.Pending = append([]Intent{i}, again.Pending...)
		}
		w.Step()
		again.Step()
		x := w.Occupant(w.crossingTarget())
		y := again.Occupant(w.crossingTarget())
		p.require(x != nil && y != nil && x.ID == y.ID && w.Stats["移动"] == 1 && w.Stats["拒绝"] == 1, "一个成功、一个原地保留，同种子重放一致")
		p.require(reflect.DeepEqual(again.Events, w.Events), "输入到达顺序反转，结果和账本相同 · 胜者 %s", x.ID)
	}
	cases[3] = func(p *probe) {
		w := p.lab()
		center := w.RoomCenter(0)
		for j, at := range [][]Pos{nil, {center.Add(Pos{-Radius, 0}), center.Add(Pos{0, Radius})}} {
			mode := []string{"hold", "resume"}[j]
			r := p.tick("p1", Command{Op: "regulate", Actor: "h1", Mode: mode, Targets: at})
			count := 0
			for x := -Radius; x <= Radius; x++ {
				for y := -Radius; y <= Radius; y++ {
					if w.policy(center.Add(Pos{x, y})) == mode {
						count++
					}
				}
			}
			p.require(r.OK && count == []int{Side * Side, 2}[j], "%s", r.Message)
		}
		p.require(!p.tick("p1", Command{Op: "regulate", Actor: "h1", Mode: "hold", Targets: []Pos{w.Core(1).At}}).OK, "跨房管理被拒")
		p.require(!p.tick("p1", Command{Op: "regulate", Actor: "h1", Mode: "mint"}).OK, "未知管理策略被拒")
		w = p.tutorial()
		p.require(!p.tick("p1", Command{Op: "regulate", Actor: "u1", Mode: "hold"}).OK, "移动单位不能冒用管理权")
		w = p.start(Spec{Mode: "lab", Players: 1, Scenario: "beacon"})
		u := w.Units["signal1"]
		c := Command{Actor: u.ID, Target: "h1", Op: "write", At: u.At.Add(Pos{-2, 0}), Mode: "resume", Name: Signal}
		p.require(!p.tick("p1", c).OK && u.Bag[Money] == 10, "信标远写失败，未收费")
		c.At = u.At
		w.Pending = []Intent{one("p1", Command{Op: "regulate", Actor: "h1", Mode: "hold"}), one("p1", c)}
		w.Step()
		p.require(w.policy(u.At) == "resume" && w.policy(u.At.Add(Pos{-2, 0})) == "hold" && u.Bag[Money] == 9 && w.Stats["行动费"] == 2, "同阶段 T1 写入保留，T3 只覆盖其他 224 格")
	}
	cases[4] = func(p *probe) {
		w := p.lab()
		a, b := w.Core(0), w.Core(2)
		a.Bag[Money] = 0
		prev := b.Bag.Clone()
		r := w.produce(one("p1", Command{Actor: a.ID, Kind: "courier", At: a.At.Add(Pos{1, 0})}))
		p.require(a.Owner == b.Owner && !r.OK && reflect.DeepEqual(b.Bag, prev), "同一玩家的异房余额不能用于本地生产 · %s", r.Message)
		// Carry the actual debit across the intervening room along the causeway.
		r = w.produce(one("p1", Command{Actor: b.ID, At: b.At.Add(Pos{-1, 0}), Kind: "courier", Amount: 120}))
		u := w.Units[r.ID]
		p.require(r.OK && b.Bag[Money] == prev[Money]-181, "乙房制造并拨付 120 启动资金")
		u.Hold = true
		path := w.Route(u.At, a.At, 1)
		for _, at := range path {
			if !p.tick("p1", Command{Op: "move", Actor: u.ID, At: at}).OK {
				panic("跨房运输失败")
			}
		}
		p.require(len(path) >= Side && p.tick("p1", Command{Op: "deposit", Actor: u.ID, Target: a.ID, Amount: 69}).OK && u.Bag[Money] == 50-len(path), "共走 %d 格，甲房实收 69，交付后随身 %d", len(path), u.Bag[Money])
		p.require(p.tick("p1", Command{Op: "produce", Actor: a.ID, At: a.At.Add(Pos{-1, 0}), Kind: "courier"}).OK && a.Bag[Money] == 0, "实物运抵后成功生产")
	}
	cases[5] = func(p *probe) {
		w := p.start(Spec{Mode: "lab", Players: 1, Scenario: "capacity"})
		at := w.Core(0).At.Add(Pos{1, 0})
		u := w.Occupant(at)
		u.At = at.Add(Pos{1, 0})
		p.require(w.move(one("p1", Command{Actor: u.ID, At: at, Op: "move"})).OK, "随身 400 进入地面有 700 的空格")
		for _, n := range []int{400, 300, 299} {
			r := p.tick("p1", Command{Op: "deposit", Actor: u.ID, At: at, Amount: n, Item: Wood})
			p.require(r.OK == (n == 299) && (n == 299 || u.Bag[Wood] == 400 && w.peek(at)[Wood] == 700) && u.Bag[Wood]+w.peek(at)[Wood] == 1100, "交付 %d → %s", n, r.Message)
		}
		p.require(w.peek(at)[Wood] == 999 && u.Bag[Wood] == 101, "地面 999、随身 101")
	}
	cases[6] = func(p *probe) {
		w := p.start(Spec{Mode: "lab", Players: 1, Scenario: "capacity"})
		at := w.Core(0).At.Add(Pos{1, 0})
		e := w.Occupant(at)
		e.Bag[Stone] = 1
		w.cell(at).Values[Stone] = 999
		mine, cell := e.Bag.Clone(), w.peek(at).Clone()
		r := p.tick("p1", Command{Op: "deposit", Actor: e.ID, At: at, Goods: Stock{Wood: 299, Stone: 1}})
		p.require(!r.OK && reflect.DeepEqual(mine, e.Bag) && reflect.DeepEqual(cell, w.peek(at)), "石材超界，木材与行动费整笔回退")
		e.Bag[Money] = 10
		for j := 0; j < 2; j++ {
			r = w.transfer(one("p1", Command{Op: "deposit", Actor: e.ID, At: at, Amount: 9}))
			p.require(r.OK == (j == 0), "支出第 %d 笔 · %s", j+1, r.Message)
		}
	}
	cases[7] = func(p *probe) {
		w := p.start(Spec{Mode: "lab", Blank: true, Players: 1})
		d := Variable{Name: Wood, Type: "int", Scope: "stock", IncludeMin: true, Max: 1000, Cents: 1000, Use: "试验"}
		p.require(w.Command("p1", Command{Op: "register", Actor: "h1", Variable: &d}, false).OK && w.Core(0).Bag[Wood] == 0, "木材注册但未生成实物")
		for _, k := range []string{Money, Node} {
			p.require(!w.Command("p1", Command{Op: "setVar", Name: k, Value: 1}, true).OK, "拒绝直接改写 %s", k)
		}
	}
	cases[8] = func(p *probe) {
		w := p.lab()
		if err := w.register(Variable{Name: "主品", Type: "int", Scope: "stock", IncludeMin: true, Max: 1000, Cents: 9500, Use: "测试"}); err != nil {
			panic(err)
		}
		for _, entry := range [][3]int{{10, 10, 0}, {11, 10, 1}, {100, 99, 1}, {100, 100, 0}, {100, 101, 0}} {
			in, out, pass := entry[0], entry[1], entry[2]
			output := Stock{Wood: 1}
			if out > 10 {
				output = Stock{"主品": 1, Money: out - 95}
			}
			_, _, err := w.Quote(Recipe{Name: "校验", Use: "对照", In: Stock{Money: in}, Out: output, Loss: 1})
			h := w.Core(0)
			before := h.Bag.Clone()
			w.Recipes["校验"] = Recipe{Name: "校验", Use: "对照", In: Stock{Money: in}, Out: output, Loss: 1}
			x := p.tick("p1", Command{Op: "craft", Actor: h.ID, Name: "校验"})
			p.require((err == nil) == (pass == 1) && x.OK == (pass == 1) && (x.OK && h.Bag[Money] == before[Money]-in-1+output[Money] || !x.OK && reflect.DeepEqual(h.Bag, before)), "投入 %d / 产值 %d，允许 %t", in, out, err == nil)
			delete(w.Recipes, "校验")
		}
	}
	cases[9] = func(p *probe) {
		w := p.lab()
		h := w.Core(0)
		credit := w.Players["p1"]
		c := Command{Op: "produce", Actor: h.ID, At: h.At.Add(Pos{1, 0}), Kind: "courier"}
		h.Bag[Money] = 68
		p.require(!w.produce(one("p1", c)).OK && h.Bag[Money] == 68, "本地缺 1，拒绝生产")
		h.Bag[Money] = 100
		credit.Chip = 3
		p.require(!w.produce(one("p1", c)).OK && h.Bag[Money] == 100, "装载缺 1，整笔回退")
		credit.Chip = 10
		res := w.produce(one("p1", c))
		p.require(res.OK && w.Units[res.ID].Value == 50 && h.Bag[Money] == 31, "60 制造 + 1 行动 + 8 启动，内含价值 50")
		h.Bag[Money] = 100
		p.require(!w.produce(one("p1", c)).OK && h.Bag[Money] == 100 && credit.Chip == 6, "重复占格未扣费")
	}
	cases[10] = func(p *probe) {
		w := p.lab()
		c := Command{Actor: "h1", Op: "generate", Goal: "带回 30，来源空了先回来"}
		r := w.Generate("p1", c, "mock", Mock)
		p.require(r.OK, "模拟生成成功")
		before := w.Players["p1"].TokenSpent
		for _, d := range Directions[:3] {
			x := w.produce(one("p1", Command{Actor: "h1", Kind: "courier", At: w.Core(0).At.Add(d), Cards: []string{r.Card}}))
			p.require(x.OK, "装载到 %s", x.ID)
			for j := 0; j < 100; j++ {
				on, _ := Eval(w.Equipped(w.Units[x.ID], "haul").When, Facts{Cargo: 30})
				if !on {
					panic("触发失败")
				}
			}
		}
		p.require(before == w.Config.GenFee && w.Players["p1"].TokenSpent == before && w.Players["p1"].ChipSpent == 3*w.Config.LoadFee, "300 次触发，生成扣 %d Token，装载扣 %d Chip", before, w.Players["p1"].ChipSpent)
	}
	cases[11] = func(p *probe) {
		w := p.tutorial()
		u := w.Players["p1"]
		u.Token, u.Chip = 0, 0
		r := w.Generate("p1", Command{Actor: "h1", Goal: "带回 30"}, "mock", Mock)
		p.require(!r.OK, "Token 不足不能生成")
		w.Advance(6, true)
		p.require(w.Units["u1"].Trips == 1, "无 Token 和 Chip 正常回运")
		w.Advance(30, true)
		w.Advance(30, true)
		p.require(u.Token == w.Config.TokenGrant && u.Chip == w.Config.ChipGrant, "重复读取不重复发放 · %d Token / %d Chip", u.Token, u.Chip)
	}
	cases[12] = func(p *probe) {
		w := p.lab()
		c := Command{Actor: "h1", Goal: "带回 30", Op: "generate"}
		a := w.Generate("p1", c, "mock", Mock)
		b := w.Generate("p1", c, "mock", Mock)
		p.require(a.OK && b.Cached && a.Card == b.Card, "同目标同身份复用")
		version := w.Clone()
		v := version.Cards["base"]
		v.Version++
		version.Cards["base"] = v
		next := version.Generate("p1", c, "mock", Mock)
		p.require(next.OK && !next.Cached && next.Card != a.Card, "插件版本更改后重新生成")
		if load := w.load(Intent{Player: "p1", Cmd: Command{Actor: "h1", Cards: []string{"factory"}}}); !load.OK {
			panic(load.Message)
		}
		changed := w.Generate("p1", c, "mock", Mock)
		p.require(changed.OK && !changed.Cached && changed.Card != a.Card, "装入再生产后不复用原能力缓存")
		c.Actor = "h2"
		d := w.Generate("p2", c, "mock", Mock)
		p.require(d.OK && !d.Cached && d.Card != a.Card, "玩家之间不共享私有卡")
		unit := p.spawn(w.Core(0), "courier", Pos{1, 0})
		request := Command{Actor: unit.ID, Goal: "带回 30", Op: "generate"}
		generated := w.Generate("p1", request, "mock", Mock)
		p.require(generated.OK && p.recharge(unit, generated.Card).OK && w.Generate("p1", request, "mock", Mock).Cached, "装载刚生成的目标后可继续复用")
		other := w.Generate("p1", Command{Actor: unit.ID, Goal: "带回 40", Op: "generate"}, "mock", Mock)
		p.require(other.OK && p.recharge(unit, other.Card).OK, "装载另一张同类卡")
		recheck := w.Generate("p1", request, "mock", Mock)
		p.require(recheck.OK && !recheck.Cached && recheck.Card != generated.Card, "只更换同类已装版本也隔离缓存")
		key := w.CacheKey("p1", request, "mock")
		ability := w.Cards["route"]
		ability.Version++
		w.Cards["route"] = ability
		p.require(key != w.CacheKey("p1", request, "mock"), "引用的寻路能力版本改变后隔离缓存")
		w.Cards["route"] = Presets()["route"]
		prev := w.Players["p2"].Token
		for _, f := range []string{"invalid", "denied", "deep", "timeout"} {
			c.Fault = f
			r := w.Generate("p2", c, "mock", Mock)
			p.require(!r.OK && w.Players["p2"].Token == prev, "%s · %s", f, r.Message)
		}
		p.require(!slices.Contains(w.Units["h2"].Cards, a.Card), "无越权卡绑定")
	}
}
