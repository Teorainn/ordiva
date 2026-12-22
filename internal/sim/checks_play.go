package sim

import (
	"reflect"
	"slices"
	"strings"
)

func (p *probe) craft(h *Entity, names ...string) {
	for _, name := range names {
		x := p.tick(h.Owner, Command{Op: "craft", Actor: h.ID, Name: name})
		p.require(x.OK, "%s · %s", h.ID, x.Message)
	}
}
func init() {
	cases[37] = func(p *probe) {
		for _, mode := range []string{"tutorial", "practice"} {
			w := p.start(Spec{Mode: mode, Players: 5, Extra: true, Scenario: "race"})
			for j := 0; j < 3; j++ {
				if j == 1 {
					w = w.Clone()
				} else if j == 2 {
					w = p.start(w.Spec)
				}
				count := 0
				for _, e := range w.Units {
					if e.Core() {
						count++
					}
				}
				v := w.View(Viewer{Player: "p1", Debug: true, Vision: true, Intel: true})
				p.require(count == 1 && len(w.Rooms) == 1 && len(v.Seats) == 1 && len(v.Cells) == Side*Side && len(v.Rooms) == 1, "%s · %d 个生产点，%d 格", mode, count, len(v.Cells))
			}
		}
	}
	cases[38] = func(p *probe) {
		for _, mode := range []string{"tutorial", "practice"} {
			w := p.start(Spec{Mode: mode, Initial: 100})
			if mode == "practice" {
				p.spawn(w.Core(0), "courier", Pos{1, 0}, "gather", "return")
			}
			h, u := w.Core(0), w.Units["u1"]
			player := w.Players["p1"]
			p.require(h.Bag[Money] == 31 && u.Bag[Money] == 8 && u.Value == 50 && player.ChipSpent == 4, "起点 100 → 31，随身启动 8，内含价值 50，Chip 支出 4")
			w.Advance(w.Tick+6, true)
			p.require(h.Bag[Money] == 81 && u.Bag[Money] == 2 && u.Trips == 1 && w.peek(h.Source)[Money] == 50 && w.Stats["行动费"] == 7, "第一轮移动四次、采集和交付各一次，生产点 81，随身 2")
			w.Advance(w.Tick+7, true)
			p.require(h.Bag[Money] == 124 && u.Bag[Money] == 2 && u.Trips == 2 && w.Stats["取货"] == 1 && w.Stats["行动费"] == 15 && w.Stats["维护"] == 1 && player.ChipSpent == 4, "实际转账后交付 %d 次，生产点 %d，随身 %d，Chip 支出 %d，费用 %d，补给 %d", u.Trips, h.Bag[Money], u.Bag[Money], player.ChipSpent, w.Stats["行动费"], w.Stats["取货"])
			p.spawn(h, "courier", Pos{-1, 0})
			p.require(h.Bag[Money] == 48 && u.Bag[Money] == 8 && w.Stats["取货"] == 2 && player.ChipSpent == 8, "同一步再次生产扣 69，旧机另行取货 7 并付费，生产点余 48，Chip 累计 8")
		}
	}
	cases[39] = func(p *probe) {
		w := p.start(Spec{Mode: "practice"})
		h := w.Core(0)
		u := p.spawn(h, "scout", Pos{1, 0})
		u.Hold = true
		for _, op := range []string{"gather", "haul", "strike", "shield", "sight", "route", "scan"} {
			c := w.Equipped(u, op)
			p.require(c != nil && w.CheckCard(*c, true) == nil, "%s · %s v%d", op, c.Name, c.Version)
		}
		info := func(at Pos, k string) Result { return p.tick("p1", Command{Op: "scan", Actor: u.ID, At: at, Name: k}) }
		p.require(info(u.At, Money).Message == "credit = 0" && !info(u.At, "不存在").OK && !info(w.Min(), Money).OK, "能识别零、无值、不可见")
		x := u.At.Add(Pos{1, 0})
		p.require(w.Sees(u, h.Source) && len(w.Route(u.At, h.Source, 0)) == 2, "直线可见，路径两格")
		w.cell(x).Values[Rock] = 1
		p.require(!w.Sees(u, h.Source) && !info(h.Source, Money).OK && len(w.Route(u.At, h.Source, 0)) > 2, "遮挡后看不到来源，改走其他路线")
		p.require(!p.tick("p1", Command{Op: "move", Actor: u.ID, At: x}).OK && p.tick("p1", Command{Op: "break", Actor: u.ID, At: x}).OK, "不能穿越障碍，执行相邻破障")
		for _, at := range []Pos{x, h.Source} {
			if !p.tick("p1", Command{Op: "move", Actor: u.ID, At: at}).OK {
				panic("寻路移动失败")
			}
		}
		collect := Command{Op: "collect", Actor: u.ID, At: u.At, Amount: 101}
		p.require(!p.tick("p1", collect).OK, "来源不足时采集失败")
		collect.Amount = 50
		p.require(p.tick("p1", collect).OK && u.Cargo == 50 && w.Has(u, "haul"), "实采 50，触发运输")
		enemy := w.addTarget(h.Source.Add(Pos{1, 0}), false)
		p.require(!p.tick("p1", Command{Op: "attack", Actor: u.ID, Target: h.ID}).OK && p.tick("p1", Command{Op: "attack", Actor: u.ID, Target: enemy.ID}).OK && enemy.HP == 6, "不能攻击己方，敌方受伤 2")
		u.Hold = false
		w.Advance(w.Tick+2, false)
		u.Hold = true
		p.require(u.At == h.At.Add(Pos{1, 0}) && u.Returning, "已锁定回程，不因接敌折返")
		h.Bag[Money] = 999
		transfer := Command{Op: "deposit", Actor: u.ID, Target: h.ID, Amount: 50}
		p.require(!p.tick("p1", transfer).OK && u.Cargo == 50, "仓满，货留在机体")
		h.Bag[Money] = 100
		p.require(p.tick("p1", transfer).OK && u.Cargo == 0 && h.Bag[Money] == 150, "可容纳时交付全部 50")
		p.require(p.defend(u, "intercept", "").OK && w.Protects(h), "相邻护卫拦截生效")
		u.Bag[Money] = 0
		w.Advance(nextDue(w.Tick, w.Config.MaintainEvery), true)
		p.require(!w.Protects(h) && !p.defend(u, "intercept", "").OK, "护卫断供后失效，无法免费重设")
	}
	cases[40] = func(p *probe) {
		w := p.start(Spec{Mode: "practice"})
		h := w.Core(0)
		u := p.spawn(h, "worker", Pos{-1, 0}, "route", "gather", "return")
		p.require(p.recharge(h, "factory").OK && p.tick("p1", Command{Op: "setAuto", Actor: h.ID, Enable: true}).OK, "三个预设组合，生产点装载保留再生产")
		w.Advance(9, true)
		player := w.Players["p1"]
		p.require(u.Trips > 0 && w.Units["u2"] != nil && player.Generated == 0 && player.ChipSpent == 12, "自选组合完成回运，自动生产下一台，装载费 12")
		// Isolate the failed birth from independent supply orders in the same tick.
		w.Units["u1"].Hold = true
		w.Units["u2"].Hold = true
		before := h.Bag.Clone()
		player.Chip = 0
		x := p.tick("p1", Command{Op: "produce", Actor: h.ID, Kind: "worker", At: h.At.Add(Pos{0, -1})})
		p.require(!x.OK && w.Counter == 2 && reflect.DeepEqual(before, h.Bag), "Chip 不足时没有部分生产 · 余额 %d → %d，单位 %d · %s", before[Money], h.Bag[Money], w.Counter, x.Message)
	}
	cases[41] = func(p *probe) {
		w := p.tutorial()
		u, player := w.Units["u1"], w.Players["p1"]
		cmd := Command{Op: "generate", Mode: "mock", Actor: u.ID, Goal: "有 30 就交回生产点，来源空了时有货也先回来"}
		for _, fault := range []string{"invalid", "denied", "deep", "timeout"} {
			cmd.Fault = fault
			p.require(!p.tick("p1", cmd).OK && player.Token == 10 && player.Chip == 6 && len(w.Cache) == 0, "异常 %s · 原卡和资源不变", fault)
		}
		cmd.Fault = ""
		r := p.tick("p1", cmd)
		p.require(r.OK && !r.Cached && w.Cards[r.Card].Source == "模拟" && p.tick("p1", cmd).Cached && player.Token == 7 && player.Chip == 6, "模拟新生成 3，第二次复用 0，已标来源")
		p.require(p.recharge(u, r.Card).OK && player.Token == 7 && player.Chip == 4, "实际装载 2，替换同类运输卡")
		base := w.Clone()
		w.Advance(7, true)
		p.require(u.Trips == 1 && w.Stats["已交付"] == 30 && u.Bag[Money] == 2 && player.Generated == 1 && player.Token == 7 && player.Chip == 4, "阈值 30 交回，余 2，未再次调用")
		for _, amount := range []int{0, 20} {
			copy := base.Clone()
			p.w = copy
			a := copy.Units[u.ID]
			a.At = a.Source
			a.Bag[Money] = 18
			a.Cargo = 12
			copy.cell(a.Source).Values[Money] = amount
			copy.Step()
			if amount == 0 {
				p.require(a.Returning && a.At == a.Source.Add(Pos{-1, 0}), "来源暂空，货物 12 时提前返程")
				copy.Advance(copy.Tick+2, false)
				p.require(copy.Stats["已交付"] == 12 && a.Bag[Money] == 3, "12 全部交付，另付回运与交货费用")
			} else {
				p.require(!a.Returning && a.At == a.Source && a.Cargo == 30 && copy.peek(a.Source)[Money] == 2, "来源有余，12 继续采至 30")
			}
		}
		p.require(strings.Contains(w.Cards[r.Card].Desc, "提前"), "卡面可解释提前返程分支")
	}
	cases[43] = func(p *probe) {
		w := p.start(Spec{Mode: "practice", Initial: 460})
		h := w.Core(0)
		u := p.spawn(h, "worker", Pos{-1, 0})
		p.require(p.tick("p1", Command{Op: "assign", Mode: "break", Actor: u.ID, At: trainingRock}).OK, "下达破障")
		w.Advance(8, true)
		p.require(w.peek(trainingRock)[Rock] == 0, "真实破障完成")
		p.craft(h, Wood, Wood, Wood, Stone, Board)
		wall := p.spawn(h, "wall", Pos{0, 1})
		tower := p.spawn(h, "tower", Pos{2, 0})
		bank := p.spawn(h, "bank", Pos{1, -1})
		p.require(w.Block(wall.At) && w.peek(wall.At)[Rock] == 0, "建筑墙遮挡来自 T2 而非自然耐久")
		for _, e := range []*Entity{wall, tower, bank} {
			at := e.At
			p.require(e.Fixed && !p.tick("p1", Command{Op: "move", Actor: e.ID, At: at.Add(Pos{0, 1})}).OK && !p.recharge(e, "route").OK && e.At == at, "%s 固定，移动与换寻路卡均拒绝", e.Name)
			again := w.Clone()
			p.require(again.Occupant(at).ID == e.ID && again.Occupant(at).Fixed, "重载保留原占位")
		}
	}
	cases[44] = func(p *probe) {
		w := p.start(Spec{Mode: "practice", Initial: 460})
		h := w.Core(0)
		p.craft(h, Wood, Wood, Stone, Board)
		bank := p.spawn(h, "bank", Pos{1, -1})
		m := p.spawn(h, "worker", Pos{1, 0})
		m.Hold = true
		tower := p.spawn(h, "tower", Pos{2, 0})
		tower.Hold = true
		tower.Bag[Money] = 0
		victim := w.addTarget(h.Source.Add(Pos{1, 0}), false)
		hit := Command{Op: "attack", Actor: tower.ID, Target: victim.ID}
		p.require(!p.tick("p1", hit).OK && victim.HP == 8, "缺费时不发射")
		tx := func(action string, e *Entity, n int) Result {
			return p.tick("p1", Command{Op: action, Actor: m.ID, Target: e.ID, Amount: n})
		}
		p.require(tx("deposit", bank, 8).OK && bank.Bag[Money] == 8 && m.Bag[Money] == 9, "相邻存入 8")
		p.require(!p.tick("p1", Command{Op: "move", Actor: m.ID, At: bank.At}).OK, "不能与库房叠放")
		p.require(tx("withdraw", bank, 4).OK && tx("deposit", tower, 4).OK && tower.Bag[Money] == 4 && m.Bag[Money] == 7, "取 4 再付费运给塔")
		p.require(p.tick("p1", hit).OK && victim.HP == 6 && tower.Bag[Money] == 3, "塔付 1 后目标受伤 2")
		bank.Bag[Money] = 999
		p.require(!tx("deposit", bank, 1).OK && m.Bag[Money] == 7 && bank.Bag[Money] == 999, "库房已满，物资和费用保留")
		p.require(p.tick("p1", Command{Op: "move", Actor: m.ID, At: h.At}).OK && !tx("withdraw", bank, 1).OK && bank.Bag[Money] == 999, "越距取款无效")
	}
	cases[45] = func(p *probe) {
		w := p.start(Spec{Mode: "practice"})
		h := w.Core(0)
		p.craft(h, Wood, Wood, Stone, Board)
		p.require(h.Bag[Money] == 205 && h.Bag[Wood] == 0 && h.Bag[Stone] == 1 && h.Bag[Board] == 1 && w.Stats["行动费"] == 4, "两份木材 + 一份石材 + 再加工，240 → 205，行动费 4")
		for _, k := range []string{Wood, Stone, Board} {
			r := w.Recipes[k]
			in, out, err := w.Quote(r)
			p.require(err == nil && r.Use != "" && w.Defs[k].Use != "" && in-out == r.Loss, "%s · %s · 登记价 %d 分，损耗 %d 分，位置 %s", k, r.Use, w.Defs[k].Cents, r.Loss, h.At)
		}
	}
	cases[46] = func(p *probe) {
		tut := p.tutorial()
		w := p.start(Spec{Mode: "bots", Players: 3})
		for j := range w.Rooms {
			h := w.Core(j)
			u := w.Occupant(h.At.Add(Pos{1, 0}))
			a := w.Players[h.Owner]
			p.require(a.Bot && a.Loaded == 3 && a.ChipSpent == 6 && a.Chip == 34 && h.Bag[Money] == 391 && u.Source == h.Source && u.Home == h.ID && slices.Equal(u.Cards, tut.Units["u1"].Cards) && reflect.DeepEqual(w.Cards["return"], tut.Cards["return"]), "%s 绑定本地来源 %s，独立装载相同版本并付费", a.ID, u.Source)
		}
		w.Advance(8, true)
		for j := range w.Rooms {
			h := w.Core(j)
			v := w.View(Viewer{Player: h.Owner})
			p.require(w.Players[h.Owner].Loaded >= 8 && w.Players[h.Owner].Generated == 0 && v.Units[w.Core((j+1)%3).ID].ID == "", "%s 已在本地生产战斗单位，异房核心资料受限", h.Owner)
		}
		p.require(tut.Tick == 0 && tut.Core(0).Bag[Money] == 31, "教程未受影响")
	}
	cases[47] = func(p *probe) {
		w := p.start(Spec{Mode: "bots", Players: 3})
		replay := w.Clone()
		w.Advance(84, false)
		replay.Advance(84, true)
		cross, local := 0, 0
		positions := map[string]Pos{}
		for _, e := range w.Events {
			if e.Action == "生产" && e.OK {
				positions[e.Target] = e.At
			}
			if e.Action == "移动" && e.OK {
				positions[e.Actor] = e.At
			}
			if e.Action == "攻击" && e.OK && e.Fee > 0 {
				if at, ok := positions[e.Target]; ok {
					if w.RoomID(at) == w.RoomID(e.At) {
						local++
					} else {
						cross++
					}
				}
			}
		}
		p.require(w.Stats["攻击"] > 0 && w.Stats["损毁"] > 0 && reflect.DeepEqual(w.Events, replay.Events), "模拟实战攻击 %d，摧毁 %d，重放相同", w.Stats["攻击"], w.Stats["损毁"])
		p.note("此局可定位的房内命中 %d，跨界命中 %d", local, cross)
		for _, x := range []int{-3, Radius} {
			w = p.start(Spec{Mode: "bots", Players: 2})
			for _, e := range w.Units {
				if e.T2() {
					e.Hold = true
				}
				e.Auto = false
			}
			h, h2 := w.Core(0), w.Core(1)
			a := p.spawn(h, "raider", Pos{0, 1})
			a.Hold = true
			b := p.spawn(h2, "raider", Pos{0, 1})
			b.Hold = true
			a.At, b.At = Pos{x, -2}, Pos{x + 2, -2}
			// Avoid trapping one of the opening couriers inside the fixture.
			w.Units["u1"].At = Pos{-2, 0}
			attack := Command{Op: "attack", Actor: a.ID, Target: b.ID}
			fuel := a.Bag[Money]
			wall := Pos{x + 1, -2}
			w.cell(wall).Values[Rock] = 1
			p.require(!p.tick("p1", attack).OK && b.HP == 9 && a.Bag[Money] == fuel, "起点 %s 遮挡阻止命中", a.At)
			p.require(p.tick("p1", Command{Op: "break", Actor: a.ID, At: wall}).OK, "支付破障费")
			a.Bag[Money] = 0
			p.require(!p.tick("p1", attack).OK && b.HP == 9, "无费不造成伤害")
			a.Bag[Money] = fuel - 1
			p.require(p.tick("p1", attack).OK && b.HP == 7 && a.Bag[Money] == fuel-2, "房间 %d → %d，实际命中并收费", w.RoomID(a.At)+1, w.RoomID(b.At)+1)
		}
	}
}
