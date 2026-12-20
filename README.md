# Ordiva

一个受 Screeps 启发、但不复刻 Screeps 的模拟世界实验台。当前版本是可运行的单进程、确定性 Python MVP，既可以研究规则内核，也能看到一个会自己生产、采矿、运输和交付的 **Credit Colony**。原有九格实验用来观察三件事：

- 嵌套规则如何组合：T1 只控制自己绑定的变量，T3 为整个辖区制定约束，T4 是世界规则的来源；
- Runtime 如何把约束落实为操作：权限、能量账户、执行预算都由内核结算，DSL 只描述规则数据；
- 惰性环境如何得到确定结果：用历史扣费记录补算错过的 Tick，而不是简单跳过时间。

> 这是机制实验，不是完整游戏。具体数值、实验开关和内核范围均不代表已经定案的世界设计。

仓库里有三个相系但互不干扰的运行入口：原有的九格实验控制台与 `run` 场景；通用的**模板世界**引擎，把规则蓝图、持久化世界数据和求值运行时分开，提供 `world` 命令（通用 `world` 世界仍不自动运行规则，也尚未接入 GUI）；以及建立在模板引擎上的 **Credit Colony**，提供真实 16×16 经济模拟、`colony` / `gui --colony` 入口和存档续跑。三套入口都保留，旧实验的数据和语义没有被替换。

## 快速开始

需要 Python 3.14+。交互控制台使用 NiceGUI，`uv sync` 会安装锁定的依赖；也可以直接从源码运行。

```powershell
# 安装项目与依赖（直接运行依赖是 NiceGUI，构建后端是 hatchling）
uv sync

# 两种等价入口
uv run ordiva demo defense
python main.py demo defense

# 启动交互式世界控制台（自动打开浏览器）
uv run ordiva gui
# 只启动服务，不打开浏览器
python main.py gui --no-open --port 8080

# Credit Colony：运行 30 Tick，打印摘要和本次事件
python main.py colony --ticks 30 --trace

# Credit Colony 的独立交互页面（自动打开浏览器）
python main.py gui --colony
```

常用命令：

```powershell
# 同一内置对照，同时展示默认策略与 T4 任命豁免策略
python main.py demo defense --ticks 8

# 单独运行采用豁免策略的 JSON 场景
python main.py run examples/defense_exempt.json --ticks 8

# 惰性环境：在 Tick 20 才激活 cell0
python main.py demo lazy --ticks 20

# 执行 JSON 场景；--json 输出适合后续处理的完整结果
python main.py run examples/frozen_growth.json --trace
python main.py run examples/defense_exempt.json --json
python main.py run examples/frozen_growth.json --ticks 6 --policy constraints_bind_writers --lazy

# 查看可用命令
python main.py --help
python main.py run --help
```

JSON 场景只接受明确的字段，拼错字段会报错；执行器的语义校验错误会以非零退出码和说明返回，不会留下半执行状态。整数运算范围不受机器整数宽度限制。

## Credit Colony：能自己生产、采矿、运输、交付的小世界

![Credit Colony 在真实浏览器中推进到 Tick 15](docs/screenshots/09-credit-colony-tick15.png)

`colony` 推进的不是脚本动画，而是真实存在的实体和账户。默认世界有 1 个 Controller、1 个 Base、4 个 Resource Node；Controller 花费 8 Credit 后，运行时才创建带新 UUID 的 Creep。Creep 从空地出生，走向库存最多的资源点，逐点采收并增加自己的背包，满载后返航，在 Base 逐点减少背包并增加 Base 金库。默认运行到 Tick 30 的实际结果是：出生 4 个 Creep、累计采收 18 并交付 18、Base 金库 10、Controller 金库 0，`issued 126 = global 94 + burned 32`。这 126 初始 Credit 分布为 Controller 24、四个资源点 30/24/18/30，Base 起初为 0；全程没有凭空复制，也没有用前端数字装作扣费。

```powershell
# 运行 20 Tick 并原子写盘
python main.py colony --ticks 20 --save .\colony.json

# 读取同一世界继续 20 Tick；不加 --ticks 只查看、不推进
python main.py colony --load .\colony.json --ticks 20 --trace

# 直接获得 snapshot 与事件的 JSON
python main.py colony --ticks 5 --json

# 启动独立的 Credit Colony GUI；--no-open 只启动服务
python main.py gui --colony --no-open --port 8080
```

**职责分开。** 11 条真实模板规则（`refill_treasury`、`charge_spawn`、`assign_harvest_task`、`begin_harvest`、`harvest_once`、`finish_harvest`、`resource_unavailable`、`mark_blocked`、`begin_delivery`、`deposit_credit`、`finish_empty_delivery`）决定是否收付款、改状态和转移库存；`ColonyRuntime` 提供调度、贪心移动、原生 Creep 创建/身份与事务回滚，本身不替代规则的收支判断。Controller 是有 UUID 并被 Base 的 `controller_id` 绑定的真实实体，不是名为 `"Controller"` 的字符串。每 Tick 固定按「Controller 生产 → 分派任务 → 移动 → 现场工作 → 提交」执行；任意步骤失败，整个 Tick 的世界和追踪恢复。持久化保存 UUID、坐标、状态、背包、节点库存、金库与累计账目；测试验证存盘后加载继续与连续运行等价。

`gui --colony` 与旧的 `gui` 是独立页面：中心是可缩放 16×16 真实地图，青色编号点是 Creep、琥珀色节点显示实际库存，点地图或实体索引可在中间检查真实 UUID、坐标、任务、货舱和目标 Controller；右侧是最新在前的真实事件流。Step / +5 / Autoplay / Reset 都调用同一个 `ColonyRuntime.advance()`，没有浏览器端第二套模拟。每个标签页有独立内存世界，刷新或 Reset 恢复新世界；GUI 不存盘，持久化走 CLI/Python API。完整运行方法、逐 Tick 实例、账目核对、设计取舍和已知限制见 **[Credit Colony 指南](docs/credit-colony.md)**。

## 模板世界：先有蓝图，再实例化，最后调用规则

[examples/defense.template.json](examples/defense.template.json) 是可读伪代码整理后的静态**模板**：它声明实体类型、变量、规则和开局树形布局，不包含任何真实世界的 UUID 或运行值。`init` 才把蓝图实例化为 [examples/defense.data.json](examples/defense.data.json) 这样的一份**世界数据**（1 个根、1 个 T4 控制器、1 个 T3 控制器、9 个辖区和 256 个最末级变量容器，共 268 个实体）。

```powershell
# 只做静态校验：不创建世界，不改写模板
python main.py world validate examples/defense.template.json

# 在你自己的临时路径创建新世界；不要为了试命令而覆盖示例数据
$world = Join-Path $env:TEMP "ordiva-readme-world.json"
python main.py world init examples/defense.template.json $world
python main.py world show examples/defense.template.json $world

# 规则不会随时钟自动运行。显式调用才会求值；成功才保存，不变量被拒绝时退出码为 1
python main.py world call examples/defense.template.json $world set_negentropy --param value=true
python main.py world call examples/defense.template.json $world add_credit --param x=100 --trace
python main.py world call examples/defense.template.json $world add_credit --param x=900

# 只推进持久化时钟，不调用任何规则；可查看临时世界当前的值
python main.py world advance examples/defense.template.json $world 1
python main.py world show examples/defense.template.json $world --json
```

这里最重要的三个概念是：**类型定义规则，实例持有身份和值，Runtime 负责检查、执行与提交**。调用 `add_credit(x=100)` 成功，是因为同一调用里 `negentropy` 已打开、余额在范围内；之后 `add_credit(x=900)` 的条件为假，Runtime 返回 `REJECTED`，整个调用不写入，数据文件保持原样。`transfer_credit` 还会演示作用域（source/target）、内部规则调用和两步一起回滚。[模板世界指南](docs/world-engine.md) 逐层解释蓝图格式、三档权限、作用域、事务和 Python API；完整示例见 [examples/defense.template.json](examples/defense.template.json)。最初的需求伪代码原样保存在 [docs/defense-draft.jsonc](docs/defense-draft.jsonc)，仅作来源记录，不是可直接加载的 JSON。

## 交互式世界控制台

![Ordiva 世界控制台：受协议约束的 Tick](docs/screenshots/02-console-tick1-blocked.png)

`gui` 在 `http://127.0.0.1:8080/` 启动一个单页控制台。它不是一套另写的演示逻辑：按钮调用与 CLI 相同的 `Runtime`，界面只是观察和操作它。每个浏览器标签页拥有独立的 `WorldSession`；刷新、切换场景或 Reset 都会回到该场景的初始状态，不做持久化。

画面中的四个 KPI、九格地图、局部检查器和事件流都来自同一份 Runtime 状态：

- **World Clock / EAGER · LAZY**：当前 Tick 与局部执行模式。
- **Energy Reserve**：真实账户余额、本 Tick 实际扣费与 T4 生成量，以及随历史变化的迷你曲线。
- **Defense Protocol**：T3 协议是否仍在持续付费、余额不足后是否失效；失效后的行为由 Runtime 决定，不是界面按钮开关。
- **Rule Evaluations**：实际执行的 T1 次数，以及 applied / rejected 裁定计数。
- **地图与检查器**：九格的值、容量进度、绑定的 T1 与最新裁定。点击格子会明确观察它；普通重绘只读取 `CellPreview`，不会意外提前触发惰性补算。
- **Event Stream**：显示最新 80 条完整追踪记录（最新在前），运行时保留完整轨迹；超长列表在固定高度的面板中滚动。

### 三个可操作的实验

界面顶部的实验页签直接切换场景（并重置世界）。数值是机制示意，不是最终经济平衡。

| 实验 | 操作与结果 |
|---|---|
| **Frozen Growth**（默认） | T3 的绝对防御协议每 Tick 从前置扣费 2 点，T4 的生成器随后补入 1 点。Tick 1 扣费后余额 2，9 条由 T4 任命的 `grow` T1 仍被约束，全部被拒绝；Tick 2 后余额 1，第 3 Tick 无法续费时协议失效。到 Tick 6，余额 5，9 格各累计增长到 4。 |
| **Appointee Exemption** | 同一个世界、同样的扣费与失效，只把 `conflict_policy` 换成待讨论的 `t4_appointee_exempt`。Tick 1 协议仍在生效、仍扣 2 点能量，但 9 条 T4 任命规则全部通过，格子变为 1；到 Tick 6 各格为 6。这个场景只用于对比问题，不是已经采纳的裁定。 |
| **Sleeping Sector** | 切换到 `lazy`。推进 Tick 只更新全局账本与协议，局部规则暂不求值，地图显示 `STALE −n`、Runtime 工作量不增加。点击某格是一次显式观测，只补算那一格错过的 Tick；选中后可按「保持唤醒」把该格加入未来 Tick 的唤醒集，再按「让它休眠」移出。全局时钟仍继续走，其他未观测格子保持陈旧，之后点击它们才按其历史扣费记录补齐。 |

操作条提供 **Step +1 Tick**、**+5 Ticks**、**Reset** 和 **Autoplay**。自动推进每 0.9 秒调用一次单 Tick，达到 Tick 100 会自动暂停，避免页面里无界累积事件；暂停不会暂停已经推进过的世界。唤醒操作与自动播放都只是这个实验台的观察控制，不代表给 T2 增加了自治行为或新的世界机制。

更多实际渲染：[初始世界](docs/screenshots/01-console-home.png) · [协议失效后增长](docs/screenshots/03-console-lapsed-growth.png) · [豁免对照](docs/screenshots/04-console-appointee-exempt.png) · [惰性唤醒](docs/screenshots/06-console-lazy-awake.png) · [430px 窄屏](docs/screenshots/08-console-mobile.png)。

内核仍需通过环境和费用来兑现规则；控制台没有为任何 T1 增加绕过 Runtime 的入口，也没有实现新的资源、生产链或价值规则。

## 这个 MVP 实现了什么

### 空间与规则

- 一个世界恰好包含一个 3×3 大环境，即 9 个同构格子 `0..8`；首版不实现 1×1 的上层结构、跨区、通道或远程操作。
- 普通变量是每格独立的非负整数，有静态 `max` 和 `initial`。容量上限、每 Tick 生成速率、世界总量上限仍是三个独立概念，本 MVP 没有实现通用变量生成或世界容量。
- 场景启动时就确定变量、模块和任命，不存在运行时动态创建变量、删除变量、解绑或替换模块。
- 每个变量最多绑定一个 T1；一个 T1 模块恰好绑定一个变量。没有 T1 的变量正常存在。
- 一个 T1 模块由 `target`、条件和一次 `add`/`set` 操作组成。它的条件与操作数只能读取自己的目标变量，不能枚举或读取别的变量；也不能写入别的变量。
- DSL 只有整数表达式（字面量、目标变量、`+ - *`、一元负号）、比较、`and`/`or`/`not`，没有赋值语句、函数调用、循环或递归。规则是冻结的数据对象，只有 Runtime 能执行规则、操作状态。

### Runtime 的强制边界

- 所有普通变量写入都经过同一条路径：检查非负整数和静态上限，再检查该 Tick 生效的协议约束，最后才提交。计算使用 Tick 开始时的一致快照；同一 Tick 内的模块按绑定顺序观察同一份快照，避免顺序依赖产生连锁放大。
- T1 自己只能修改绑定的变量；T3 的约束通过内核施加，不依赖 T1 自愿遵守。没有 T1 可以绕过 Runtime 直接改字典。
- `0 <= max_decrease` 时要求每 Tick 单变量净减少不超过该值；`0 <= max_increase` 时同理限制净增加；`None` 表示该方向不限制。协议默认两个方向都为 `0`。
- T3 协议作用于辖区内所有普通变量、所有格子，不按格挑人。它不会没收或直接改写普通变量；只裁判本 Tick 的写入。先前的历史值或初始值不因协议生效而自动改变。
- 协议按 Tick 预先扣费，再运行能量生成器。能量账户只允许非负整数余额，费用不足时协议永久失效，且不会透支；失效后本 Tick 的写入不再受它限制。生成器是 T4 授权列表中的唯一增加来源，协议不能从生成器抽走能量。
- 能量是 Runtime 管理的保留名称，不是普通变量。场景不能定义名为 `energy` 的普通变量，T1 的可见变量集合永远不会包含它；普通 `add`/`set` 碰不到能量账户。目前只有账户入账初始值、T4 生成器入账、T3 协议扣费这三条路径，它们是内核提供的固定试验路径，不是可供 DSL 调用的任意 API。
- 宿主计算预算与能量无关：注册模块与绑定时静态检查表达式节点数和深度，执行时还有每 Tick 的规则数预算；它们不会因为账户能量多而增加。

### 两个冲突裁决实验开关

`conflict_policy` 只用于对比一个具体问题，不是对整个 T1–T4 权力模型的定论：

| 值 | 效果 |
|---|---|
| `constraints_bind_writers`（默认） | T4 任命的 T1 也是写入者；T3 的已生效约束照样约束它，包括用于模拟能量自增的普通变量 T1。 |
| `t4_appointee_exempt` | `appointed_by` 为 `T4` 的 T1 不受 T3 协议限制；T3 自己任命的 T1 仍受约束。 |

两种策略都仍受静态上限、单目标限制和整数范围检查约束；实验没有给任何模块任意跳步或直接操作能量账户的权限。这种豁免也不是「T4 每日控制它」或优先级排序。

### 惰性模拟

- 默认 eager：每个 Tick 执行全部 9 个格子的绑定规则，产生追踪事件。
- 开启 `lazy` 后，只有被显式激活的格子才执行局部规则；重新激活同一格不会重放已经算过的 Tick。从未激活的格子保持初始快照。
- `Runtime.activate(cell_id)`、按格读取状态以及 `state_dict()` / `digest()` 都需要该格的当前逻辑状态，因此会按时间顺序重放该格错过的全部 Tick。
- 世界级能量生成器与协议费用仍每个 Tick 推进，因为它们是全局规则；局部环境补算时重放的是该格当时的 T1 规则，并读取已记录的历史协议扣费/生效状态。所以补算期间生效的协议和费用不会因激活时刻不同而改变。
- 补算期间协议是否生效、是否已扣费，一律取历史记录；不因激活时刻不同而改变。

内置 `demo lazy` 的结果（eager / lazy 最终 9 格逻辑状态与 20 Tick 后的值完全相同）：

| 场景 | 实际执行的 T1 绑定次数 |
|---|---:|
| eager，20 Tick | 180 |
| lazy，只在 Tick 11 激活 cell0 | 20（重放 10 Tick，之后正常执行 10 Tick），少 160 次 |
| lazy 中途读取尚未激活的 cell8 | 额外补算该格所有错过的 Tick，不是近似预测 |
| 全部格子都已物化后 | 每个已活格子仍要逐 Tick 演算，没有节省 |

因此当前实现不是快进、检查点或符号化简：长时间不活跃只节省「不被观察的格子」的工作；激活时仍可能 O(错过 Tick 数) 补算。复杂规则的长期补算没有解决，且故意只实现了确定可验证的 T1 局部规则。

## 场景 JSON 速览

这一节描述原有 `run` 的旧场景格式，它仍用于九格实验。完整示例与字段请看 [examples/frozen_growth.json](examples/frozen_growth.json) 和 [examples/defense_exempt.json](examples/defense_exempt.json)。新增的可持久化世界使用另一套模板/数据格式，见上文。顶层结构：

| 字段 | 含义 |
|---|---|
| `name` | 必填的名称。 |
| `description` | 可选说明。 |
| `variables` | `{变量名: {type: "int", max: 非负整数, initial: 非负整数}}`；`max` 必填，`initial` 默认 0。 |
| `modules` | `{模块 id: {target, when, effect}}`；`effect` 为 `{op: "add", amount: 表达式}` 或 `{op: "set", value: 表达式}`。 |
| `appointments` | 列表，每项 `{id?, cell, variable, module, appointed_by?}`；`cell` 为 `0..8`，`appointed_by` 默认 `T4`，可写 `T3` 做对照。 |
| `energy` | `{账户名: 初始余额}`，初始余额必须是非负整数。 |
| `generators` | 列表，每项 `{id, account, amount}`；正数是每个 Tick 增加量，由 T4 授权。 |
| `protocols` | 列表，每项 `{id, account, cost_per_tick, max_increase?, max_decrease?}`；方向限制默认 0，`null` 为不限。 |
| `conflict_policy` | 上面两种策略之一。 |
| `lazy` | 是否惰性执行局部规则，默认 `false`。 |
| `limits` | 可选 `{max_rules_per_tick: 256, max_expr_nodes: 64, max_expr_depth: 16}`，只影响宿主计算预算。 |
| `ticks` | 默认运行的 Tick 数，默认 1；CLI 的 `--ticks` 可覆盖它。 |

表达式是 JSON 数据：整数或布尔字面量；`{"var": "变量名"}`；或 `{"op": "...", "args": [...]}`。`+ - *` 是算术，比较需要两个参数，`and`/`or` 可接收多个布尔参数，`not` 接收一个。变量引用只能指向所属 T1 的 `target`。例如 `max 10`、`initial 0`、`energy.renewal` 初始 3 的配置中：

```json
{
  "name": "minimum matter",
  "variables": {"matter": {"max": 10, "initial": 0}},
  "modules": {
    "grow_matter": {
      "target": "matter",
      "when": {"op": "<", "args": [{"var": "matter"}, 5]},
      "effect": {"op": "add", "amount": 1}
    }
  },
  "appointments": [{"cell": 0, "variable": "matter", "module": "grow_matter"}],
  "energy": {"renewal": 3},
  "generators": [{"id": "sun", "account": "renewal", "amount": 1}],
  "protocols": [{"id": "freeze", "account": "renewal", "cost_per_tick": 2}],
  "ticks": 5
}
```

`demo defense` 的数值（能量初始 3、每 Tick 生成 1、协议每 Tick 费用 2、每格一个能量自增模块）只用于展示机制：默认策略下协议第 3 Tick 失效后，能量自增才开始；豁免策略下自增从一开始就可能发生。它们不是最终经济平衡数值。

## 代码结构

源码按职责分成 **世界内核**与**交互控制台**两个子包，依赖方向只有 `console → core`；命令行和根目录入口只负责解析参数与启动。模板引擎是内核中的独立模块，不依赖控制台：

```text
ordiva/
├── main.py                     # 从源码直接运行：python main.py ...
├── pyproject.toml / uv.lock    # 打包元数据与锁定依赖
├── README.md / CHANGELOG.md / TODO.md / LICENSE
├── examples/                   # 可运行的内置 JSON 场景
├── docs/world-engine.md        # 模板世界的运行方法、权限语义与 Python API
├── docs/credit-colony.md       # Credit Colony 的运行、经济核算、边界与接口
├── docs/screenshots/           # README 引用的实际界面截图
├── tests/                      # 标准库 unittest，按被测职责命名
└── src/ordiva/
    ├── __init__.py             # 包级公共导出：Runtime、Scenario 等
    ├── cli.py                  # run / demo / gui 命令及文本/JSON 展示
    ├── world_cli.py            # world validate / init / show / call / advance
    ├── sim/                    # Credit Colony：模板数据、殖民运行时、CLI、独立 GUI
    │   ├── template.py         # 模板世界上的 11 条信用经济规则
    │   ├── runtime.py          # 实体身份/守卫、固定 Tick 阶段、移动、存档
    │   ├── cli.py              # colony 新世界/续跑/存档/输出
    │   ├── gui.py              # 独立的 NiceGUI 世界视图
    │   └── assets/colony.css   # 随包分发的殖民地样式
    ├── core/                   # 世界模型与实验；不依赖 NiceGUI
    │   ├── __init__.py         # 内核公共导出
    │   ├── template.py         # 静态模板解析、服务端类型校验、规范摘要
    │   ├── world.py            # 模板实例化、WorldRuntime、事务持久化
    │   ├── dsl.py              # DSL 节点、静态校验、受限求值、T1Module
    │   ├── scenario.py         # 场景 dataclass、JSON 解码与形状校验
    │   ├── kernel.py           # Runtime、规则执行、账本、惰性重放、事件
    │   ├── presets.py          # 内置示意场景
    │   ├── experiments.py      # 防御、豁免对照与惰性实验报告
    │   └── errors.py           # DSL、场景、任命、预算错误
    └── console/                # 交互控制台
        ├── __init__.py         # 仅导出无界面依赖的会话对象
        ├── session.py          # WorldSession、事件文案、非激活预览
        ├── app.py              # NiceGUI 页面、组件、图表、启动函数
        └── assets/console.css  # 随包分发的响应式样式
```

- **`core` 不认识界面**：规则、能量、协议、惰性环境都能独立于 NiceGUI 被 CLI 和测试直接调用；实验与预置场景也集中在这里，不在页面代码里另写规则。
- **`console` 只做会话与展示**：`session.py` 负责每标签页的实验状态和观察动作，不导入 NiceGUI；`app.py` 才导入 NiceGUI，并从同包的 `assets/` 读取样式。顶层 `ordiva` 与 `ordiva.console.session` 都不需要加载 GUI 依赖。
- **稳定入口留在外层**：`ordiva/__init__.py` 继续导出 `Runtime`、`build_runtime`、`Scenario` 等公共对象；脚本入口仍是 `ordiva.cli:main`。内核实现位于 `ordiva.core.*`，界面实现位于 `ordiva.console.*`。
- **测试与实现对应**：`tests/test_console_session.py` 和 `tests/test_console_app.py` 分别覆盖会话语义与渲染回归，其余测试分别覆盖 DSL、场景、Runtime、惰性与 CLI。运行方式不变，详见下方。

运行测试（已在当前环境通过 136 项，包含原有九格与模板世界回归，以及 16 项殖民运行时和 10 项殖民界面/CLI 测试）：

```powershell
python -m unittest discover -s tests -t . -v
# 或使用已同步的本地环境
.\.venv\Scripts\python.exe -m unittest discover -s tests -t . -v
```

## 边界与未实现

参见 [TODO.md](TODO.md) 的待讨论问题。当前明确**没有**实现：T2 自主智能体/插件/卡牌能力、跨格或远程操作、运行时动态任命与撤权、普通防御与绝对防御的完整区分、战斗、通用变量类型系统与动态创建、结构化物品与使用/交换/战略价值、基础价值账本与转换/拆解/多阶段生产链的耗散审计、世界总量上限、经济推导出的防御成本、删除依赖关系、通用惰性增量调度。模板世界目前只支持受约束的 `int` / `bool` 变量和显式规则调用，也没有把能量账户接入它；规则必须显式调用，`world advance` 不自动触发规则。当前「能量」也只是原有实验内核的单一受控整数账户。Credit Colony 是另一层可运行的单资源 MVP：它使用模板规则和原生运行时的明确分工，有真实持久化的实体、位置与库存，但只有一种 Credit、一个固定辖区、一个 Controller/Base 和四资源点；没有地形碰撞、A* 寻路、战斗、多资源生产链或通用价值系统。不要把这些内核或示意数值的简化当成那些设计问题的答案。

版本记录见 [CHANGELOG.md](CHANGELOG.md)。
