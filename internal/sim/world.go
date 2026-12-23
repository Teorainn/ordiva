package sim

import (
	"errors"
	"fmt"
	"slices"
	"strings"
)

func New(id string, s Spec) (*World, error) {
	if !slices.Contains([]string{"tutorial", "practice", "lab", "bots", "live", "network"}, s.Mode) {
		return nil, errors.New("世界类型无效")
	}
	if s.Seed == 0 {
		s.Seed = 731
	}
	if s.Name == "" {
		s.Name = map[string]string{"tutorial": "初光群岛", "practice": "独立练习", "lab": "隔离试验", "bots": "群岛对抗", "live": "远航", "network": "同域远航"}[s.Mode]
	}
	if len([]rune(s.Name)) > 32 {
		return nil, errors.New("名称最多 32 个字符")
	}
	width, height, count, n := 1, 1, 1, 1
	if s.Mode != "tutorial" && s.Mode != "practice" {
		n = s.Players
		if n == 0 {
			n = 3
		}
		if n < 1 || n > 6 {
			return nil, errors.New("玩家数应在 1 到 6 之间")
		}
		if s.Mode == "network" && n < 2 {
			return nil, errors.New("联机至少两个席位")
		}
		count = n
		if s.Extra {
			count++
		}
		width = min(count, 3)
		if count == 4 {
			width = 2
		}
		height = (count + width - 1) / width
	}
	s.Players = n
	cfg := Defaults()
	for _, param := range []struct {
		value int
		dst   *int
		limit int
		name  string
	}{
		{s.Fee, &cfg.Fee, 5, "行动费"},
		{s.Upkeep, &cfg.Upkeep, 50, "每期维护费"},
		{s.MaintainEvery, &cfg.MaintainEvery, 10000, "维护周期"},
		{s.GrantEvery, &cfg.GrantEvery, 10000, "策略资源补给周期"},
		{s.TokenGrant, &cfg.TokenGrant, cfg.TokenMax, "每期补给 Token"},
		{s.ChipGrant, &cfg.ChipGrant, cfg.ChipMax, "每期补给 Chip"},
		{s.GenFee, &cfg.GenFee, cfg.TokenMax, "生成费"},
		{s.LoadFee, &cfg.LoadFee, cfg.ChipMax, "单卡装载费"},
		{s.Amount, &cfg.Amount, 1000000, "每期发行量"},
	} {
		if param.value == 0 {
			continue
		}
		if param.value < 1 || param.value > param.limit {
			return nil, fmt.Errorf("%s应为 1 至 %d 的整数", param.name, param.limit)
		}
		*param.dst = param.value
	}
	if cfg.Amount < cfg.Upkeep {
		return nil, errors.New("中枢每期发行上限不足以支付防守维护费")
	}
	if s.Cap != 0 {
		if s.Cap < 128 || s.Cap > 1000000 {
			return nil, errors.New("库存上界应为 128 到 1000000")
		}
		cfg.Cap = s.Cap
	}
	if s.Period != 0 {
		if s.Period < 2 || s.Period > 10000 {
			return nil, errors.New("发行周期应为 2 到 10000")
		}
		cfg.Period = s.Period
	}
	if s.TickMS != 0 {
		if s.TickMS < 200 || s.TickMS > 10000 {
			return nil, errors.New("每步 200 到 10000 毫秒")
		}
		cfg.TickMS = s.TickMS
	}
	if s.Initial < 0 || s.Initial >= cfg.Cap {
		return nil, errors.New("初始物资超界")
	}
	if s.SourceInitial < 0 || s.SourceInitial >= cfg.Cap {
		return nil, errors.New("初始负熵点存量超界")
	}
	sourceInitial := s.SourceInitial
	if sourceInitial == 0 {
		sourceInitial = min(100, cfg.Cap-1)
	}
	if s.Mode != "lab" {
		s.Blank = false
		if s.Mode != "network" || s.Scenario != "crossing" {
			s.Scenario = ""
		}
	}
	w := &World{ID: id, Name: s.Name, Mode: s.Mode, Spec: s, Config: cfg, Width: width * Side, Height: height * Side,
		RuleVersion: RulesVersion, DSLVersion: DSLVersion, Rooms: []Room{}, Players: map[string]*Player{}, Units: map[string]*Entity{},
		Cells: map[int]*Cell{}, Defs: map[string]Variable{}, Globals: Stock{}, Recipes: map[string]Recipe{}, Cards: Presets(),
		Binds: map[string]Binding{}, Cache: map[string]string{}, Results: map[string]Result{}, Stats: Stock{}, Events: []Event{}}
	w.initDefs(s.Blank)
	for p := 1; p <= n; p++ {
		key := fmt.Sprintf("p%d", p)
		opening := 40
		if s.Mode == "tutorial" {
			opening = 10
		}
		w.Players[key] = &Player{ID: key, Name: []string{"星槎", "澄湾", "余烬", "长夜", "霜岬", "青曜"}[p-1], Token: opening, Chip: opening, Bot: s.Mode == "bots"}
	}
	for r := 0; r < width*height; r++ {
		owner := ""
		if r < n {
			owner = fmt.Sprintf("p%d", r+1)
		} else if r == n && s.Extra {
			owner = "p1"
		}
		startAt := w.startPosition(r)
		start := s.Initial
		if start == 0 {
			start = 240
			if s.Mode == "tutorial" {
				start = 100
			}
			if s.Mode == "bots" || s.Mode == "lab" {
				start = 460
			}
			start = min(cfg.Cap-1, start)
		}
		core := &Entity{ID: fmt.Sprintf("h%d", r+1), Name: fmt.Sprintf("%d 号生产点", r+1), Kind: "core", Level: "T3", Fixed: true, Owner: owner, At: startAt, Source: startAt.Add(Pos{3, 0}), Bag: Stock{Money: start}, Cards: []string{"base"}, HP: 30, MaxHP: 30}
		core.Home = core.ID
		w.Rooms = append(w.Rooms, Room{ID: r, Core: core.ID, Next: cfg.Period})
		w.Units[core.ID] = core
		w.logActor(Event{Actor: core.ID, Action: "初始配给", OK: true, Reason: fmt.Sprintf("世界初配 · 生产点收到 %d credit", start), After: core.Bag.Clone(), Rule: "genesis"})
	}
	root := &Entity{ID: "world", Name: "天穹中枢", Level: "T4", Kind: "world", At: w.Center(), Fixed: true, Bag: Stock{Money: min(900, cfg.Cap-1), "核心稳定度": 100}, Cards: []string{"genesis", "issue", "aegis"}, HP: 100, MaxHP: 100, Intercept: true, Maintained: true}
	w.Units[root.ID] = root
	w.Binds[ClockAddress] = Binding{ID: ClockAddress, At: root.At, Rule: TickCard}
	for r := range w.Rooms {
		h := w.Core(r)
		w.seedSource(h.Source, sourceInitial)
		w.seedSource(w.secondary(r), 0)
		// This obstruction can be removed through the same transaction path as any other.
		_ = w.cell(w.RoomCenter(r).Add(trainingRock))
		if h.Owner == "" {
			continue
		}
		if s.Mode == "tutorial" || s.Mode == "bots" {
			c := Command{Op: "produce", Actor: h.ID, At: h.At.Add(Pos{1, 0}), Kind: "courier", Cards: []string{"gather", "return"}}
			res := w.produce(Intent{Player: h.Owner, Rule: "preset", Cmd: c})
			if !res.OK {
				return nil, errors.New(res.Message)
			}
			if s.Mode == "bots" {
				h.Auto = true
				if r := w.load(Intent{Player: h.Owner, Cmd: Command{Op: "load", Actor: h.ID, Cards: []string{"factory"}}}); !r.OK {
					return nil, errors.New(r.Message)
				}
			}
		}
	}
	if s.Mode == "tutorial" || s.Mode == "practice" {
		w.addTarget(w.trainingStart(), false)
	}
	if s.Mode == "lab" {
		if err := w.scenario(s.Scenario); err != nil {
			return nil, err
		}
	}
	if s.Mode == "network" && s.Scenario == "crossing" {
		if err := w.prepareCrossing(); err != nil {
			return nil, err
		}
	}
	w.awaken()
	return w, w.Validate()
}
func (w *World) addTarget(p Pos, armed bool) *Entity {
	id := fmt.Sprintf("dummy%d", len(w.Units))
	e := &Entity{ID: id, Name: "训练靶", Level: "T2", Kind: "target", At: p, Bag: Stock{Money: 50}, Owner: "training", Fixed: true, HP: 8, MaxHP: 8, Hold: true}
	if armed {
		e.Kind = "raider"
		e.Name = "投放训练机"
		e.Cards = []string{"route", "drop", "sight", "strike"}
		e.Fixed = false
	}
	w.Units[e.ID] = e
	return e
}
func (w *World) Validate() error {
	if w.RuleVersion != RulesVersion || w.DSLVersion != DSLVersion || w.Width < Side || w.Height < Side || w.Width%Side != 0 || w.Height%Side != 0 || len(w.Rooms) != w.Width*w.Height/(Side*Side) {
		return errors.New("规则版本或空间尺寸不匹配")
	}
	if w.Config.Period < 1 || w.Config.TickMS < 1 || w.Config.GrantEvery < 1 || w.Config.MaintainEvery < 1 || w.Config.Fee < 1 || w.Tick < 0 {
		return errors.New("无效的时间或行动成本")
	}
	if w.Config.GenFee < 1 || w.Config.LoadFee < 1 || w.Config.TokenGrant < 1 || w.Config.ChipGrant < 1 || w.Config.TokenMax < 1 || w.Config.ChipMax < 1 {
		return errors.New("策略资源配置无效")
	}
	for key, player := range w.Players {
		if player == nil || player.ID != key || player.Token < 0 || player.Chip < 0 || player.Token > w.Config.TokenMax || player.Chip > w.Config.ChipMax || player.TokenSpent < 0 || player.ChipSpent < 0 || player.Generated < 0 || player.Loaded < 0 || player.Imported < 0 ||
			player.TokenSpent != player.Generated*w.Config.GenFee || player.ChipSpent != player.Loaded*w.Config.LoadFee {
			return errors.New("策略资源账本无效")
		}
	}
	if w.Units["world"] == nil || w.Binds[ClockAddress].ID != ClockAddress || w.Binds[ClockAddress].Rule != TickCard || w.Binds[ClockAddress].At != w.Units["world"].At {
		return errors.New("底层时钟或中枢无效")
	}
	if w.Mode != "lab" && !w.Protects(w.Units["world"]) {
		return errors.New("正式世界缺少 T4 拦截策略")
	}
	if (w.Mode == "tutorial" || w.Mode == "practice") && len(w.Rooms) != 1 {
		return errors.New("教程仅允许一间房")
	}
	t4 := 0
	count := make([]int, len(w.Rooms))
	seen := map[Pos]bool{}
	bindings := map[string]bool{}
	for k, v := range w.Units {
		if v == nil || k != v.ID || !w.In(v.At) || v.Bag == nil {
			return errors.New("无效实体或坐标")
		}
		if !w.validStock(v.Bag) {
			return fmt.Errorf("%s 库存超界", v.ID)
		}
		for _, id := range v.Cards {
			c, ok := w.Cards[id]
			if !ok || c.Scope != v.Level || (c.Owner != "" && v.Owner != c.Owner) {
				return errors.New("卡片与实体不符")
			}
		}
		switch v.Level {
		case "T2":
			if v.Cargo < 0 || v.Cargo > v.Bag[Money] {
				return errors.New("随身货物与可用余额不符")
			}
			if seen[v.At] {
				return errors.New("同格有两个 T2")
			}
			seen[v.At] = true
			if isFixed(v.Kind) && !v.Fixed {
				return errors.New("建筑固定属性缺失")
			}
		case "T3":
			r := w.RoomID(v.At)
			if r < 0 || w.RoomID(v.Source) != r {
				return errors.New("生产点和初始产点必须在同一个 T3 核心区域")
			}
			count[r]++
			if w.Rooms[r].Core != v.ID || w.Rooms[r].ID != r || v.Home != v.ID || !v.Fixed {
				return errors.New("本体绑定不一致")
			}
		case "T4":
			t4++
			if k != "world" || v.At != w.Center() {
				return errors.New("重复 T4")
			}
		case "T1":
			if v.Binding == "" || bindings[v.Binding] || w.Binds[v.Binding].ID != v.ID || w.Binds[v.Binding].At != v.At {
				return errors.New("T1 绑定冲突")
			}
			bindings[v.Binding] = true
		default:
			return errors.New("未知尺度")
		}
	}
	for addr, b := range w.Binds {
		if addr == ClockAddress {
			continue
		}
		u := w.Units[b.ID]
		if u == nil || u.Level != "T1" || u.Binding != addr || b.At != u.At || !slices.Contains(u.Cards, b.Rule) {
			return errors.New("T1 绑定与规则不符")
		}
		parent := w.Units[u.Home]
		switch b.Rule {
		case "beacon":
			if !parent.Core() || !parent.Owns(u.Owner) || parent != w.Core(w.RoomID(u.At)) || addr != w.signalAddress(u.At) {
				return errors.New("本体与 T1 指向不一致")
			}
		case "local":
			if parent == nil || (!parent.Core() && parent.Level != "T4") || addr != "control/"+u.Home ||
				parent.Invader != u.ID || parent.At != u.At || !parent.Disabled {
				return errors.New("本体与 T1 指向不一致")
			}
		default:
			return errors.New("T1 绑定与规则不符")
		}
	}
	for id, a := range w.Rooms {
		if a.Policy != "" && signalValue(a.Policy) == 0 {
			return errors.New("房间调度信号无效")
		}
		for _, p := range a.Targets {
			if w.RoomID(p) != id {
				return errors.New("调度目标不在本房核心区域")
			}
		}
		for index, mode := range a.Overrides {
			if w.RoomID(w.XY(index)) != id || signalValue(mode) == 0 {
				return errors.New("局部调度信号无效")
			}
		}
	}
	for _, n := range count {
		if n != 1 {
			return errors.New("每房恰有一个 T3")
		}
	}
	if t4 != 1 {
		return errors.New("全世界恰有一个 T4")
	}
	for k, c := range w.Cells {
		if c == nil || !w.In(w.XY(k)) || c.Last > w.Tick || !w.validStock(c.Values) {
			return errors.New("地面库存或时间无效")
		}
	}
	for k, d := range w.Defs {
		if reserved(k) || reserved(d.Name) || k != d.Name {
			return errors.New("变量名冲突")
		}
	}
	for id := range Presets() {
		if c, ok := w.Cards[id]; !ok || c.Source != "预设" {
			return fmt.Errorf("缺少或覆盖预设 %s", id)
		}
	}
	for id, c := range w.Cards {
		if id != c.ID || w.checkCard(c, c.Source == "预设", true) != nil {
			return fmt.Errorf("卡片不可用 · %s", id)
		}
	}
	return nil
}
func reserved(k string) bool {
	k = strings.ToLower(strings.TrimSpace(k))
	return k == "tick" || k == "t1tick" || k == "$tick" || k == ClockAddress || k == TickCard || k == "__proto__" || k == "constructor" || k == "prototype"
}
func (w *World) seedSource(p Pos, initial int) {
	c := w.cell(p)
	c.Values[Node] = 1
	c.Values[Money] = initial
	c.Issued = initial
	if initial > 0 {
		w.Log(Event{Action: "发行", Rule: "genesis", At: p, Actor: "world", OK: true, Reason: fmt.Sprintf("初始发行 %d credit", initial), After: Stock{Money: initial}})
	}
}
func (w *World) scenario(name string) error {
	switch name {
	case "", "blank":
		return nil
	case "beacon":
		h := w.Core(0)
		pos := h.At.Add(Pos{1, 0})
		addr := w.signalAddress(pos)
		b := &Entity{ID: "signal1", Level: "T1", Name: "调度信标", At: pos, Home: h.ID, Owner: h.Owner, Fixed: true, Bag: Stock{Money: 10}, Binding: addr, Cards: []string{"beacon"}}
		w.Binds[addr] = Binding{ID: b.ID, Rule: "beacon", At: pos}
		w.Units[b.ID] = b
	case "layers", "capacity":
		if name == "capacity" && w.Config.Cap < 1000 {
			return errors.New("容量对照需要上界至少为 1000")
		}
		if _, ok := w.Defs[Wood]; !ok {
			return errors.New("请先启用示例资源")
		}
		x := w.addTarget(w.Core(0).At.Add(Pos{1, 0}), true)
		x.Owner = "p1"
		x.Name = "载货试验机"
		x.Home = "h1"
		x.Bag[Wood] = 400
		w.cell(x.At).Values[Wood] = 700
		if name == "layers" {
			x.Bag[Wood] = 5
			w.cell(x.At).Values[Wood] = 12
		}
	case "breach":
		w.addTarget(w.Core(0).At, true)
	case "root":
		w.addTarget(w.Units["world"].At, true)
	case "duel":
		if len(w.Rooms) < 2 {
			return errors.New("边界试验至少两间房")
		}
		for j, p := range w.crossingStarts() {
			x := w.addTarget(p, true)
			x.Owner = fmt.Sprintf("p%d", j+1)
			x.Name = "边界试验机"
			x.Home = w.Core(j).ID
		}
	case "race":
		if len(w.Rooms) < 2 {
			return errors.New("争格试验至少两间房")
		}
		for j, p := range w.crossingStarts() {
			x := w.addTarget(p, true)
			x.Owner = fmt.Sprintf("p%d", j+1)
			x.Name = "争格试验机"
			x.Home = w.Core(j).ID
			x.Hold = false
			x.Order = &Command{Op: "navigate", At: w.crossingTarget()}
		}
	default:
		return errors.New("不存在的隔离方案")
	}
	w.logActor(Event{Actor: "h1", Action: "试验配给", Rule: "genesis", Reason: "隔离场景 · " + name, OK: true})
	return nil
}
