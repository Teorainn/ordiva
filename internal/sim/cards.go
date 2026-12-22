package sim

import (
	"bytes"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"reflect"
	"regexp"
	"slices"
	"strconv"
	"strings"
)

type Expr struct {
	Op    string
	Field string `json:",omitempty"`
	N     int    `json:",omitempty"`
	Args  []Expr `json:",omitempty"`
}
type Card struct {
	ID, Name, Desc, Scope, Do, Source, Owner, Family string
	Version                                          int
	When                                             Expr
	Uses                                             []string `json:",omitempty"`
	Amount                                           int
}

func Always() Expr { return Expr{Op: "always"} }
func Threshold(n int, early bool) Expr {
	ge := Expr{Op: "ge", Field: "cargo", N: n}
	if !early {
		return ge
	}
	return Expr{Op: "or", Args: []Expr{ge, {Op: "and", Args: []Expr{{Op: "eq", Field: "available", N: 0}, {Op: "gt", Field: "cargo", N: 0}}}}}
}
func Presets() map[string]Card {
	cards := map[string]Card{}
	add := func(id, name, desc, scope, op string, cond Expr, n int, uses ...string) {
		cards[id] = Card{ID: id, Name: name, Desc: desc, Scope: scope, Do: op, Source: "预设", Family: id, Version: 1, When: cond, Amount: n, Uses: uses}
	}
	a := Always()
	add("route", "寻路", "沿可通行小格逐步前进，阻塞时重算。", "T2", "route", a, 0)
	add("sight", "视觉", "观察五格内未被遮挡的目标，塔可观察六格。", "T2", "sight", a, 0)
	add("scan", "获取信息", "只读取当下可见的变量，区分未知、零与拒绝。", "T2", "scan", a, 0)
	add("gather", "采集", "预算往返、采集、交付和下次取货费用，每次最多采集 50。", "T2", "gather", a, 50, "route", "scan")
	add("return", "运输", "携带货物满 50 或来源暂空时锁定回程，交付后再出发。", "T2", "haul", Threshold(50, true), 50, "route", "scan")
	add("strike", "攻击", "视线、射程与阵营允许时，消耗行动费攻击。", "T2", "strike", a, 0, "sight")
	add("shield", "防御", "保护身旁的己方本体，按期付费拦截投放。", "T2", "shield", a, 0, "sight")
	add("break", "破障", "在相邻位置消耗行动费降低障碍耐久。", "T2", "break", a, 0)
	add("drop", "投放", "抵达目标本体后单独投放 T1，检查既有防守。", "T2", "drop", a, 0, "route")
	add("wall", "墙体", "固定占位并遮挡视线和弹道。", "T2", "wall", a, 0)
	add("storage", "存取", "相邻单位可进行逐笔实物交接。", "T2", "storage", a, 0)
	add("base", "房间控制", "管理所属房间，按本地库存生产和下令。", "T3", "base", a, 0)
	add("factory", "保留再生产", "结余足够且有空位时，再生产一台单位。", "T3", "factory", Expr{Op: "ge", Field: "balance", N: 135}, 50)
	add("lock", "封锁外部写入", "拒绝外部交接，每期付维护费。", "T3", "lock", a, 0)
	add("allow", "放行交付", "仅放行指定己方运输员对本生产点的交付。", "T3", "allow", a, 0)
	add("intercept", "拦截投放", "预先拦截本体格投放，余额不足即失效。", "T3", "intercept", a, 0)
	add("genesis", "初始地形", "按种子与世界坐标决定初始地形。", "T4", "genesis", a, 0)
	add("issue", "周期发行", "在已登记负熵点向可用空间发行。", "T4", "issue", a, 0)
	add("aegis", "天穹拦截", "拦截针对世界本体的局部投放。", "T4", "aegis", a, 0)
	add(TickCard, "底层时钟", "由底层唯一维护。", "T1", "clock", a, 0)
	add("beacon", "同格调度", "用本地余额设置所在格的调度信号。", "T1", "beacon", a, 0)
	add("local", "局部干预", "只可干预已经攻入的本体。", "T1", "local", a, 0)
	return cards
}

func (w *World) CheckCard(c Card, preset bool) error {
	return w.checkCard(c, preset, false)
}
func (w *World) checkCard(c Card, preset, stored bool) error {
	if c.ID == "" || len(c.ID) > 96 || c.Name == "" || len([]rune(c.Name)) > 48 || len(c.Desc) > 640 || c.Version < 1 || c.Amount < 0 || c.Amount > 1000000 || len(c.Uses) > 8 {
		return errors.New("卡片元数据无效或超出限制")
	}
	def, ok := Presets()[c.Family]
	if !ok || c.Scope != def.Scope || c.Do != def.Do {
		return errors.New("未知操作符或作用域与行为不符")
	}
	if preset && (c.ID != c.Family || c.Owner != "" || stored && !reflect.DeepEqual(c, def)) {
		return errors.New("预设标识无效")
	}
	if !preset && (c.Scope != "T2" && c.Scope != "T3" || c.Source == "预设" || w.Players[c.Owner] == nil) {
		return errors.New("拒绝绑定受保护层级或无效身份")
	}
	if (c.Do == "haul" || c.Do == "gather") && c.Amount < 1 {
		return errors.New("回运或采集数量必须为正")
	}
	if !slices.Equal(c.Uses, def.Uses) {
		return errors.New("卡片依赖不能越权变更")
	}
	for _, id := range c.Uses {
		ref, ok := w.Cards[id]
		if !ok || ref.Scope != c.Scope || id == c.ID || ref.Source != "预设" {
			return errors.New("非法依赖")
		}
	}
	count := 0
	var walk func(Expr, int) error
	walk = func(e Expr, depth int) error {
		count++
		if count > 40 || depth > 6 || len(e.Args) > 8 {
			return errors.New("表达式深度或执行预算超限")
		}
		switch e.Op {
		case "and", "or":
			if len(e.Args) < 2 || e.Field != "" || e.N != 0 {
				return errors.New("逻辑参数非法")
			}
			for _, arg := range e.Args {
				if err := walk(arg, depth+1); err != nil {
					return err
				}
			}
		case "always":
			if e.Field != "" || e.N != 0 || len(e.Args) > 0 {
				return errors.New("常量条件参数非法")
			}
		case "eq", "ge", "gt", "lt", "le":
			if !slices.Contains([]string{"balance", "cargo", "available", "hp", "tick"}, e.Field) || e.N < 0 || e.N > 1000000 || len(e.Args) > 0 {
				return errors.New("未知、越权或无效字段")
			}
			if e.Field == "tick" && w.ClockHidden && !preset && !stored {
				return errors.New("底层时间不可访问")
			}
		default:
			return errors.New("条件操作符不在许可列表")
		}
		return nil
	}
	return walk(c.When, 1)
}

type Facts struct {
	Balance, Cargo, Available, HP, Tick int
	Hidden, Unknown                     bool
}

func Eval(e Expr, f Facts) (bool, bool) {
	switch e.Op {
	case "always":
		return true, true
	case "and", "or":
		value := e.Op == "and"
		for _, a := range e.Args {
			v, ok := Eval(a, f)
			if !ok {
				return false, false
			}
			if e.Op == "and" {
				value = value && v
			} else {
				value = value || v
			}
		}
		return value, true
	}
	var v int
	switch e.Field {
	case "balance":
		v = f.Balance
	case "cargo":
		v = f.Cargo
	case "available":
		if f.Unknown {
			return false, false
		}
		v = f.Available
	case "hp":
		v = f.HP
	case "tick":
		if f.Hidden {
			return false, false
		}
		v = f.Tick
	default:
		return false, false
	}
	switch e.Op {
	case "ge":
		return v >= e.N, true
	case "gt":
		return v > e.N, true
	case "eq":
		return v == e.N, true
	case "le":
		return v <= e.N, true
	case "lt":
		return v < e.N, true
	}
	return false, false
}
func (w *World) Equipped(e *Entity, op string) *Card {
	if e == nil {
		return nil
	}
	// One binding is one charge. Preset dependencies grant their own primitive only.
	for j := len(e.Cards) - 1; j >= 0; j-- {
		c := w.Cards[e.Cards[j]]
		if c.Do == op {
			return &c
		}
	}
	for _, id := range e.Cards {
		for _, ref := range w.Cards[id].Uses {
			c := w.Cards[ref]
			if c.Do == op {
				return &c
			}
		}
	}
	return nil
}
func (w *World) facts(e *Entity) Facts {
	f := Facts{Balance: e.Bag[Money], Cargo: e.Cargo, Tick: w.Tick, HP: e.HP, Hidden: w.ClockHidden}
	if e.At == e.Source && w.In(e.Source) {
		f.Available = w.predicted(e.Source, w.Tick)[Money]
	} else {
		f.Unknown = true
	}
	return f
}
func (w *World) Has(e *Entity, op string) bool {
	c := w.Equipped(e, op)
	if c == nil {
		return false
	}
	on, known := Eval(c.When, w.facts(e))
	return on && known
}
func (w *World) loadCost(player, scope, kind string, cards []string) (int, error) {
	if len(cards) > 12 {
		return 0, errors.New("卡槽不足")
	}
	seen := map[string]bool{}
	for _, id := range cards {
		c, ok := w.Cards[id]
		if !ok || c.Scope != scope || c.Owner != "" && c.Owner != player || seen[c.Family] {
			return 0, errors.New("重复的策略或卡片权限、作用域不匹配")
		}
		if kind == "wall" && c.Do != "wall" || kind == "bank" && c.Do != "storage" || kind == "tower" && !slices.Contains([]string{"sight", "strike", "scan", "shield"}, c.Do) || !isFixed(kind) && (c.Do == "wall" || c.Do == "storage") {
			return 0, errors.New("固定属性不允许这张卡")
		}
		if c.Owner != "" {
			if err := w.CheckCard(c, false); err != nil {
				return 0, err
			}
		}
		seen[c.Family] = true
	}
	return len(cards) * w.Config.LoadFee, nil
}
func replaceCards(w *World, prev, added []string) []string {
	n := slices.Clone(prev)
	for _, id := range added {
		n = slices.DeleteFunc(n, func(s string) bool { return w.Cards[s].Family == w.Cards[id].Family })
		n = append(n, id)
	}
	return n
}

// Loading consumes physical chips, including replacement and reinstallation.
// A stored card has no rental cost and unloading never refunds chips.
func (p *Player) payLoad(chips, n int) {
	p.Chip -= chips
	p.ChipSpent += chips
	p.Loaded += n
}

func (w *World) load(i Intent) Result {
	e := w.Units[i.Cmd.Actor]
	p := w.Players[i.Player]
	if !e.Active() || !e.Owns(i.Player) || p == nil || !e.T2() && !e.Core() {
		return w.Reject(i, "当前实体不可操作")
	}
	add := i.Cmd.Cards
	if len(add) == 0 {
		return w.Reject(i, "请指定卡片")
	}
	cost, err := w.loadCost(e.Owner, e.Level, e.Kind, add)
	if err != nil {
		return w.Reject(i, err.Error())
	}
	for _, id := range add {
		if slices.Contains(e.Cards, id) {
			return w.Reject(i, "已在此实体装载，未重复收费")
		}
	}
	combined := replaceCards(w, e.Cards, add)
	if _, err = w.loadCost(p.ID, e.Level, e.Kind, combined); err != nil {
		return w.Reject(i, err.Error())
	}
	if p.Chip < cost {
		return w.Reject(i, "Chip 不足，未装载")
	}
	p.payLoad(cost, len(add))
	e.Cards = combined
	return w.logActor(Event{OK: true, Actor: e.ID, Request: i.Cmd.Request, Action: "装载", Rule: cardsLabel(add), Chip: cost, Reason: fmt.Sprintf("装载 %d 份，下一步使用新版本", len(add))})
}

// DecodeCard accepts structured data only. No text from a model is ever evaluated.
func DecodeCard(raw []byte) (Card, error) {
	var c Card
	if len(raw) > 8192 {
		return c, errors.New("模型输出过长")
	}
	dec := json.NewDecoder(bytes.NewReader(raw))
	dec.DisallowUnknownFields()
	if err := dec.Decode(&c); err != nil {
		return c, errors.New("模型响应不符合卡片结构")
	}
	if err := dec.Decode(&struct{}{}); err != io.EOF {
		return c, errors.New("卡片包含额外内容")
	}
	return c, nil
}

var numeric = regexp.MustCompile(`[0-9]+`)

// A bounded local grammar makes unsupported conditions explicit. The mock
// cannot silently ignore an extra action or pretend it spoke to a model.
var deliveryGoal = regexp.MustCompile(`^(?:每次|请)?(?:带回|带到|携带|运回|收集|采集|带满|有|满|达到|带)[0-9]+(?:个|份)?(?:credit)?(?:(?:就|再|时|后)?(?:送回|交回|返回|回到|回运|带回)(?:生产点|基地|仓库)?)?(?:[,，]?(?:当)?(?:有货但|有货时|有货且)?(?:来源|产点|负熵点|源头|资源点)(?:暂时|暂|没货|已)?(?:空了|为空|空|枯竭|耗尽)(?:时|了|就)?(?:有货|带货|有货物)?(?:也|就)?(?:先|提前|马上)?(?:回来|回运|返回|带回|交回|送回)(?:生产点|基地)?)?[。！!]?$`)

var englishDeliveryGoal = regexp.MustCompile(`(?i)^(?:return(?: to base)? with|bring back|deliver) [0-9]+(?: credit)?(?:,? (?:or )?return early(?: with cargo)? if (?:the )?source is (?:empty|depleted))?[.!]?$`)

func Mock(goal, fault string) ([]byte, error) {
	n := numeric.FindString(goal)
	q, err := strconv.Atoi(n)
	words := strings.Fields(goal)
	english := englishDeliveryGoal.MatchString(strings.Join(words, " "))
	chinese := strings.Contains(goal, "回") && deliveryGoal.MatchString(strings.Join(words, ""))
	if err != nil || q < 1 || q > 999999 || (!chinese && !english) {
		return nil, errors.New("未识别条件。模拟器支持一个回运数量和来源提前枯竭。原卡保持不变")
	}
	early := english && strings.Contains(strings.ToLower(goal), "early") || strings.Contains(goal, "空") || strings.Contains(goal, "枯竭") || strings.Contains(goal, "耗尽")
	c := Presets()["return"]
	c.Source = "模拟"
	c.When = Threshold(q, early)
	c.Amount = q
	c.Name = fmt.Sprintf("带回 %d", q)
	c.Desc = fmt.Sprintf("货物达到 %d 时回运", q)
	if early {
		c.Desc += "，来源暂空且有货时提前返回"
	}
	switch fault {
	case "invalid":
		return []byte("[]"), nil
	case "timeout":
		return nil, errors.New("模拟请求超时，未扣 Token")
	case "denied":
		c.Do = "writeCredit"
	case "deep":
		for j := 0; j < 8; j++ {
			c.When = Expr{Op: "and", Args: []Expr{c.When, Always()}}
		}
	}
	return json.Marshal(c)
}
func (w *World) CacheKey(owner string, c Command, model string) string {
	var cards []string
	if e := w.Units[c.Actor]; e != nil {
		cards = e.Cards
	}
	return w.keyForBindings(owner, c, model, cards)
}

// Include the bound version and its referenced primitives. Looking only at
// the family's original preset would conflate edited strategies.
func (w *World) keyForBindings(owner string, c Command, model string, cards []string) string {
	capabilities := []string{}
	for _, id := range cards {
		card := w.Cards[id]
		capabilities = append(capabilities, fmt.Sprintf("%s@%d", id, card.Version))
		for _, ref := range card.Uses {
			capabilities = append(capabilities, fmt.Sprintf("%s>%s@%d", id, ref, w.Cards[ref].Version))
		}
	}
	slices.Sort(capabilities)
	b, _ := json.Marshal([]any{owner, model, w.RuleVersion, w.DSLVersion, capabilities, strings.Join(strings.Fields(c.Goal), " "), c.Fault, w.ClockHidden})
	return string(b)
}
func (w *World) Generate(owner string, c Command, model string, call func(string, string) ([]byte, error)) Result {
	i := Intent{Player: owner, Cmd: c, Rule: model}
	p := w.Players[owner]
	if p == nil || !w.Units[c.Actor].Owns(owner) || !w.Units[c.Actor].Active() {
		return No("不能为此身份生成策略")
	}
	key := w.CacheKey(owner, c, model)
	if id, ok := w.Cache[key]; ok {
		if card, found := w.Cards[id]; found && card.Owner == owner && w.CheckCard(card, false) == nil {
			res := w.logActor(Event{Actor: c.Actor, Owner: owner, Action: "复用", Rule: id, OK: true, Request: c.Request, Reason: fmt.Sprintf("已复用同版本，无生成费 · %s v%d", card.Name, card.Version)})
			res.Card = id
			res.Cached = true
			if c.Request != "" {
				w.Results[c.Request] = res
			}
			return res
		}
	}
	if p.Token < w.Config.GenFee {
		return w.Reject(i, "Token 不足")
	}
	if len([]rune(c.Goal)) < 2 || len([]rune(c.Goal)) > 240 || call == nil {
		return w.Reject(i, "模拟目标无效或模拟服务不可用")
	}
	raw, err := call(c.Goal, c.Fault)
	if err != nil {
		return w.Reject(i, err.Error())
	}
	draft, err := DecodeCard(raw)
	if err != nil {
		return w.Reject(i, err.Error())
	}
	if draft.Scope != "T2" || draft.Family != "return" {
		return w.Reject(i, "模型越权，当前模板只允许生成运输卡")
	}
	draft.Source = "真实"
	if model == "mock" {
		draft.Source = "模拟"
	}
	res := w.publish(i, draft, true)
	if res.OK {
		w.Cache[key] = res.Card
		// Repeating the exact goal after installing its own output is still
		// a cache hit. A different edit or plugin set has a different key.
		e := w.Units[c.Actor]
		if e.Level == draft.Scope {
			bindings := replaceCards(w, e.Cards, []string{res.Card})
			w.Cache[w.keyForBindings(owner, c, model, bindings)] = res.Card
		}
	}
	return res
}
func (w *World) publish(i Intent, draft Card, paid bool) Result {
	p := w.Players[i.Player]
	if p == nil {
		return No("未选择有效身份")
	}
	draft.Owner = p.ID
	v := 1
	for _, c := range w.Cards {
		if c.Family == draft.Family && (c.Owner == "" || c.Owner == p.ID) {
			v = max(v, c.Version+1)
		}
	}
	draft.Version = v
	draft.ID = fmt.Sprintf("%s/%s/%d", p.ID, draft.Family, v)
	if err := w.CheckCard(draft, false); err != nil {
		return w.Reject(i, err.Error())
	}
	fee := 0
	if paid {
		fee = w.Config.GenFee
		if fee > p.Token {
			return w.Reject(i, "Token 不足")
		}
		p.Token -= fee
		p.TokenSpent += fee
		p.Generated++
	}
	w.Cards[draft.ID] = draft
	res := w.logActor(Event{Actor: i.Cmd.Actor, Owner: i.Player, Action: Verb(i.Cmd.Op), Rule: draft.ID, OK: true, Request: i.Cmd.Request, Token: fee, Reason: fmt.Sprintf("%s · %s v%d 已校验并保存", draft.Source, draft.Name, draft.Version)})
	res.Card = draft.ID
	if i.Cmd.Request != "" {
		w.Results[i.Cmd.Request] = res
	}
	return res
}
