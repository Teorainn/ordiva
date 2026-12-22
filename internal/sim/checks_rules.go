package sim

import (
	"encoding/json"
	"reflect"
	"slices"
	"strings"
)

func init() {
	cases[52] = func(p *probe) {
		w := p.tutorial()
		u := w.Units["u1"]
		card := w.Cards["return"]
		card.Name = "短程运输"
		card.When = Threshold(30, true)
		card.Amount = 30
		c := Command{Op: "trial", Actor: u.ID, Draft: &card}
		before := w.Clone()
		r := p.tick("p1", c)
		p.require(r.OK && reflect.DeepEqual(before, w), "试跑未改变原世界 · %s", r.Message)
		c.Op = "publish"
		p.require(!w.Command("p1", c, false).OK, "普通玩家不能直接发布试验规则")
		r = p.tick("p1", c)
		p.require(r.OK && w.Cards[r.Card].Version == 2 && w.Equipped(u, "haul").ID == "return", "发布 v2 不自动迁移现有单位")
		p.require(p.recharge(u, r.Card).OK && w.Players["p1"].Chip == 4, "用 2 Chip 装载 v2")
		w.Advance(7, true)
		p.require(w.Stats["已交付"] == 30, "新版本发起实际运输")
		card.When = Expr{Op: "eval"}
		p.require(!p.tick("p1", c).OK && w.Equipped(u, "haul").ID == r.Card, "非法新版本被拒，旧绑定保留")
		p.require(p.recharge(u, "return").OK && w.Players["p1"].Chip == 2, "付 2 重新装载旧版")
		copy := w.Clone()
		p.require(copy.Validate() == nil && copy.Equipped(copy.Units[u.ID], "haul").Version == 1 && copy.Cards[r.Card].Version == 2, "重载保留两个版本和当前绑定")
	}
	cases[53] = func(p *probe) {
		w := p.start(Spec{Mode: "lab", Players: 1, Blank: true})
		d := variable("铜片", "stock", 0, 150)
		d.Use = "线圈"
		d.Max = 257
		h := w.Core(0)
		p.require(p.register(d).OK && !p.register(d).OK && h.Bag[d.Name] == 0 && p.observe().Defs[d.Name].High() == 256, "单价 1.50、用途线圈、最大值 256，不能重名或空发实物")
		r := Recipe{Name: "轧制", In: Stock{Money: 1}, Out: Stock{d.Name: 1}, Loss: 50, Use: d.Use}
		before := h.Bag.Clone()
		send := Command{Op: "registerRecipe", Actor: h.ID, Recipe: &r}
		p.require(!p.tick("p1", send).OK && !p.tick("p1", Command{Op: "craft", Actor: h.ID, Name: r.Name}).OK && reflect.DeepEqual(h.Bag, before), "价值 1 不能制造 1.5，没有扣款")
		r.In[Money] = 2
		p.require(p.tick("p1", send).OK && h.Bag[d.Name] == 0, "合法登记仍无实物")
		p.craft(h, r.Name)
		p.require(h.Bag[d.Name] == 1 && before[Money]-h.Bag[Money] == 3 && p.observe().Units[h.ID].Bag[d.Name] == 1, "实际扣 2 + 1，实体库存和图层一致")
	}
	cases[54] = func(p *probe) {
		w := p.lab()
		near := w.addTarget(w.Core(0).At.Add(Pos{1, 0}), true)
		near.Owner = "p2"
		near.Home = "h2"
		far := w.Core(1)
		before := w.Clone()
		ordinary := w.View(Viewer{Player: "p2"})
		for _, vis := range []bool{false, true} {
			for _, intel := range []bool{false, true} {
				v := w.View(Viewer{Player: "p1", Debug: true, Vision: vis, Intel: intel})
				_, present := v.Units[far.ID]
				p.require(present == vis && (v.Units[near.ID].Bag != nil) == intel && (v.Units[far.ID].Bag != nil) == (vis && intel), "全视觉 %t / 全情报 %t · 远方在场 %t，近处详情 %t", vis, intel, present, v.Units[near.ID].VisibleInfo)
				p.require(!w.Command("p1", Command{Op: "assign", Actor: near.ID, Mode: "auto"}, true).OK, "DEBUG 不能借用另一方行动权")
			}
		}
		closed := w.View(Viewer{Player: "p1", Intel: true, Vision: true})
		p.require(closed.Units[near.ID].Bag == nil && closed.Units[far.ID].ID == "" && reflect.DeepEqual(ordinary, w.View(Viewer{Player: "p2"})), "关闭后清除额外资料，其他身份未受污染")
		w.Advance(13, true)
		before.Advance(13, false)
		p.require(reflect.DeepEqual(w, before), "观察没有改变未来行动或实际存档")
	}
	cases[55] = func(p *probe) {
		w := p.lab()
		w.Advance(47, true)
		n := len(w.Cells)
		for _, x := range []Pos{w.Center(), w.Min(), w.Max(), w.Core(2).At} {
			b, t, ok := w.TickRef(x)
			p.require(ok && t == 47 && b == w.Binds[ClockAddress] && b.Rule == TickCard, "%s 引用同一 %s · t%d", x, b.ID, t)
		}
		for _, actor := range []string{"h1", "world", ClockAddress} {
			p.require(!p.tick("p1", Command{Op: "setVar", Actor: actor, Name: "tick", Value: 999}).OK, "拒绝时钟写入 · %s", actor)
		}
		p.require(w.Tick == 47 && n == len(w.Cells) && len(w.Binds) == 1, "只读查询不另建实例或重复推进")
	}
	cases[56] = func(p *probe) {
		w := p.tutorial()
		u := w.Units["u1"]
		w.Advance(4, true)
		c := w.Cards["scan"]
		c.When = Expr{Op: "ge", Field: "tick", N: 3}
		add := Command{Op: "publish", Actor: u.ID, Draft: &c}
		r := p.tick("p1", add)
		p.require(r.OK && p.recharge(u, r.Card).OK && w.Has(u, "scan"), "时间可读时，条件能读取唯一引用")
		at := u.At
		scan := Command{Op: "scan", Actor: u.ID, At: at, Name: "tick"}
		for _, hidden := range []bool{false, true} {
			p.tick("p1", Command{Op: "hideTick", Enable: hidden})
			for _, scope := range []string{"global", "cell", "entity", "stock"} {
				if p.register(variable("tick", scope, 0, 100)).OK {
					panic("允许同名遮蔽")
				}
			}
			p.require(p.tick("p1", scan).OK != hidden, "隐藏 %t 时按查看权限读取，四种作用域均禁止遮蔽", hidden)
		}
		_, _, ok := w.TickRef(Pos{0, 0})
		p.require(!ok && !w.Has(u, "scan") && !p.tick("p1", add).OK, "远处引用、新 DSL、已绑定条件均不能读取")
		v := w.View(Viewer{Player: "p1", Debug: true, Vision: true, Intel: true})
		b, _ := json.Marshal(v)
		for _, needle := range []string{`"Tick":`, `"Clock":`, `"SpawnTick":`, `"LastTick":`, ClockAddress, TickCard} {
			if strings.Contains(string(b), needle) {
				panic("观察快照包含受限时钟数据")
			}
		}
		p.require(w.Clone().Validate() == nil, "受限状态可重新加载，已发布版本不会使存档失效")
		p.tick("p1", Command{Op: "hideTick", Enable: false})
		p.require(p.tick("p1", scan).OK && w.Tick == 5, "恢复权限后仍是原时钟")
	}
	cases[57] = func(p *probe) {
		w := p.start(Spec{Mode: "practice"})
		d := variable("积温", "cell", 7, 0)
		d.Evolution = &Evolution{Mode: "linear", Delta: 3, Period: 5, Limit: 100}
		p.require(p.register(d).OK, "接受有周期、增量和上限的 T1")
		d.Name = "未知增长"
		d.Evolution = &Evolution{Mode: "random", Delta: 1, Period: 2, Limit: 10}
		p.require(!p.register(d).OK, "无法验证推演方式的自增规则被拒")
		steps := w.Advance(58, true)
		v := p.observe()
		p.require(steps < 58 && v.Cells[w.Index(w.Core(0).At)]["积温"] == 40, "58 步折算为 %d 次处理，积温 40", steps)
		w.Advance(300, true)
		p.require(p.observe().Cells[w.Index(w.Core(0).At)]["积温"] == 100, "达到上限后不累积")
		u := p.spawn(w.Core(0), "scout", Pos{1, 0})
		p.require(len(u.Cards) >= 7 && w.Has(u, "scan") && w.Equipped(u, "haul").When.Op == "or" && w.Has(w.Units["world"], "issue") && w.Has(w.Core(0), "base") && w.Cards[TickCard].Scope == "T1", "四层共用可检查的卡结构，T2 组合条件由相同解释器执行")
	}
	cases[58] = func(p *probe) {
		for _, stops := range [][]int64{{25800, 26000}, {21000, 22000, 23000, 24000, 25000, 25800, 26000}, {20121, 23800, 25800, 25800, 26000}} {
			c := Clock{Running: true, Speed: 1, AnchorMS: 20000}
			t := 37
			for _, ms := range stops {
				t += c.Due(ms, 1000)
				if ms == 25800 {
					p.require(t == 42 && c.CarryMS == 800, "25.8 秒为 42，剩余 800 毫秒")
					b, _ := json.Marshal(c)
					c = Clock{}
					if err := json.Unmarshal(b, &c); err != nil {
						panic(err)
					}
				}
			}
			p.require(t == 43 && c.CarryMS == 0, "26 秒为 43，期间重复读取与恢复不丢余量")
		}
		w := p.start(Spec{Mode: "practice"})
		h := w.Core(0)
		p.recharge(h, "lock")
		p.defend(h, "lock", "")
		a := w.Clone()
		w.Advance(125, false)
		a.Advance(59, true)
		a.Advance(59, true)
		a = a.Clone()
		a.Advance(125, true)
		p.require(reflect.DeepEqual(w, a) && h.Bag[Money] == 228 && w.Stats["维护"] == 20, "逐步、分段与快进经过十个维护周期，双方各被扣 10，事件一致")
	}
	cases[59] = func(p *probe) {
		base := p.start(Spec{Mode: "practice"})
		u := p.spawn(base.Core(0), "scout", Pos{1, 0})
		u.Hold = true
		u.Bag[Wood] = 1
		victim := base.addTarget(u.Source, false)
		at := u.At.Add(Pos{1, 0})
		for _, cmd := range []Command{{Op: "move", At: at}, {Op: "break", At: at}, {Op: "attack", Target: victim.ID}, {Op: "deposit", Item: Wood, Amount: 1, Target: "h1"}} {
			for _, n := range []int{2, 1, 0} {
				w := base.Clone()
				p.w = w
				cmd.Actor = u.ID
				e := w.Units[u.ID]
				e.Bag[Money] = n
				if cmd.Op == "break" {
					w.cell(at).Values[Rock] = 1
				}
				old := w.Clone()
				r := p.tick("p1", cmd)
				p.require(r.OK == (n >= 1) && e.Bag[Money] == max(0, n-1) && r.Cost == min(n, 1) && w.Players["p1"].Chip == base.Players["p1"].Chip, "%s · 余额 %d · 成功 %t，行动费 %d", Verb(cmd.Op), n, r.OK, r.Cost)
				if !r.OK {
					if !reflect.DeepEqual(e.Bag, old.Units[e.ID].Bag) || e.At != u.At || w.Units[victim.ID].HP != victim.HP || !reflect.DeepEqual(w.Cells, old.Cells) || w.Core(0).Bag[Wood] != 0 {
						panic("缺费后有残留变动")
					}
				}
				p.w = old
				p.tick("p1", cmd)
				if !reflect.DeepEqual(old, w) {
					panic("相同输入重放偏离")
				}
			}
		}
	}
	cases[60] = func(p *probe) {
		w := p.start(Spec{Mode: "practice"})
		h := w.Core(0)
		for _, test := range [][6]int{{150, 1, 2, 2, 1, 1}, {150, 60, 2, 3, 1, 0}, {150, 100, 2, 3, 1, 0}, {1000, 1, 10, 11, 10, 9}, {300, 1, 3, 4, 3, 2}} {
			a, b, c, d := Price(test[0], test[1])
			p.require(slices.Equal([]int{a, b, c, d}, test[2:]), "价格 %d 分，损耗 %d 分 · 理论进出 %d / %d，严格进出 %d / %d", test[0], test[1], a, c, b, d)
		}
		p.require(p.register(variable("合金", "stock", 0, 150)).OK, "登记单价 1.5")
		for _, r := range []Recipe{
			{Name: "单次", In: Stock{Money: 2}, Out: Stock{"合金": 1}, Use: "逐件", Loss: 1},
			{Name: "批量", In: Stock{Money: 4}, Out: Stock{"合金": 2}, Use: "批量", Loss: 1},
			{Name: "拆解", In: Stock{"合金": 1}, Out: Stock{Money: 1}, Use: "回收", Loss: 1},
		} {
			if !p.tick("p1", Command{Op: "registerRecipe", Actor: h.ID, Recipe: &r}).OK {
				panic("合法折损配方未通过")
			}
		}
		bad := Recipe{Name: "虚增", Use: "副产物", In: Stock{Money: 4}, Out: Stock{"合金": 2, Money: 1}, Loss: 1}
		p.require(!p.tick("p1", Command{Op: "registerRecipe", Actor: h.ID, Recipe: &bad}).OK, "合计恰好等价的副产物被拒")
		p.craft(h, "单次", "单次", "批量", "拆解", "拆解", "拆解", "拆解")
		p.require(h.Bag["合金"] == 0 && h.Bag[Money] == 229 && w.Stats["行动费"] == 7, "投入 8，回收 4，另付行动费 7，净减 11")
		p.require(!p.tick("p1", Command{Op: "craft", Actor: h.ID, Name: "拆解"}).OK && h.Bag[Money] == 229, "重复拆解失败，库存与余额保持")
	}
}
