package sim

import (
	"fmt"
	"slices"
)

// Command is the only mutation entry point exposed to players. The actor is
// checked against the server session. Client-supplied state is never accepted.
func (w *World) Command(player string, c Command, admin bool) Result {
	if w.Players[player] == nil {
		return No("席位无效")
	}
	if len(c.Targets) > Side*Side || len(c.Cards) > 12 || len(c.Goods) > 24 {
		return No("请求过大")
	}
	if c.Op == "crossing" {
		return w.crossingReady(player, c.Enable)
	}
	if d := w.Crossing; d != nil && d.Seq == 0 && d.Ready[player] && d.Units[player] == c.Actor {
		return No("先锋机正在等待争格，请先取消准备")
	}
	if admin && w.Sandbox() {
		switch c.Op {
		case "hideTick":
			w.ClockHidden = c.Enable
			return Yes("已更新底层时钟查看权限")
		case "disarm":
			if w.Mode != "lab" || w.Spec.Scenario != "root" || !w.Units["world"].Active() {
				return No("仅中枢隔离试验可调整拦截")
			}
			e := w.Units["world"]
			e.Intercept = !c.Enable
			e.Maintained = !c.Enable
			return Yes("已应用隔离拦截设置")
		case "train":
			pad := w.trainingStart()
			if w.Mode == "tutorial" || w.Mode == "practice" {
				for _, id := range Keys(w.Units) {
					u := w.Units[id]
					if u.Owner == "training" && u.Kind == "target" {
						pad = u.At
						delete(w.Units, id)
					}
				}
			}
			for _, id := range Keys(w.Units) {
				u := w.Units[id]
				if u.Owner == "training" && !u.Fixed {
					u.Hold = false
					target := w.Core(0)
					if w.Spec.Scenario == "root" {
						target = w.Units["world"]
					}
					u.Order = &Command{Op: "invade", Target: target.ID, At: target.At}
					return Yes("训练机已接到独立投放命令")
				}
			}
			if w.Mode != "tutorial" && w.Mode != "practice" {
				return No("请使用本体试验场景")
			}
			if w.Occupant(pad) != nil || w.Block(pad) {
				return No("训练位已占用")
			}
			u := w.addTarget(pad, true)
			u.Hold = false
			u.Order = &Command{Op: "invade", Target: w.Core(0).ID, At: w.Core(0).At}
			return Yes("已启动本房攻防训练，训练机正在接近本体")
		case "trial":
			if c.Draft == nil || !w.Units[c.Actor].Owns(player) || !w.Units[c.Actor].Active() {
				return No("请选择兼容的本方实体")
			}
			trial := w.Clone()
			draft := *c.Draft
			draft.Source = "试验"
			p := trial.publish(Intent{Player: player, Cmd: c}, draft, false)
			if !p.OK {
				return p
			}
			entity := trial.Units[c.Actor]
			cards := replaceCards(trial, entity.Cards, []string{p.Card})
			if _, err := trial.loadCost(player, entity.Level, entity.Kind, cards); err != nil {
				return No(err.Error())
			}
			entity.Cards = cards
			trial.Advance(trial.Tick+8, false)
			return Yes(fmt.Sprintf("隔离试跑 8 步 · %s %s · 余额 %d · %s", entity.Name, entity.At, entity.Bag[Money], entity.Why))
		case "publish":
			if c.Draft == nil {
				return No("缺少预设")
			}
			draft := *c.Draft
			draft.Source = "试验"
			if !w.Units[c.Actor].Owns(player) || !w.Units[c.Actor].Active() {
				return No("当前身份无法发布")
			}
			return w.publish(Intent{Player: player, Cmd: c}, draft, false)
		case "revealVar":
			d, ok := w.Defs[c.Name]
			if !ok || d.Owner != "T4" || d.Protected || c.Name == Money {
				return No("变量不允许调整展示授权")
			}
			if w.Restricted == nil {
				w.Restricted = map[string]bool{}
			}
			w.Restricted[c.Name] = !c.Enable
			return Yes("已更新图层可见性")
		case "setVar":
			d, ok := w.Defs[c.Name]
			if !ok || d.Protected || !d.Valid(c.Value) || w.Restricted[c.Name] || reserved(c.Name) {
				return No("变量受保护、未知或超界")
			}
			switch d.Scope {
			case "cell":
				if !w.In(c.At) {
					return No("越界")
				}
				w.cell(c.At).Values[c.Name] = c.Value
			case "global":
				w.Globals[c.Name] = c.Value
			case "entity":
				if !w.Units[c.Actor].Owns(player) {
					return No("实体无效")
				}
				w.Units[c.Actor].Bag[c.Name] = c.Value
			default:
				return No("不能直接增加物资")
			}
			return Yes("已调整隔离变量")
		}
	}
	e := w.Units[c.Actor]
	if !e.Owns(player) || !e.Active() {
		return No("没有当前实体的行动权，或本体已失能")
	}
	if c.Op == "break" || c.Op == "assign" && c.Mode == "break" {
		if !w.In(c.At) || !w.visibleAt(player, c.At) {
			return No("请选择可见的岩石或敌方城墙")
		}
		if wall := w.Occupant(c.At); c.Target == "" && wall != nil && wall.Kind == "wall" {
			c.Target = wall.ID
		}
		if !w.obstacle(e, c.At, c.Target) {
			return No("请选择可见的岩石或敌方城墙")
		}
	}
	i := Intent{Player: player, Cmd: c, Rule: "manual"}
	if c.Target != "" && c.Op != "regulate" {
		t := w.Units[c.Target]
		if t == nil || !t.Owns(player) && !w.Vision(player)[w.Index(t.At)] {
			return No("目标不在当前行动视野内")
		}
	}
	switch c.Op {
	case "register":
		if !e.Core() || c.Variable == nil {
			return No("通过 T3 提交变量定义")
		}
		if err := w.register(*c.Variable); err != nil {
			return No(err.Error())
		}
		action := "注册"
		if c.Variable.Scope == "stock" {
			action = "注册资源"
		}
		return w.logActor(Event{Actor: e.ID, Action: action, Rule: "T4", OK: true, Reason: c.Variable.Name + " 已登记，注册不发行货物"})
	case "registerRecipe":
		if !e.Core() || c.Recipe == nil {
			return No("通过 T3 提交配方")
		}
		r := *c.Recipe
		if w.restrictedStock(r.In) || w.restrictedStock(r.Out) {
			return No("无权引用已隐藏的资源")
		}
		if _, ok := w.Recipes[r.Name]; ok {
			return No("配方名称已存在")
		}
		in, out, err := w.Quote(r)
		if err != nil {
			return No(err.Error())
		}
		w.Recipes[r.Name] = r
		return Yes(fmt.Sprintf("配方已登记，价值 %d → %d（百分之一 credit）", in, out))
	case "generate", "import":
		if c.Op == "generate" && c.Mode == "mock" && c.Payload == "" {
			return w.Generate(player, c, "mock", Mock)
		}
		return w.registerCandidate(i)
	case "setAuto":
		if !e.Core() || w.Equipped(e, "factory") == nil {
			return No("先为生产点装载再生产策略")
		}
		e.Auto = c.Enable
		return Yes("已调整自动再生产")
	case "assign":
		if !e.T2() || e.Fixed {
			return No("固定 T2 不能移动或更换运输路线")
		}
		switch c.Mode {
		case "hold":
			e.Hold = true
			e.Order = nil
		case "auto":
			e.Order = nil
			e.Hold = false
		case "source":
			if !w.In(c.At) || !w.Vision(player)[w.Index(c.At)] || w.peek(c.At)[Node] != 1 {
				return No("选择可见的负熵点")
			}
			e.Source = c.At
			e.Order = nil
			e.Hold = false
		case "navigate", "break", "attack", "invade":
			if !w.In(c.At) {
				return No("目标越界")
			}
			if !w.Has(e, "route") || c.Mode == "break" && !w.Has(e, "break") || c.Mode == "attack" && !w.Has(e, "strike") || c.Mode == "invade" && !w.Has(e, "drop") {
				return No("请装载寻路及相应行动卡")
			}
			if c.Mode == "attack" || c.Mode == "invade" {
				u := w.Units[c.Target]
				if !u.Active() || u.Owner == player || c.Mode == "attack" && !enemyT2(e, u) || c.Mode == "invade" && !u.Core() && u.Level != "T4" {
					return No("攻击需要敌方 T2，投放需要有效的敌方本体")
				}
				c.At = u.At
			}
			e.Order = &Command{Op: c.Mode, At: c.At, Target: c.Target}
			e.Hold = false
		default:
			return No("无效的指派")
		}
		return w.logActor(Event{Actor: e.ID, Action: "指派", Rule: "manual", Reason: w.Hint(e), OK: true})
	case "scan":
		if !w.Has(e, "scan") || !w.Sees(e, c.At) || w.Restricted[c.Name] {
			return No("信息不可见或无权访问")
		}
		if c.Name == "tick" {
			_, v, ok := w.TickRef(c.At)
			if !ok {
				return No("拒绝访问")
			}
			return Yes(fmt.Sprintf("tick = %d", v))
		}
		if reserved(c.Name) {
			return No("拒绝访问")
		}
		d, ok := w.Defs[c.Name]
		if !ok || d.Scope != "stock" && d.Scope != "cell" {
			return No("没有该格变量")
		}
		v, _ := w.Read(c.Name, w.predicted(c.At, w.Tick), w.Tick)
		return Yes(fmt.Sprintf("%s = %d", c.Name, v))
	case "move", "collect", "deposit", "withdraw", "produce", "craft", "attack", "break", "dismantle", "invade", "defense", "load", "unload", "regulate", "write":
		if c.Op == "dismantle" && !w.canDismantle(player, e, w.Units[c.Target]) {
			return No("只能由原生产点拆除本房己方城墙")
		}
		if c.Op == "attack" && !enemyT2(e, w.Units[c.Target]) {
			return No("只能攻击敌方单位或建筑")
		}
		if slices.ContainsFunc(w.Pending, func(x Intent) bool { return x.Cmd.Actor == e.ID }) {
			return No("本步已有该实体的请求，等待结算")
		}
		if c.Op == "move" || c.Op == "break" || c.Op == "collect" || c.Op == "deposit" || c.Op == "withdraw" {
			if !w.In(c.At) {
				return No("地点越界")
			}
		}
		w.Pending = append(w.Pending, i)
		return Result{OK: true, Queued: true, Message: "已提交，下一步结算", Request: c.Request}
	default:
		return No("无效或越权的请求")
	}
}
