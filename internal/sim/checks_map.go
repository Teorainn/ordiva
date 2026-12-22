package sim

import (
	"reflect"
	"slices"
)

func variable(name, scope string, initial, cents int) Variable {
	return Variable{Name: name, Type: "int", Scope: scope, Default: initial, Min: 0, Max: 1000, IncludeMin: true, Cents: cents, Use: "图层试验"}
}
func (p *probe) register(d Variable) Result {
	return p.tick("p1", Command{Op: "register", Actor: "h1", Variable: &d})
}
func (p *probe) observe() View { return p.w.View(Viewer{Player: "p1"}) }
func init() {
	cases[26] = func(p *probe) {
		w := p.lab()
		p.require(w.Core(0).Owner == w.Core(2).Owner && w.Core(0).ID != w.Core(2).ID, "同一身份有两个独立房间本体")
		for _, r := range []int{0, 2} {
			bad := w.Clone()
			delete(bad.Units, bad.Core(r).ID)
			p.require(bad.Validate() != nil, "房间 %d 缺失 T3 被拒", r+1)
			bad = w.Clone()
			x := *bad.Core(r)
			x.ID = "duplicate"
			bad.Units[x.ID] = &x
			p.require(bad.Validate() != nil, "房间 %d 双 T3 被拒", r+1)
		}
		h := w.Core(0)
		attacker := w.addTarget(h.At, true)
		attacker.Owner = "p2"
		p.require(p.tick("p2", Command{Op: "invade", Actor: attacker.ID, Target: h.ID}).OK, "本体被攻入")
		resume := w.Clone()
		resume.Advance(100, true)
		p.require(resume.Validate() == nil && resume.Core(0).Disabled && resume.Core(0).ID == h.ID && resume.Core(2).ID == w.Core(2).ID, "唤醒后原本体仍独占，未影响第二间房")
	}
	cases[27] = func(p *probe) {
		w := p.lab()
		root := w.Units["world"]
		w.Advance(3, true)
		b, t, ok := w.TickRef(root.At)
		p.require(ok && t == 3 && b.At == root.At && w.Has(root, "genesis") && w.Block(trainingRock), "中枢可读坐标与底层时间，初始化产生真实障碍")
		for _, op := range []string{"freeze", "distance", "duplicate", "setVar"} {
			p.require(!w.Command("p1", Command{Op: op, Actor: "world", Name: "tick"}, true).OK, "%s 不属于世界动作", op)
		}
		w.Step()
		p.require(w.Tick == 4 && root.At == w.Center() && root.At.Dist(w.Center().Add(Pos{1, 0})) == 1, "时间与距离保持底层语义")
	}
	cases[28] = func(p *probe) {
		w := p.lab()
		copy := p.lab()
		for i := 0; i < w.Width*w.Height; i++ {
			w.cell(w.XY(i))
		}
		for i := w.Width*w.Height - 1; i >= 0; i-- {
			copy.cell(copy.XY(i))
		}
		resume := copy.Clone()
		p.require(reflect.DeepEqual(w.Cells, resume.Cells) && reflect.DeepEqual(w.Units, resume.Units), "正反探索及重载一致 · %d 格", len(w.Cells))
		d := w.Defs[Rock]
		p.require(d.Owner == "T4" && d.Protected && w.peek(trainingRock)[Rock] > 0 && w.Cards["genesis"].Version == 1, "障碍为 T4 初始变量，耐久受保护")
		for r := range w.Rooms {
			h := w.Core(r)
			p.require(!w.Block(h.At) && w.peek(h.Source)[Node] == 1, "房间 %d 本体与来源合法", r+1)
		}
	}
	cases[29] = func(p *probe) {
		w := p.start(Spec{Mode: "lab", Players: 1})
		x := trainingRock
		u := p.spawn(w.Core(0), "worker", Pos{-1, 0})
		p.require(p.tick("p1", Command{Op: "move", Actor: u.ID, At: x.Add(Pos{0, 1})}).OK, "工程机相邻")
		n := w.peek(x)[Rock]
		before := u.Bag[Money]
		action := Command{Op: "break", Actor: u.ID, At: x}
		u.Bag[Money] = 0
		p.require(!p.tick("p1", action).OK && w.peek(x)[Rock] == n && w.Block(x) && !w.Sight(u.At, x.Add(Pos{0, -1})), "缺费未破障，视线受挡")
		u.Bag[Money] = before
		for j := n; j > 0; j-- {
			p.require(p.tick("p1", action).OK && w.peek(x)[Rock] == j-1, "支付一次，耐久 %d → %d", j, j-1)
		}
		u.Hold = true
		copy := w.Clone()
		copy.Advance(120, true)
		p.require(!copy.Block(x) && copy.Sight(u.At, x.Add(Pos{0, -1})) && copy.Units[u.ID].Bag[Money] == before-n, "归零移除阻挡与遮挡，补算后不复原")
	}
	cases[30] = func(p *probe) {
		for j, x := range []int{-3, Radius} {
			w := p.start(Spec{Mode: "lab", Players: 2})
			a, b := Pos{x, -2}, Pos{x + 2, -2}
			middle := a.Add(Pos{1, 0})
			u, v := w.addTarget(a, true), w.addTarget(b, true)
			u.Owner = "p1"
			v.Owner = "p2"
			u.Cards = append(u.Cards, "break")
			w.awaken()
			if j == 1 {
				p.require(slices.Contains(w.Rooms[1].Sources, u.ID), "视野跨界激活相邻房间")
			}
			attack := Command{Op: "attack", Actor: u.ID, Target: v.ID}
			p.require(w.Sees(u, b) && len(w.Route(a, b, 1)) == 1 && p.tick("p1", attack).OK && v.HP == 6, "起点 %s · 距离 2，可见且命中", a)
			w.cell(middle).Values[Rock] = 1
			p.require(!w.Sees(u, b) && !p.tick("p1", attack).OK && v.HP == 6 && len(w.Route(a, b, 1)) != 1, "中点加入障碍，射击失败且路径变化")
			p.require(p.tick("p1", Command{Op: "break", Actor: u.ID, At: middle}).OK && w.Sees(u, b) && p.tick("p1", attack).OK && v.HP == 4, "破障后视野和射程恢复")
			p.require(p.tick("p1", Command{Op: "move", Actor: u.ID, At: middle}).OK && u.Bag[Money] == 46, "最后一步费率相同，总消耗 4")
		}
	}
	cases[31] = func(p *probe) {
		w := p.lab()
		h := w.Core(0)
		u := p.spawn(h, "courier", Pos{1, 0})
		u.Hold = true
		for _, d := range []Variable{variable("温度", "global", 4, 0), variable("湿度", "cell", 0, 0), variable("序号", "entity", 2, 0)} {
			p.require(p.register(d).OK && p.tick("p1", Command{Op: "setVar", Actor: u.ID, At: u.At, Name: d.Name, Value: 7}).OK, "%s · %s 写入 7", d.Name, d.Scope)
		}
		x, y := u.At, u.At.Add(Pos{1, 0})
		p.require(p.tick("p1", Command{Op: "move", Actor: u.ID, At: y}).OK, "带着序号前进")
		v := p.observe()
		p.require(v.Globals["温度"] == 7 && v.Cells[w.Index(x)]["湿度"] == 7 && v.Cells[w.Index(y)]["湿度"] == 0 && v.Units[u.ID].Bag["序号"] == 7, "全局、逐格、随身互相独立")
		_, leak := v.Cells[w.Index(x)]["温度"]
		_, unknown := v.Cells[w.Index(w.Core(1).At)]
		p.require(!leak && !unknown && v.Cells[w.Index(y)] != nil, "地面不含全局副本，已知零与未知有别")
	}
	cases[32] = func(p *probe) {
		for _, cap := range []int{1000, 257} {
			w := p.start(Spec{Mode: "practice", Cap: cap, Period: 2})
			d := w.Defs[Money]
			p.require(!d.Valid(-1) && d.Valid(0) && d.Valid(cap-1) && !d.Valid(cap), "区间 [0,%d) 端点正确", cap)
			h := w.Core(0)
			u := p.spawn(h, "courier", Pos{1, 0})
			u.Hold = true
			h.Bag[Money] = cap - 2
			pre := u.Bag.Clone()
			p.require(!p.tick("p1", Command{Op: "deposit", Actor: u.ID, Target: h.ID, Amount: 2}).OK && reflect.DeepEqual(pre, u.Bag), "达到不含端点时取消交付")
			p.require(p.tick("p1", Command{Op: "deposit", Actor: u.ID, Target: h.ID, Amount: 1}).OK && h.Bag[Money] == cap-1, "最大合法余额 %d", cap-1)
			h.Bag[Wood] = cap - 1
			p.require(!p.tick("p1", Command{Op: "craft", Actor: h.ID, Name: Wood}).OK && h.Bag[Money] == cap-1, "制造后越界，原料整笔回退")
			w.Advance(40, true)
			p.require(w.peek(h.Source)[Money] == cap-1, "发行也使用同一上界")
		}
	}
	cases[33] = func(p *probe) {
		w, h, u := p.breach("h1", "breach")
		p.require(p.tick("p2", Command{Op: "invade", Actor: u.ID, Target: h.ID}).OK, "同格保留三个层级")
		v := p.observe()
		for _, id := range []string{h.ID, u.ID, h.Invader} {
			p.require(v.Units[id].At == h.At, "%s 在同一格可逐个定位", v.Units[id].Level)
		}
		w = p.lab()
		v = p.observe()
		p.require(v.Rooms[0].Mine && v.Rooms[2].Mine && v.Units[v.Rooms[2].Core].At == w.Core(2).At, "房间索引可定位另一座本体")
		p.require(v.Cells[w.Index(w.Core(0).At.Add(Pos{1, 0}))] != nil && v.Cells[w.Index(w.Core(0).Source)][Node] == 1, "产点与空格的数据来自同一世界")
	}
	cases[34] = func(p *probe) {
		w := p.start(Spec{Mode: "lab", Blank: true, Players: 2})
		_, exists := p.observe().Defs[Wood]
		p.require(!exists, "初始木材定义不存在")
		for _, d := range []Variable{variable(Wood, "stock", 0, 1000), variable("潮高", "cell", 7, 0)} {
			p.require(p.register(d).OK && p.observe().Defs[d.Name].Scope == d.Scope, "运行中登记 %s，图层元数据已下发", d.Name)
		}
		pos := w.Core(0).At
		v := p.observe()
		p.require(v.Cells[w.Index(pos)]["潮高"] == 7 && w.Core(0).Bag[Wood] == 0 && v.Cells[w.Index(pos)][Wood] == 0, "默认潮高 7，木材无存量")
	}
	cases[35] = func(p *probe) {
		w := p.start(Spec{Mode: "lab", Players: 2, Scenario: "layers"})
		x := w.Core(0).At.Add(Pos{1, 0})
		e := w.Occupant(x)
		v := p.observe()
		p.require(v.Cells[w.Index(x)][Wood] == 12 && v.Units[e.ID].Bag[Wood] == 5, "地面 12，随身 5")
		for _, n := range []int{3, 3} {
			r := p.tick("p1", Command{Op: "deposit", Actor: e.ID, At: x, Amount: n, Item: Wood})
			v = p.observe()
			p.require(v.Cells[w.Index(x)][Wood] == 15 && v.Units[e.ID].Bag[Wood] == 2 && e.Bag[Money] == 49, "请求 %d 的结果 %t · 地面 15，随身 2，行动费累计 1", n, r.OK)
		}
		p.require(p.tick("p1", Command{Op: "move", Actor: e.ID, At: x.Add(Pos{1, 0})}).OK && w.peek(x)[Wood] == 15 && p.observe().Units[e.ID].Bag[Wood] == 2, "移动只有随身库存改变位置")
		before := w.Seq
		p.require(p.tick("p1", Command{Op: "revealVar", Name: Wood, Enable: false}).OK, "收回变量权限")
		v = p.observe()
		_, ok := v.Defs[Wood]
		_, cell := v.Cells[w.Index(x)][Wood]
		_, carried := v.Units[e.ID].Bag[Wood]
		_, recipe := v.Recipes[Wood]
		p.require(!ok && !cell && !carried && !recipe && w.Seq == before, "图层、配方、地面和随身值同步隐藏，无额外事件")
		p.require(p.tick("p1", Command{Op: "revealVar", Name: Wood, Enable: true}).OK && p.observe().Cells[w.Index(x)][Wood] == 15, "恢复后仍为 15")
	}
}
