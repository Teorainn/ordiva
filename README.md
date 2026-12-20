# Ordiva · Credit Colony

一个**确定性的、可观察的微型经济模拟**：16 × 16 地图上有 1 个 Controller、1 个 Base、4 个有限库存的资源点和至多 4 个 Creep。Controller 自己决定何时出生 Creep；Creep 自己移动到资源点、采矿、运回基地入库，然后再次领任务。

项目现在只有这一套产品：一个核心规则引擎（`core/`）、一个 Credit Colony 模组（`sim/`）和两个入口（命令行／网页）。旧九格实验、场景格式和另一套控制台均已删除。

![Credit Colony GUI：第 15 个 Tick，三个 Creep 正在返回基地](docs/screenshot.png)

上图是真实运行后的界面：第 15 Tick，总 Credit 102（初始发行 126，出生烧毁 24），Controller 余额 0，三个 Creep 各背 6 Credit 正返回 Base，18 次批次采集已经发生但尚未入库。

## 1. 快速运行

需要 **Python 3.14+**。仓库推荐 [uv](https://docs.astral.sh/uv/)，已有锁文件。

```powershell
# 在仓库根目录：按锁文件准备 .venv
uv sync --locked

# 启动网页，然后打开终端里显示的地址（默认 http://127.0.0.1:8080）
.\.venv\Scripts\python.exe main.py gui

# 或者让 uv 代跑
uv run python main.py gui
```

Linux/macOS 把 `.\.venv\Scripts\python.exe` 换成 `.venv/bin/python` 即可。没有 uv 时可自己建 Python 3.14 虚拟环境，再执行 `pip install -e .`。

常用选项：

```powershell
python main.py gui --port 8090 --no-open   # 指定端口，不自动打开浏览器
python main.py gui --host 0.0.0.0           # 允许局域网访问（谨慎使用）
python main.py --help                      # 只显示 colony 和 gui 两个命令
```

### 命令行玩法

```powershell
# 新世界推进 25 个 Tick；--trace 打印本次事件（最新在前）
python main.py colony --ticks 25 --trace

# 默认推进 30 个 Tick，只打印世界状态
python main.py colony

# 推进 25 Tick 后保存，再恢复继续 11 Tick
python main.py colony --ticks 25 --save .\colony.json
python main.py colony --load .\colony.json --ticks 11 --trace

# --load 但不带 --ticks：只读检查，不推进也不改写文件
python main.py colony --load .\colony.json

# 给程序用的 JSON：{"snapshot": ..., "events": ...}
python main.py colony --ticks 15 --json
```

这里的 `python` 指虚拟环境里的解释器。命令行与 GUI 共用同一个 `ColonyRuntime`。GUI 的世界只活在当前页面会话里，刷新或 Reset 会开新世界；要跨进程续跑，请用 `--save` / `--load` 或 Python API `colony.save(path)` / `load_colony(path)`。

### 测试

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -t .
```

共 52 项：Credit Colony 行为 16、呈现与 CLI 10、通用模板规则引擎 26。测试不需要浏览器，也不访问网络。

## 2. 世界到底在模拟什么

地图坐标原点在左上，x 向右、y 向下。初始发行 **126 Credit**：

| 账户／位置 | 初始数量 | 说明 |
|---|---:|---|
| Controller 国库 | 24 | 用于支付出生费用的流动资金 |
| Base 金库 | 0 | 已送达的储蓄；Controller 缺钱时可被划走 8 用于出生 |
| 4 个 Resource Node | 30 + 24 + 18 + 30 = 102 | 未开采的自然储量；位置 `(3,3) (12,3) (12,12) (3,12)` |
| Creep 货舱 | 0 | 每个 Creep 容量 6，初始库存 0 |

Base 固定在 `(8,8)`。Controller 是一个**有真实 UUID 的持久实体**，并不直接等于基地账户。它拥有自己的国库、Creep 数量、上限；每条 Creep 也保存独立 UUID、姓名、所属 Controller、位置、状态、货舱和任务。

### 经济规则

- **出生费用为 8 Credit，并且真的被销毁（burned）**：Controller 付得起且未达 4 个 Creep 时，国库 −8、`creep_count` +1、`burned` +8；只有扣费成功后才真正插入新 Creep。初始 24 够连续出生 3 个。
- **国库不足但 Base 里有钱**：同一次出生命令中，先把 Base 的 8 划给 Controller，再支付出生费。这不是额外发行，只是内部转账。
- **出生落点**：从 Base 周围向外按固定螺旋顺序找第一个未被 Creep 占据的合法格子。没有合法落点或扣费失败时，整次出生（含之前的转账）回滚，不扣款、不留半成品实体。
- **采矿**：同一 Tick 的采集阶段里，站在有库存节点上的 Creep 每 Tick 采 1 Credit：节点库存 −1，自己货舱 +1，`harvested_total` +1。这不会创造新 Credit。
- **交付**：装到 6 就回基地；如果节点先采空也回去。抵达 Base 后把整舱一次性转入 Base：货舱清零，Base 库存增加，`delivered_total` 增加，并记录实际转移量。空舱到达只回到 idle，不增加 Base 余额。
- **失败恢复**：到达时若节点已不足 1，Creep 标记 blocked；调度器可在之后为它重新分配仍有库存的节点。目前没有 Creep 死亡或销毁机制。

可以用每天记账的直觉理解三个流量指标：`harvested_total` 记录累计从节点搬到 Creep 的量，`delivered_total` 记录累计从 Creep 搬进 Base 的量，两者是历史流量；真正还能使用的余额是 Controller + Base + Creep 货舱 + 节点未开采量。`issued_credit = global_credit + burned`，初始发行恒为 126。尚未采出的矿不算可用余额。

### 状态机与调度

状态码：`0 idle`、`1 moving_to_resource`、`2 harvesting`、`3 returning`、`4 delivering`、`5 blocked`。

一个 Tick 内部固定按下面顺序执行（`src/ordiva/sim/runtime.py` 的 `_step_once`）：

1. **Controller 阶段**：每个 Controller 尝试出资并出生一个 Creep（每 Tick 至多一次出生调用）。
2. **分配阶段**：为 idle/blocked 的 Creep 选择自己名下库存最多、序号最小的有矿节点（并列取序号小者），交给 DSL 规则写状态与目标。
3. **移动阶段**：移动中或返回中的 Creep 向目标走一格。若 x、y 都未对齐，先缩小绝对差更大的轴；差值相等或只剩一个轴未对齐时走 x 轴（水平优先）。坐标越界或路线失效会由规则标记 blocked。
4. **工作阶段**：到站的 Creep 开始采矿、采一批、必要时转为返回；回到基地的 Creep 入库并回到 idle。

这些阶段完成后 `tick += 1`，再提交该 Tick 的视野状态和事件。`advance(N)` 只是连续执行 N 次单 Tick；`advance(1)` 是原子提交单位。单 Tick 过程中发生异常会恢复 Tick、实体和解释器轨迹，事件也不会泄漏到已提交的历史。

## 3. 规则与宿主程序的分工

这是项目最值得看的一点：**模拟不是一长串 `if creep.state == ...` 全写在 Python 里**。Credit Colony 的世界定义是一份模板（由 `src/ordiva/sim/template.py` 生成），其中有 5 类实体、类型/上下界/初值以及 11 条 JSON 规则（`refill_treasury`、`charge_spawn`、`assign_harvest_task`、`begin_harvest`、`harvest_once`、`finish_harvest`、`resource_unavailable`、`mark_blocked`、`begin_delivery`、`deposit_credit`、`finish_empty_delivery`）。

| 层 | 负责 | 不负责 |
|---|---|---|
| 通用规则核心 `src/ordiva/core/` | 解释声明式模板和表达式；物化带 UUID 的实体；检查作用域、类型、上下界、调用权限；执行规则并记录轨迹；保存/恢复世界数据 | 不知道什么是采矿、基地、出生费用或 Creep 任务 |
| Credit Colony 模组 `src/ordiva/sim/` | 定义具体世界、规则和数值；提供宿主调度、移动、落点选择、充值/出生的事务以及只读 snapshot | 不在 GUI 里复制一套模拟逻辑 |
| 入口 `src/ordiva/cli.py`／`sim/gui.py` | CLI 格式化；NiceGUI 展示与按钮事件；调用 `advance`、`save`、`load`、`snapshot`／`events` | 不自行修改余额、库存、坐标或状态 |

具体地：

- **规则负责经济与状态语义**：是否分配、何时采矿、采多少、何时返回、转入哪个账户、扣多少钱、加多少计数，全都写在模板的 `when`／`effects` 中，并由核心解释器验证后执行。
- **少量宿主原语负责规则做不到的物理动作**：按固定顺序排程；找空闲落点并插入空 Creep；逐格移动坐标；只读序列化。宿主会在调用规则后读取真实结果来记事件，但不会因为“觉得该加钱”而直接加钱；出生则必须在规则扣费成功后才插入。
- **权限边界**：Controller 只能命令自己名下的 Creep、读取自己管理的 Base；普通 Creep 的 id 不能冒充 Controller。规则调用传入内部绑定好的作用域；没有从 CLI/GUI 接收任意 tier 或任意 Python 的入口。核心还支持通用的模板规则，但目前玩家能做的世界操作只有推进、保存、读取和创建初始世界，没有任意改写 DSL 的编辑器。

为什么保留通用核心而不是完全压成几十行固定脚本？因为模板验证、作用域绑定、越界检查、回滚、确定性序列化已经由 26 个核心测试保障；删掉它会把整个项目变成只能演示一条脚本的硬编码动画，也会丢掉“宿主权限与规则权限分离”这个真正有价值的实验。这次简化只删产品层里重复和过时的东西，没有重写稳定内核。

## 4. 确定性、持久化与界面

- **确定性**：相同初始世界、相同调用顺序得到相同状态和 UUID。实体布局与 Creep UUID 用 `uuid5` 从名称和序号派生；同一 Tick 按实体名排序处理；不依赖墙钟、随机数或并发调度。
- **持久化**：世界数据记录模板标识与摘要、Tick、每个实体的 UUID、类型、父子/Controller 关系、全部变量。恢复时重新加载当前模板并严格校验结构、身份、类型和摘要，再继续原 Tick 的推进；不是只保存几个 KPI 数字。解释器 trace 与 GUI 事件日志是内存中的可观察记录，不随存档保存，加载后的 GUI 只展示之后的新事件。
- **网页只读映射**：浏览器里每个地图格、检查器卡片和事件行都由 `ColonyRuntime.snapshot()`／`events()` 的结果生成。点击实体只是切换检查目标；Step/+5/Autoplay/Reset 按钮提出世界操作请求。`snapshot()` 返回深拷贝，界面不能反向改动实体。
- **Autoplay** 是 GUI 每 0.8 秒调用一次 `advance(1)` 的定时器，到 Tick 200 自动暂停；暂停不会改世界。为了观察方便，地图有 5 档缩放，可点击格子或右侧索引检查。窄屏会改成单列布局。

## 5. 仓库地图与阅读顺序

```text
main.py                    源码目录启动器（等价于已安装的 ordiva 命令）
pyproject.toml / uv.lock   声明 Python 3.14 + NiceGUI，并锁定依赖
src/ordiva/
├─ cli.py                  仅 colony、gui 两个子命令
├─ core/
│  ├─ template.py          模板 JSON → 带类型、静态检查和摘要的 Template
│  ├─ world.py             模板 → 实体和持久化 WorldData；解释规则与事务
│  └─ errors.py            少数公开错误类型
└─ sim/
   ├─ template.py          生成 Credit Colony 模板（规则就是数据）
   ├─ runtime.py           ColonyRuntime：调度、原语、回滚、快照、自动保存
   ├─ gui.py               NiceGUI 页面，只读快照 + 调用 Runtime
   └─ assets/colony.css    控制台样式，无外部图片/字体/CDN 依赖
tests/
├─ test_colony_runtime.py 出生、采矿、运输、守恒、回滚、持久化续跑
├─ test_colony_interface.py CLI 与呈现函数
├─ test_world_template.py  通用模板校验与摘要回归
├─ test_world_runtime.py   通用解释器、作用域、事务、持久化回归
└─ fixtures/               后两项测试使用的通用模板样例（不是另一个可运行入口）
docs/screenshot.png        真实浏览器第 15 Tick 截图
```

第一次读建议按“**从表现往回追**”：

1. `main.py` → `src/ordiva/cli.py::_run_colony`：看清两个入口及一次命令行运行发生了什么。
2. `src/ordiva/sim/runtime.py::ColonyRuntime._step_once`、`_phase_*`、`_try_spawn`、`advance`：先掌握 Tick、状态机和事务边界。
3. `src/ordiva/sim/template.py`：打开 `colony_template_dict()`，对照上面的经济规则读 `when`/`effects`，理解为什么“加钱/扣钱”发生在规则里。
4. 需要深挖调用安全或恢复校验时再看 `src/ordiva/core/world.py` 的 `WorldRuntime.invoke`、`initialize_world`、`load_world_data`；`core/template.py` 负责模板解析。
5. 最后看 `tests/test_colony_runtime.py` 和 `sim/gui.py`。测试中的 `create_colony().advance(15)` 能作为最小的 Python 实验入口：

```python
from ordiva.sim import create_colony, load_colony

colony = create_colony("My Colony")
print(colony.advance(15))            # 15
state = colony.snapshot()            # 纯数据快照
print(state["economy"])              # 全局量、发行、烧毁、采出、送达
print(colony.events(3))              # 最近三条事件（最新在前）
colony.save("colony.json")           # 保存后可用 load_colony("colony.json") 续跑
```

## 6. 当前边界

这是一个可运行的单进程 MVP 实验台，不是完整游戏或分布式服务：只有 Credit 一种资源；16 × 16 地图固定；无战争、多玩家、网络协议、寻路障碍、Creep 死亡、动态撤销、复杂生产链、通用变量类型或自主 AI。Controller 的决策规则目前是模板中固定的 11 条与确定性的库存优先策略；要实验新经济规则，改 `sim/template.py` 并补行为测试，而不是往 GUI 里写逻辑。
