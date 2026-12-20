# 模板世界指南：蓝图、实例与 Runtime

这份文档对应新增的 `world` 命令和 `ordiva.core.template` / `ordiva.core.world`。它是一套独立于九格 GUI 实验的实验性运行时：**先把规则写成静态蓝图，再实例化一个持有真实身份和值的世界，最后由 Runtime 按调用求值并持久化。** 目前只有 CLI 和 Python API，没有专门的 GUI，也没有接入原来的 `WorldSession`。

## 先建立三层模型

| 层 | 示例 | 里面有什么 | 何时变化 |
|---|---|---|---|
| 模板 Template | [examples/defense.template.json](../examples/defense.template.json) | 类型、变量原型、规则、布局蓝图；没有 UUID，也没有当前值 | 人工编辑规则时；`validate` 和 `init` 不改它 |
| 世界数据 WorldData | [examples/defense.data.json](../examples/defense.data.json) | 一个具体世界的名称、根 ID、268 个实体、各实体的 UUID/绑定/变量值和 Tick | 只有成功且被保存的调用或 `advance` 才改变 |
| 运行时 WorldRuntime | 每次命令临时创建 | 加载模板与数据、校验绑定、求值、产生本次调用的事件 | 不长期驻留；`world call` 成功时由 CLI 将结果写回数据 |

一张图：

```text
defense.template.json                    world call / Python invoke
        │                                         │
        │ world init                              ▼
        │ 分配 UUID、复制 initial 值      WorldRuntime 检查并求值
        ▼                                         │
世界数据 JSON  ◄────成功才整份保存（原子替换）──────┘
        │
        └── world show：只读检查；world advance：只改 Tick
```

模板和实例不是同一份东西。模板可以初始化出很多个世界，每个世界有自己的名字、实体 UUID、值和 Tick，但共享同一套规则。数据文件记录 `template_id` 和模板摘要 `template_digest`：模板定义字段的内容（连 `description` 也算）一变，摘要就变；纯 JSON 排版空白不算。模板内容变了，旧数据会被拒绝加载。若有意改规则，应初始化一个新世界；`init --force` 会替换目标数据并生成一套新身份，不是迁移旧世界。

原始需求伪代码在 [docs/defense-draft.jsonc](defense-draft.jsonc)，是保留的来源记录；它有注释与非标准 JSON，不能直接交给加载器。实际可运行蓝图是严格 JSON 的 [defense.template.json](../examples/defense.template.json)。

## 读蓝图：类型定义规则，布局决定实例

模板顶层字段是 `format`、`version`、`id`、`name`、`description`、`defaults`、`entity_types`、`root`。解析器拒绝未知字段、错误类型、悬空引用、重复名称、递归规则调用等。`entity_types` 中每个类型可以声明：

- `tier`：正整数的实体层级标记，用于默认外部调用等级；
- `vars`：该类型的变量原型，字段为 `tier`、`type`（`bool` 或 `int`）、必需的 `initial`，以及可选的 `description`。整数可选 `min` / `max`；布尔没有上下界；
- `rules`：规则原型。当前实现**只允许根类型声明规则**；这使调用直接写成规则名，不必写 `type.rule`。`t4v` 是示例根类型，`t3v` 等非根类型只有变量和身份。

`root` 是布局树节点。节点用 `type` 指定实体类型，可带 `name`、`controller`、`children`，或用 `lattice: [行, 列]` 自动生成方格子节点。`controller` 引用的是**类型名**；实例化时，每个被引用的控制器类型只创建一个控制器实体，并把节点上的 `controller` 改指向它的真实 UUID。示例中 `lattice: [16, 16]` 生成 256 个末级 `t3v`，加上 9 个命名的顶层 `t3v`、根、两个控制器，共 268 个实体。`initialize_world` 默认用 `uuid.uuid4()`；测试可注入 `id_factory`。

实例化后，身份和值是 `WorldData` 的一部分：

```text
root (t4v, 名字 test_env)               vars: negentropy, credit
├── t3v test_env/t3_0 → ... → t3v_0..t3v_255  各持 credit
├── ... t3_1 .. t3_8
├── controller:t4 (type t4)           由 controller 引用按需创建
└── controller:t3 (type t3)
```

这不是原来的 `Runtime` 的九格模型：没有格子绑定、能量账户或惰性重放，也没有运行时增删实体、改变类型或换模板的命令。每个实体只持自己类型声明的普通变量。

## 权限看三个不同的数字

不要把 tier 当成一个全局权限等级表。模板里三个位置各管一件事：

1. **实体的 `tier`**：默认情况下，外部调用者的权限取调用实体类型的 tier。CLI 不写 `--actor` / `--caller-tier` 时，actor 是根、权限取根类型 `t4v` 的 4。`--caller-tier` 是工具/测试显式提供的可信外部等级，不是 DSL 能自行获得的权限。
2. **规则的 `tier`**：外部调用要通过 `caller_tier >= rule.tier`，否则是 `authorization denied` 错误。这一检查只在公开入口做。
3. **变量的 `tier`**：某条规则**直接**写这个变量时，必须 `rule.tier >= var.tier`，否则是 `write denied` 错误。例如一条 tier 1 规则不能直接改 `tier: 4` 的 `credit`。

内部调用是另一条路径。`transfer_credit` 自己是 tier 1，效果却是调用 `add_credit`：

```json
["all",
 [{"var": "credit", "scope": "source"}, "add_credit", ["-", "x"]],
 [{"var": "credit", "scope": "target"}, "add_credit", "x"]]
```

每次内部调用都以被调用的 `add_credit`（其规则 tier 为 4）执行，所以它直接写 tier 4 的 `credit` 合法；权限不会“降成调用者的 1”，调用者也没有绕过被调规则的 `when`。这就是示例要表达的授权路径：T1 的转账规则只能经 T4 的加/扣款规则间接改它们保护的变量。内部调用目前要求被调规则恰好有一个参数；它不继承调用者的作用域表，只通过效果目标的 `scope` 选择接收实体。静态检查禁止规则调用形成递归。

### 名字怎么解析

- 参数：`params` 列出名字，调用时每个都必须提供且恰好是 `int` 或 `bool`。表达式里的裸字符串（如 `"x"`）是参数引用，字面量直接写 JSON 数字/布尔。
- 作用域：`scopes` 列出名字；调用时映射为实体 UUID。`{"var": "credit", "scope": "target"}` 显式读/写那个实体；写入效果目标上的 `scope` 同时决定内部调用以谁为接收实体。
- 不带 `scope` 的读取先看当前接收实体（外部调用默认是根，内部调用由效果决定）有没有这个变量，没有再回退到根的变量。`add_credit` 因此既可在根上工作，也可经作用域在某个 `t3v` 上工作。不带 `scope` 的写入也使用这个优先级；不要用名字碰撞制造歧义。

## 一条规则如何运行

看示例里的 `add_credit`：

```json
{
  "tier": 4,
  "scopes": [],
  "params": ["x"],
  "when": ["and",
    [">=", ["+", {"var": "credit"}, "x"], 0],
    ["<", ["+", {"var": "credit"}, "x"], 1000],
    ["or", ["not", [">", "x", 0]], {"var": "negentropy"}]
  ],
  "effects": [[{"var": "credit"}, "+=", "x"]]
}
```

意思是：新余额必须在 `[0, 1000)`；正增量必须有根开关 `negentropy` 为真，扣款（`x <= 0`）不受开关门控。`when` 是一个布尔表达式，省略或写 `[]` 表示恒真。表达式数组首项是运算符：算术 `+ - *`（`-` 也可一元）、比较 `== != < <= > >=`、布尔 `and or not`；没有赋值表达式、函数、循环或任意 Python。布尔与整数是不同类型，比较不把 `true` 当 1；`+=` / `-=` 只作用于整数。

`effects` 是按顺序执行的三元组 `[目标, 操作, 表达式]`。操作可为直接写入 `=`、`+=`、`-=`，也可写另一条规则名；规则名调用将表达式值作为被调规则唯一的参数。示例在列表首项写 `"all"` 明确标出“这些效果同成同败”；当前实现中每次顶层 `invoke` 本来就是原子事务，所以不写 `"all"` 也不会提交一半。

一次调用的事务边界：

1. 绑定外部调用者、规则名、参数、作用域；不存在或越权是**错误**，抛出 `RuleCallError`（CLI 退出码 2）。读/写错类型、类型拒绝等也是错误。
2. 条件为假、被调规则返回假、整数越出 `min`/`max` 是**正常拒绝**：`invoke` 返回 `false`，`last_error` 解释原因（CLI 打印 `REJECTED`，退出码 1）。
3. 无论哪种失败，`invoke` 在开始前保存所有实体的变量快照，失败会恢复全部值且不追加 trace；CLI 不保存文件。只有成功才追加 `write` / `call` / `applied` 事件并整份写入。
4. 保存先写同目录临时文件、`fsync`，再 `os.replace` 到目标，避免崩溃留下半份 JSON。它是单进程的单次调用原子性，不是并发控制或多进程锁。

**时间不会自动驱动规则。** `world call` 不递增 Tick，trace 的 Tick 是调用时时钟的快照；`runtime.advance(n)` / `world advance` 只把持久化时钟加 n，不求值任何规则。调用顺序由操作者决定，因此这不是自动调度器，也没有旧内核的每 Tick 预算/协议扣费。Tick 改变后变量只有你之后显式调用才改变。

## 从命令行运行

以下使用 PowerShell。数据文件用新的 GUID 名，避免碰到你已有的世界；命令中的 `TEMPLATE` 与 `DATA` 都要明确给出。

```powershell
$TEMPLATE = "examples/defense.template.json"
$world = Join-Path $env:TEMP ("ordiva-" + [guid]::NewGuid().ToString("N") + ".json")

# 仅解析和验证模板；只读
python main.py world validate $TEMPLATE

# 把模板物化成新世界；目标已存在会拒绝（除非 --force）
python main.py world init $TEMPLATE $world

# 只读查看名称、Tick、根变量、控制器和 UUID；或浏览完整 JSON
python main.py world show $TEMPLATE $world
python main.py world show $TEMPLATE $world --json

# 默认由根（tier 4）调用。--param 的值按 JSON 解析，故 true 是布尔、100 是整数
python main.py world call $TEMPLATE $world set_negentropy --param value=true
python main.py world call $TEMPLATE $world add_credit --param x=100 --trace

# 余额会是 100 + 900 = 1000，超过上限；返回 REJECTED，退出码 1，文件不变
python main.py world call $TEMPLATE $world add_credit --param x=900
```

`--trace` 仅文本展示。需要给程序处理时加 `--json`：调用结果含 `applied`、`error`、`root`、`trace` 和完整 `data`。`show --entity ID` 查看一个实体的绑定与变量。`call --actor ID` 选择调用实体，`--caller-tier N` 显式给外部权限，`--target ID` 选择根规则的外部接收实体；它们各有不同含义，日常操作通常不需要写。

接着用 `transfer_credit`。先取根 ID 与目标 UUID；PowerShell 会把外部 JSON 解析为对象：

```powershell
$state = python main.py world show $TEMPLATE $world --json | ConvertFrom-Json
$rootId = $state.data.root_id
$target = ($state.data.entities | Where-Object { $_.name -eq "test_env/t3_0/t3v_0" }).id

# 规则自己只要求 tier 1；这里显式模拟低权限调用者。实际授权仍走两个 add_credit
python main.py world call $TEMPLATE $world transfer_credit --param x=30 `
  --scope "source=$rootId" --scope "target=$target" --caller-tier 1 --trace
python main.py world show $TEMPLATE $world --entity $target
```

成功后 trace 有两条 `call`、两条 `write`：同一笔 tier 4 的 `add_credit` 规则先从根的 `credit` 扣 30，再在目标 `t3v` 上加 30；根从 100 变 70，目标从 0 变 30。若先完成第一步而第二步被上限/条件拒绝，整个事务会恢复到调用前的所有值。`--scope` 必须同时提供 source 与 target，缺项或指向不存在的实体是错误而非普通拒绝。

```powershell
# 只把 Tick 从 0 变为 1；所有变量的值不变
python main.py world advance $TEMPLATE $world 1

# 自行清理这个临时世界（若还想看就保留）
Remove-Item -LiteralPath $world
```

命令退出码：0 成功或被接受；1 规则正常拒绝；2 用法错误、模板/数据错误或类型/授权异常。`world init --force` 会新建世界并替换该路径，旧 UUID 与值不保留；`examples/defense.data.json` 是可直接复制一份再试验的示例实例，不要拿它当你的实验草稿。`python main.py world --help` 查看各子命令参数。

## 从 Python 使用

CLI 每次命令都重新加载文件；嵌入程序时也建议只通过公开 API：

```python
from pathlib import Path
from ordiva.core.errors import RuleCallError
from ordiva.core.template import load_template_file
from ordiva.core.world import WorldRuntime, initialize_world, load_runtime

template = load_template_file("examples/defense.template.json")
data = initialize_world(template, name="my experiment")  # 分配真实 UUID 和初始值
runtime = WorldRuntime(template, data)                   # 校验绑定，不写文件

assert runtime.root.vars == {"negentropy": False, "credit": 0}
assert runtime.invoke("set_negentropy", params={"value": True})
assert runtime.invoke("add_credit", params={"x": 100}) is True
assert runtime.root.vars["credit"] == 100

# 条件不满足 -> False，变量和 trace 回滚；检查 last_error
assert runtime.invoke("add_credit", params={"x": 900}) is False
assert "condition" in runtime.last_error
assert runtime.root.vars["credit"] == 100
assert [event["event"] for event in runtime.trace[-2:]] == ["write", "applied"]

try:
    runtime.invoke("add_credit", params={"x": 1}, caller_tier=1)
except RuleCallError as error:
    print("not authorized:", error)

path = Path("my-world.data.json")  # 换成你自己的路径
runtime.save(path)                 # 显式持久化；invoke 不会自己写文件
again = load_runtime("examples/defense.template.json", path)
assert again.root.vars == runtime.root.vars
```

相关签名位于 `src/ordiva/core/world.py`：`initialize_world(template, *, name, id_factory=None) -> WorldData`；`WorldRuntime(template, data)`；`WorldRuntime.invoke(rule_name, *, params=None, scopes=None, actor_id=None, caller_tier=None, target_id=None) -> bool`；`WorldRuntime.advance(ticks=1) -> int`；`runtime.save(path)`；`load_runtime(template_path, data_path)`。`runtime.trace` 是这次临时 Runner 已提交事件；`runtime.last_error` 说明上一次拒绝或异常。`load_runtime` 或构造器发现数据与模板摘要不一致、绑定/变量损坏时会抛 `WorldDataError`，不要靠忽略错误继续写入。

## 设计边界

- 新运行时目前是独立的实验：原 `run` / `demo` / `gui` 的九格场景仍使用旧 `ordiva.core.kernel.Runtime`，两套状态模型不互相读写，不能拿这份世界数据直接启动 GUI。
- 模板只接受 `int` / `bool`、静态的有限表达式、受限的直接效果和有限的显式调用；没有通用类型/值系统、物品、能量账户、时间推进规则、条件自动调度、基础价值或生产链。机制仍验证优先，不声称这些是已经定案的权限或经济模型。
- 模板中只有根类型能声明规则；非根实例可以读自己的变量、持有作用域引用的变量。当前所有规则都是全局名字，调用者通过 `actor`、`target` 和 `scopes` 定位具体实例。
- 世界数据是普通 JSON，但建议通过 Runtime 修改；手改会绕过事务和 trace，仍需满足绑定与值校验。CLI 成功返回后已经保存；在 Python 里成功调用只改内存里的 `runtime.data`，直到你显式 `runtime.save(...)`。
