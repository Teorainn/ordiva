package sim

import (
	"reflect"
	"slices"
	"strings"
)

func (p *probe) spawn(home *Entity, kind string, d Pos, ids ...string) *Entity {
	r := p.tick(home.Owner, Command{Op: "produce", Actor: home.ID, Kind: kind, At: home.At.Add(d), Cards: ids})
	p.require(r.OK, "%s · %s", home.Owner, r.Message)
	return p.w.Units[r.ID]
}
func (p *probe) recharge(actor *Entity, ids ...string) Result {
	return p.tick(actor.Owner, Command{Op: "load", Actor: actor.ID, Cards: ids})
}
func (p *probe) defend(e *Entity, mode, target string) Result {
	return p.tick(e.Owner, Command{Op: "defense", Actor: e.ID, Mode: mode, Target: target})
}
func (p *probe) breach(target, scenario string) (*World, *Entity, *Entity) {
	w := p.start(Spec{Mode: "lab", Players: 2, Scenario: scenario})
	h := w.Units[target]
	u := w.Occupant(h.At)
	u.Owner = "p2"
	u.Home = "h2"
	return w, h, u
}
func init() {
	cases[13] = func(p *probe) {
		base := p.lab()
		h := base.Core(0)
		a := p.spawn(h, "courier", Pos{1, 0})
		a.Hold = true
		a.Bag[Money] = 22
		b := base.addTarget(h.At.Add(Pos{-1, 0}), true)
		b.Owner = "p2"
		b.Home = "h2"
		p.require(p.recharge(h, "lock", "allow").OK, "封锁与白名单已各计一次装载费")
		for j, mode := range []string{"open", "lock", "allow"} {
			w := base.Clone()
			p.w = w
			home := w.Core(0)
			me, other := w.Units[a.ID], w.Units[b.ID]
			target := ""
			if j == 2 {
				target = me.ID
			}
			r := p.defend(home, mode, target)
			p.require(r.OK && r.Cost == []int{1, 2, 2}[j], "策略 %s，启用与首期费用 %d", mode, r.Cost)
			before := home.Bag[Money]
			mine := p.tick("p1", Command{Op: "deposit", Actor: me.ID, Target: h.ID, Amount: 20})
			foreign := p.tick("p2", Command{Op: "deposit", Actor: other.ID, Target: h.ID, Amount: 5})
			p.require(mine.OK == (j != 1) && foreign.OK == (j == 0) && home.Bag[Money] == before+[]int{25, 0, 20}[j] && me.Bag[Money] == []int{1, 22, 1}[j] && other.Bag[Money] == []int{44, 50, 50}[j], "己方 %t / 外部 %t，净收 %d，本地余额 %d", mine.OK, foreign.OK, home.Bag[Money]-before, home.Bag[Money])
			if j == 2 {
				p.require(!p.tick("p1", Command{Op: "withdraw", Actor: me.ID, Target: h.ID, Amount: 1}).OK, "白名单不允许反向取货")
			}
		}
	}
	cases[14] = func(p *probe) {
		w := p.lab()
		h := w.Core(0)
		p.require(p.recharge(h, "lock", "intercept").OK, "预装防御")
		h.Bag[Money] = 2
		p.require(p.defend(h, "both", "").OK && w.Protects(h) && h.Bag[Money] == 0, "仅够设置费与一期维护")
		p.require(!p.tick("p1", Command{Op: "freeze", Actor: h.ID, Name: "维护"}).OK, "无法冻结必要的维护费")
		w.Advance(w.Config.MaintainEvery, true)
		p.require(!w.Protects(h) && !h.Maintained && h.Bag[Money] == 0, "下期断供，封锁与投放防御均失效")
		w.Advance(w.Tick+1, true)
		p.require(!w.Protects(h), "失效不会自行回退为免费布防")
	}
	cases[15] = func(p *probe) {
		w, h, u := p.breach("h1", "breach")
		cmd := Command{Op: "invade", Actor: u.ID, Target: h.ID}
		u.At.X++
		p.require(!p.tick("p2", cmd).OK && h.Active(), "远程投放失败")
		p.require(p.tick("p2", Command{Op: "move", Actor: u.ID, At: h.At}).OK && h.Active() && w.Occupant(h.At) == u, "抵达本体只是路过")
		old := w.Clone()
		p.require(p.recharge(h, "intercept").OK && p.defend(h, "intercept", "").OK, "提前布防生效")
		fuel := u.Bag[Money]
		p.require(!p.tick("p2", cmd).OK && h.Active() && u.Bag[Money] == fuel && len(w.Binds) == 1, "投放已拦截，没有半个绑定或费用")
		defended := w.View(Viewer{Player: h.Owner}).Events
		last := defended[len(defended)-1]
		p.require(last.Actor == h.ID && last.Action == "拦截" && last.OK && last.Rule == "intercept", "守方账本记录拦截，未下发对手私有命令")
		w = old
		p.w = w
		h = w.Core(0)
		h.Auto = true
		h.Cards = append(h.Cards, "factory")
		p.require(p.tick("p2", cmd).OK && h.Disabled && w.Binds["control/h1"].At == h.At && w.Units[h.Invader] != nil, "无防御时 T1 绑定同格，目标失能")
		for _, op := range []string{"produce", "defense", "regulate", "remove", "generate", "load"} {
			p.require(!p.tick("p1", Command{Op: op, Actor: h.ID}).OK, "失能后拒绝 %s", op)
		}
		w.Advance(48, true)
		p.require(w.Stats["生产"] == 0 && h.Owner == "p1" && h == w.Core(0), "重放后没有自动生产，房间身份未转移")
	}
	cases[16] = func(p *probe) {
		// A 3×3 layout puts the world centre inside a T3 core.
		w := p.start(Spec{Mode: "lab", Players: 6, Extra: true})
		root := w.Units["world"]
		h := w.Core(w.RoomID(root.At))
		h.Owner, h.At = "p1", root.At
		u := w.addTarget(h.At, true)
		u.Owner, u.Home = "p2", "h2"
		before, q := h.Bag.Clone(), w.Players["p1"].Chip
		cmds := []Intent{
			one("p1", Command{Op: "produce", Actor: h.ID, Kind: "courier", At: h.At.Add(Pos{1, 0}), Request: "birth"}),
			one("p2", Command{Op: "invade", Actor: u.ID, Target: h.ID, Request: "drop"}),
		}
		w.Pending = cmds
		w.Step()
		p.require(h.Disabled && w.Results["drop"].OK && !w.Results["birth"].OK && reflect.DeepEqual(h.Bag, before) && q == w.Players["p1"].Chip && w.Occupant(h.At.Add(Pos{1, 0})) == nil, "先投放，未提交的生产没有扣费、装卡或占位")
		for _, id := range []string{h.ID, h.Invader, u.ID} {
			p.require(!p.tick(w.Units[id].Owner, Command{Op: "write", Actor: id, Target: h.ID, At: h.At, Name: Money, Value: 999}).OK && reflect.DeepEqual(before, h.Bag), "%s 不能改信用余额", id)
		}
		p.require(!p.tick("p2", Command{Op: "invade", Actor: u.ID, Target: "world"}).OK && w.Protects(root) && root.Bag["核心稳定度"] == 100, "同格 T4 拦截仍有效")
	}
	cases[17] = func(p *probe) {
		w := p.start(Spec{Mode: "live", Players: 2})
		h := w.Units["world"]
		u := w.addTarget(h.At, true)
		u.Owner = "p2"
		cmd := Command{Op: "invade", Actor: u.ID, Target: "world"}
		p.require(!p.tick("p2", cmd).OK && w.Events[len(w.Events)-1].Rule == "aegis" && h.Active(), "正式世界的预设拦截可追溯")
		bad := w.Clone()
		bad.Units["world"].Cards = []string{"genesis", "issue"}
		p.require(bad.Validate() != nil, "缺失正式防御时拒绝装入世界")
		w, h, u = p.breach("world", "root")
		cmd.Actor = u.ID
		p.require(!p.tick("p2", cmd).OK && h.Active(), "隔离对照组启用相同防守")
		p.require(w.Command("p1", Command{Op: "disarm", Enable: true}, true).OK, "仅隔离撤防")
		credit := h.Bag[Money]
		p.require(p.tick("p2", cmd).OK && h.Disabled && h.Bag["核心稳定度"] == 0 && h.Bag[Money] == credit, "同格 T1 使世界中枢稳定度 100 → 0，未借用 credit")
		p.require(!p.tick("p2", Command{Op: "write", Actor: h.Invader, Target: h.ID, At: Pos{1, 1}, Name: "核心稳定度", Value: 100}).OK, "无法把同格例外用于其他地点")
		bad = w.Clone()
		bad.addTarget(h.At, false)
		p.require(bad.Validate() != nil, "撤防不关闭同级独占")
		w.Advance(35, true)
		_, now, ok := w.TickRef(u.At)
		p.require(ok && now == 35 && w.predicted(w.Core(0).Source, now)[Money] == 100, "失活后时钟继续，停止发行")
	}
	cases[18] = func(p *probe) {
		w := p.start(Spec{Mode: "lab", Players: 5})
		// The unused room has its own neutral T3, but no controlling player.
		r := 5
		// Keep other observers outside sight of this room for the sleep control.
		for j := 0; j < r; j++ {
			w.Core(j).At = w.RoomCenter(j)
		}
		mid := w.Core(r).At
		a, b := w.addTarget(mid.Add(Pos{-1, 0}), true), w.addTarget(mid.Add(Pos{1, 0}), true)
		a.Owner = "p1"
		b.Owner = "p2"
		w.awaken()
		p.require(len(w.Rooms[r].Sources) == 2, "两名观察者同时激活远房")
		a.At = w.Core(0).At
		w.Step()
		p.require(!w.Vision("p1")[w.Index(mid)] && w.Vision("p2")[w.Index(mid)] && slices.Contains(w.Rooms[r].Sources, b.ID), "A 离开后 B 继续观察，不共享视野")
		b.At = w.Core(1).At
		w.awaken()
		p.require(len(w.Rooms[r].Sources) == 0, "观察者离开，房间可休眠")
		before := w.Rooms[r].Last
		steps := w.Advance(51, true)
		p.require(steps < 50 && w.Rooms[r].Last == before && w.peek(w.Core(r).Source)[Money] == 500, "休眠期间只结算必要事件，实际处理 %d 步", steps)
		a.At = mid
		w.Step()
		p.require(w.Rooms[r].Last == 52 && w.View(Viewer{Player: "p1"}).Cells[w.Index(w.Core(r).Source)][Money] == 500, "重访余额 500，没有重抽")
	}
	cases[19] = func(p *probe) {
		base := p.start(Spec{Mode: "practice", Period: 100})
		u := p.spawn(base.Core(0), "courier", Pos{1, 0})
		u.At = u.Source
		u.Hold = true
		base.Advance(90, false)
		c := base.cell(u.At)
		c.Values[Money] = 950
		c.Last = 90
		c.Issued = 0
		var end *World
		for j, mode := range []string{"逐步", "快进", "分段与恢复"} {
			w := base.Clone()
			p.w = w
			w.Advance(149, j > 0)
			x := w.Units[u.ID]
			if w.peek(x.At)[Money] != 999 {
				panic("首次容量封顶错误")
			}
			take := p.tick("p1", Command{Op: "collect", Actor: x.ID, At: x.At, Amount: 200})
			leave := p.tick("p1", Command{Op: "move", Actor: x.ID, At: x.Source.Add(Pos{-1, 0})})
			p.require(take.OK && leave.OK && w.Tick == 151 && x.Bag[Money] == 206 && w.peek(x.Source)[Money] == 799, "t150 取走 200，t151 离开，另付 2")
			if j == 2 {
				w.Advance(220, true)
				w = w.Clone()
				p.w = w
			}
			steps := w.Advance(310, j > 0)
			src := w.cell(x.Source)
			w.settleCell(x.Source, 310)
			w.settleCell(x.Source, 310)
			p.require(src.Issued == 249 && src.Values[Money] == 999 && w.Units[u.ID].At == x.At, "%s · 发行 %d，地面 %d，处理 %d 步", mode, src.Issued, src.Values[Money], steps)
			if end != nil && !reflect.DeepEqual(end, w) {
				panic("三条时间路径的账本或状态不相等")
			}
			end = w
		}
	}
	cases[20] = func(p *probe) {
		w := p.tutorial()
		w.Advance(4, false)
		u := w.Units["u1"]
		p.require(u.Cargo == 50 && u.At == u.Source.Add(Pos{-1, 0}), "回运中保存 · %s 携带 %d", u.At, u.Cargo)
		resume := w.Clone()
		w.Advance(36, false)
		resume.Advance(36, true)
		p.require(reflect.DeepEqual(resume, w), "引擎存档恢复与逐步结算一致。数据库幂等与进程重启另测")
	}
	cases[21] = func(p *probe) {
		w := p.tutorial()
		w.Advance(6, true)
		p.require(w.Units["u1"].Trips == 1, "教程一键交付")
		w = p.start(Spec{Mode: "live", Players: 2, Extra: true})
		p.require(w.Counter == 0 && w.Players["p1"].Generated == 0, "正式开局没有预赠装载或已生成卡")
		u := p.spawn(w.Core(0), "courier", Pos{1, 0}, "gather", "return")
		w.Advance(7, false)
		p.require(u.Trips == 1 && w.Core(0).Bag[Money] == 221, "独立组合并交回 50")
		p.spawn(w.Core(0), "worker", Pos{-1, 0}, "route", "break")
		p.require(w.Counter == 2 && w.Players["p1"].Generated == 0, "不调用模型即可再生产")
	}
	cases[22] = func(p *probe) {
		w := p.lab()
		a, b := w.Core(0), w.Core(1)
		snapshots := func(id string) View { return w.View(Viewer{Player: id, Vision: true, Intel: true}) }
		va, vb := snapshots("p1"), snapshots("p2")
		p.require(va.ID == vb.ID && va.Units[b.ID].ID == "" && vb.Units[a.ID].ID == "" && va.Cells[w.Index(b.At)] == nil, "未授权的全图和情报标志无效，对方私有资料未下发")
		u := p.spawn(a, "courier", Pos{1, 0})
		u.Hold = true
		p.require(!p.tick("p1", Command{Op: "move", Actor: u.ID, At: b.At}).OK && strings.Contains(u.Why, "受阻"), "移动失败有距离或堵路说明")
		p.require(!p.tick("p1", Command{Op: "craft", Actor: a.ID, Name: Board}).OK && strings.Contains(a.Why, "不足"), "缺料有解释")
		p.require(!w.Command("p2", Command{Op: "assign", Actor: u.ID, Mode: "hold"}, true).OK, "观察不授予操作权")
	}
	cases[23] = func(p *probe) {
		w := p.lab()
		h := w.Core(0)
		u := p.spawn(h, "courier", Pos{1, 0})
		u.Hold = true
		c := Command{Op: "generate", Mode: "mock", Actor: u.ID, Goal: "带回 30，来源空了先回来"}
		r := p.tick("p1", c)
		x := w.Min()
		if w.Cells[w.Index(x)] != nil {
			panic("试验点提前生成")
		}
		p.require(p.tick("p1", Command{Op: "regulate", Actor: h.ID, Mode: "hold"}).OK && w.Cells[w.Index(x)] == nil, "全房规则未强制展开远处格子")
		w.cell(x)
		p.require(w.predicted(x, w.Tick)[Signal] == 1, "首次访问得到历史调度信号")
		w.addTarget(u.Source, false)
		p.require(r.OK && p.tick("p1", c).Cached && p.recharge(u, r.Card).OK, "地图改变后复用经过校验的逻辑")
		before := u.Bag.Clone()
		u.Hold = false
		w.Step()
		p.require(u.At == h.At.Add(Pos{1, 0}) && reflect.DeepEqual(before, u.Bag) && strings.Contains(u.Why, "占"), "重新查询路径，未瞬移或重复消费")
	}
	cases[24] = func(p *probe) {
		w := p.tutorial()
		w.Players["p1"].Chip = 0
		w.ClockHidden = true
		w = p.start(Spec{Mode: "live", Players: 3})
		p.require(!w.Sandbox() && w.Counter == 0 && len(w.Binds) == 1 && !w.ClockHidden && w.Players["p1"].Chip == 40, "资产、权限和装载独立")
		for _, op := range []string{"disarm", "restore", "hideTick", "train", "setVar", "pause"} {
			p.require(!w.Command("p1", Command{Op: op, Enable: true}, true).OK, "正式世界拒绝 %s", op)
		}
	}
}
