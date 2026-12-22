package sim

import (
	"fmt"
	"strings"
)

// Each probe gets its own world. The UI can run one without touching any save.
// Status refers only to this execution layer. Device and GUI evidence is separate.
type Check struct {
	ID, Title, Status, Detail string
	Seed                      int64
	Trace                     []string
}
type probe struct {
	*Check
	w *World
}
type testCase func(*probe)

var cases = map[int]testCase{}
var titles = []string{
	"占位独占", "同步争格与重放", "管理范围与局部优先", "多房物流", "库存端点", "多资源原子结算", "T4 注册与保护", "制造价值", "本地生产与装载", "生成与执行账单",
	"策略资源补发", "来源隔离与非法表达式", "开放、封锁和放行", "维护到期", "投放与失能", "同一步攻入与生产", "正式中枢与隔离撤防", "激活来源与视野", "分段发行", "重启与重复请求",
	"独立开局", "身份隔离与解释", "缓存重用与惰性区域", "试验边界", "方案确认记录", "房间与本体一一对应", "底层时空", "种子与探索顺序", "破障与恢复", "房界等距对照",
	"全局与逐格变量", "取值定义切换", "双尺度地图和定位", "运行时变量", "图层与随身库存", "图形入口验收", "教程单房约束", "双轮回运", "七类决策", "组合与再生产",
	"模拟策略回运", "真实模型回执", "三类固定设施", "塔防与库房交接", "加工与再加工", "多方开局", "多方实战", "双设备建局", "双设备同步与隔离", "双设备断线重试",
	"全 GUI 验收", "编辑、试跑与版本", "资源登记与非法配方", "观察者四种组合", "唯一时钟引用", "时钟隐藏与保留名", "可预测变量与复杂策略", "休眠与时间余量", "行动费边界", "精确估值与严格折损",
}

func (p *probe) start(spec Spec) *World {
	spec.Seed = p.Seed
	w, err := New("probe", spec)
	if err != nil {
		panic(err)
	}
	p.w = w
	p.note("%s · %s · %d 房 · %s / %s", spec.Mode, spec.Scenario, len(w.Rooms), w.RuleVersion, w.DSLVersion)
	return w
}
func (p *probe) note(format string, args ...any) {
	p.Trace = append(p.Trace, fmt.Sprintf(format, args...))
}
func (p *probe) require(pass bool, text string, args ...any) {
	msg := fmt.Sprintf(text, args...)
	if !pass {
		panic(msg)
	}
	p.Trace = append(p.Trace, msg)
}
func (p *probe) run(test testCase) {
	defer func() {
		if err := recover(); err != nil {
			p.Status = "失败"
			p.Detail = fmt.Sprint(err)
		}
	}()
	test(p)
	if p.w != nil {
		if err := p.w.Validate(); err != nil {
			panic(err)
		}
		for _, e := range p.w.Events[max(0, len(p.w.Events)-4):] {
			p.note("t%d #%d %s %s · %s · %d Credit / %d Token / %d Chip", e.Tick, e.Seq, e.Actor, e.Action, e.Reason, e.Fee, e.Token, e.Chip)
		}
	}
	p.Status = "通过"
	p.Detail = "已在隔离引擎复验"
}
func Checks(id string) []Check {
	out := []Check{}
	for j, title := range titles {
		n := j + 1
		key := fmt.Sprintf("R%02d", n)
		if id != "" && strings.ToUpper(id) != key {
			continue
		}
		p := probe{Check: &Check{ID: key, Title: title, Status: "未执行", Detail: "需独立的 GUI 或系统证据", Seed: 731, Trace: []string{}}}
		switch n {
		case 42:
			p.Detail = "需要玩家授权的真实模型回执，模拟服务不计入"
		case 48, 49, 50:
			p.Status = "受阻"
			p.Detail = "必须在两台独立设备的可信局域网上复验"
		case 25:
			p.Detail = "见项目决策记录，不能用运行时断言代替"
		default:
			if test := cases[n]; test != nil {
				p.run(test)
			}
		}
		out = append(out, *p.Check)
	}
	return out
}
