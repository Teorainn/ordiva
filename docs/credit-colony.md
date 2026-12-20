# Credit Colony：从决策到交付的可运行殖民世界

**Credit Colony 是一个真实推进的 16×16 微型殖民模拟**，不是把一张示意图做得像游戏。每个 Tick，Controller 读取自己的真实实体和余额，决定是否花 8 Credit 生产 Creep；Creep 使用唯一 UUID、坐标、背包和状态机走到资源点、采集、返航，把携带的 Credit 交付给 Base。地图、KPI、检查器和事件流都读取同一份世界数据。

![Credit Colony 在真实浏览器中推进到 Tick 15](screenshots/09-credit-colony-tick15.png)

上图是实际 NiceGUI 页面：15 次点击 `Step +1 Tick` 后，前三个 Creep 已经采完第一批并带着各 6 Credit 返航。图不是独立的前端演示；截图的每一个数字都来自当时的服务器端世界。

## 运行

在仓库根目录，以下命令中的 `python` 请指向 Python 3.14；如果它尚未指向本仓库的虚拟环境，把 `python` 换成 `.venv\Scripts\python.exe`。

```powershell
# 新世界直接运行 30 Tick，打印摘要与本次产生的事件（最新在前）
python main.py colony --ticks 30 --trace

# 运行 20 Tick 后原子写盘
python main.py colony --ticks 20 --save .\colony.json

# 读取同一份世界并继续 20 Tick；不加 --ticks 只查看，不推进
python main.py colony --load .\colony.json --ticks 20 --trace

# 机器可读输出：完整 snapshot 和 events
python main.py colony --ticks 5 --json

# 启动 Credit Colony 的独立交互页面；不加 --no-open 会自动打开浏览器
python main.py gui --colony --no-open --port 8080
```

`gui --colony` 是独立页面，不与原九格实验共享场景或状态。每个浏览器标签页有自己的内存世界；刷新、Reset 都恢复默认新世界。CLI 的 `save` / `load` 是持久化演示的入口；GUI 当前不提供保存按钮。

### 默认世界实际会发生什么

初始总量是 **126 Credit**：Controller 金库已有 24，Base 金库为 0，四个资源点分别储存 30、24、18、30。`issued = global + burned`，所以最初 `126 = 126 + 0`。这些只是可运行的初始数值，不是已经定稿的经济公理。

| Tick | 可核对的实际结果 |
|---:|---|
| 0 | 16×16 地图，1 个 Controller、1 个 Base、4 个 Resource Node、0 个 Creep。Controller 金库有可支配的 24 Credit，但时间尚未推进，所以还没有生产请求。 |
| 1 | Controller 付 8 Credit，烧掉并真实创建 `creep-001`：拥有新 UUID、出生格、库存 0。该 Tick 它已向资源点移动一格。 |
| 2–3 | 金库继续各付 8 Credit，先生产另外两个 Creep。到 Tick 3，Controller 金库为 0、存活 3/4，burned 为 24。 |
| 15 | `issued 126 = global 102 + burned 24`；三个 Creep 都已采到满仓 6 并在返航，`harvested 18`，但此时还没有到达 Base，所以 `delivered 0`、Base 金库仍为 0。 |
| 23 | 第一个 Creep 抵达 Base，把 6 Credit 交给 Base 并由 Creep 库存扣除。`delivered 6`、`cargo 12`，Base 金库 6。 |
| 24 | 第二个 Creep 也完成交付：`delivered 12`、`cargo 6`、Base 金库 12。Controller 此时仍未直接获得这笔钱。 |
| 25 | Base 已有足够余额；本次 Tick 在决策阶段先向 Controller 金库转入 8，随后 Controller 花掉它生产第四个 Creep，最后第三个 Creep 又交付 6。结果是 `issued 126 = global 94 + burned 32`、`harvested 18`、`delivered 18`、Base 金库 10、Controller 金库 0、存活 4/4。钱从 Base 流向 Controller，再由 spawn 真正销毁，不是新铸币。 |
| 30 | 经济结果保持为 `issued 126 = global 94 + burned 32`、`harvested 18`、`delivered 18`、Base 10、Controller 0、4/4。前三个 Creep 已开始下一轮任务，第四个也已投入工作。 |

实际命令行在 Tick 30 会输出上面的摘要。再用 `--load .\colony.json --ticks 10` 继续，得到 Tick 40：`issued 126 = global 94 + burned 32`、`harvested 42`、`delivered 18`，资源点 4 的库存已降到 6，Creep UUID 与前 30 Tick 的输出一致。可运行 `tests/test_colony_runtime.py` 观察更细的逐笔守恒断言。

## 实体、关系与身份

| 数据实体 / 结构 | 职责与关系 |
|---|---|
| 根 `colony` | 地图尺寸、spawn 成本、采集批量、Creep 上限与累计统计。它不是另一个会做决策的 Controller。 |
| `controller` | 真实持久化的控制实体。拥有独立 UUID 和金库；通过 Base 的 `controller_id` 与它管理的 Base 建立关系，通过每个 Creep / Resource Node 的 `controller_id` 认领辖区。数值得自世界数据，不是画面标签。 |
| `base` | 真实据点实体，位于 `(8,8)`，有独立 UUID 与 Credit 金库。被同一 Controller 管理，也是返航目标。 |
| `resource` | 四个有 UUID、名称、坐标、序数与库存的真实资源点。库存属于 Node；采收前不能直接当作某人的余额。 |
| `creep` | 运行时新创建的原生实体：UUID、名称、坐标、Controller 关系、状态、背包、容量、目标、出生 Tick。它不是模板布局里预先摆好的假人。 |
| `position` | 每个可移动实体变量中的 `x,y`，不是独立数据库表；移动只写这两个整数并记录事件。 |
| 任务 | Creep 的 `state,target_node,target_x,target_y` 描述当前目标、工作阶段和目的地，没有另起一套与实体脱节的脚本。 |

Controller、Base、Resource Node 由模板开局树物化；Creep 是运行时为原生动态实体显式声明扩展类型后插入的。身份在存档里继续存在：同一世界续跑不会重新随机编号或重复创建既有 Creep。新 Creep 的序号取现存最大序号加一，UUID 由世界名、实体类别和序号确定性派生；如果派生 UUID 已存在则拒绝而不是覆盖。

### Controller 能做什么，凭什么

`ColonyRuntime.request_spawn(actor_id)` 是宿主侧的显式请求入口。它先检查 `actor_id` 对应的真实实体：

1. 必须存在且 `type == "controller"`；Creep、Base、根、随机字符串都在执行任何规则前被拒绝。
2. 该 Controller 必须确实是这个世界的 Controller，并管理通过 `base.controller_id` 关联的 Base。
3. 正常每个 Tick 的自动生产由调度器用这个已绑定的 Controller 调用同一个 `_try_spawn`，不在前端判断“按钮看起来像 Controller”。
4. Creep 的管理关系也由 `controller_id` 与类型检查验证；未知实体或别家的 Creep 不会成为目标。

这是**游戏世界的身份与能力边界**，不是操作系统或密码学安全边界：能运行任意 Python 的宿主本来就拥有世界对象，`actor_id` 是宿主声称要扮演的实体 ID，不是登录令牌，也不接受一个自封的 tier。Template 的 `actor_id` / `target_id` 校验负责作用域内的权限；Controller 的实体类型与归属校验在原生殖民运行时完成，因为通用 DSL 还没有“任意创建新实体”或通用授权记录语法。当前只有一个 Controller 和一个 Base，没有多 Controller 外交、动态任命或撤销。

## 一个 Tick 到底怎样推进

`colony.advance(N)` 就是连续执行 N 次 `advance(1)`。每一 Tick 内部按下面的固定顺序执行；界面显示的是提交后的 Tick 编号，事件上的 Tick 是被处理的那一轮编号（例如处理 Tick 14 时产生的事件显示在完成后的 Tick 15 页面上）。

1. **快照**：复制整份世界数据并记下轨迹长度，准备回滚。
2. **Controller 决策/生产**：对每个 Controller，先看是否还有名额。`refill_treasury` 是数据规则：若 Base 至少能提供成本且 Controller 金库不足成本，就把恰好 8 Credit 从 Base 转入 Controller，不增发。然后是 `charge_spawn`：Controller 必须付得起且 `creep_count < creep_limit`，规则扣金库、增加编制计数、累计 burned 与 spawned_total。付费成功后才原生插入 Creep 实体。若没名额、没合法出生格、没付成功或插入出错，整个出生命令回滚；连已经完成的 Base→Controller 拨款也退回，并追加不存在的假事件。
3. **分派任务**：调度器给该 Controller 的每个 idle/blocked Creep 提供“当前库存最多的可用资源点；并列取序数小的”。DSL `assign_harvest_task` 检查目标状态与边界，成功后写入状态和节点目标；调度器不直接改 Creep 字典。
4. **移动**：状态为 `moving_to_resource` 或 `returning` 的 Creep 沿贪心最短步向 `target_x,target_y` 走一格；横向优先，同轴差相等时也先走横向。越界的目标会被标成 blocked。出界本身不会写入非法位置。
5. **现场工作**：到点的 Creep 通过规则依次完成可能的转换：在 Node 上 `begin_harvest` 进入采收态，同一 Tick 可以执行一次 `harvest_once`；满仓或节点枯竭后 `finish_harvest` 转向 Base。回 Base 后 `begin_delivery` 进入交付态，`deposit_credit` 原子地增加 Base 金库、减少 Creep 库存并累计 delivered；库存为 0 的空交付则回到 idle。
6. **提交**：所有阶段成功，`tick += 1`，本次事件才被记住。任何未处理异常都会恢复步骤 1 的整份世界和追踪，抛出 `SimulationError`；不会留下收款未扣款、建了实体没付钱或 Tick 前进了但数据没变的半成品。

一次调用推进多个 Tick 时，**每个单独 Tick 是一个事务**；如果第 N 个失败，前面的成功 Tick 仍保留，不会伪造整段回滚。

采集、返航、卸货不是时间线上的假动作：状态为 `harvesting` 时同一 Tick 采 1 Credit，节点同额减少、Creep 库存同额增加；满仓 6 或节点见底后改回程；只有回 Base 才把 Creep 自己的库存转入 Base。`harvested_total` 是累计采收毛量，不重复计算返航；`delivered_total` 是成功卸货总量。二者可相同也可不同，因为可能有在途库存。保存再加载后继续采集也不会把这两个计数器或库存重复记账。

## DSL 与 Runtime 的分工

**尽量让世界规则是数据，而不是在 Python 里写一条大 if/elif。** `src/ordiva/sim/template.py` 是 11 条模板规则的唯一来源，`colony_template()` 只是构造受校验的 `Template`。`WorldRuntime.invoke(...)` 执行有限表达式、检查作用域与边界，并按现有引擎语义记录/提交或回滚。

| 由 DSL 规则表达 | 由受信任 Runtime 提供的原生能力/调度 |
|---|---|
| 从 Base 向 Controller 补足生产成本、余额条件的 spawn 付费与计账 | 决定何时尝试生产、选择合法出生格、插入新的 Creep 实体并分配身份 |
| 判断 Creep 是否可以领取任务、把目标和状态写入它的变量 | 遍历殖民地、选择库存最多的资源点；这是可替换的小型宿主策略 |
| 开始/完成采收、节点不足、标记 blocked、决定满仓或见底返航 | 对目标贪心地移动一格、检查地图边界、为每个 Tick 固定阶段顺序 |
| 到达 Base 进入交付态、把库存转进 Base 并记 delivered、空背包回 idle | 触发规则、读取调用后的值、按顺序生成可观察事件、整 Tick 快照回滚 |

因此经济写入没有一条通过 GUI 或任意 Python 属性赋值绕过统一校验：Credit 的生成路径是模板给定的初始余额；采收的“转移”是 Node→Creep；交付是 Creep→Base；拨款是 Base→Controller；销毁只在付费成功规则中记作 burned。`snapshot()` 是只读视图副本，修改它不会改动世界。

通用模板世界也做了最小但必要的加固：布局实体类型不可同时充当控制器类型；持久化数据要重新核对模板布局的实体、父子关系、Controller 归属及循环关系；原生扩展实体必须显式声明。普通 `world` 世界仍严格拒绝布局外或损坏数据；Credit Colony 只允许预先声明的 `creep` 扩展类型。

### 状态与读数

- `state`：`0 idle`、`1 moving_to_resource`、`2 harvesting`、`3 returning`、`4 delivering`、`5 blocked`。
- `inventory / capacity`：当前携带和容量；默认容量为 6，余额不能为负或超容量。
- `target_node, target_x, target_y`：节点 UUID、目标坐标；快照把内部目标整理成 `current_task = {kind: resource|base, ...}`，只作展示。
- `harvested_total`：累计成功采收量；`delivered_total`：累计成功交付量；`burned`：成功 spawn 销毁量；`spawned_total` 为出生数量。
- `global_credit = Σ Node.credit + Σ Creep.inventory + Base.credit + Controller.credit`；`issued_credit = global_credit + burned`；`burned = spawned_total * spawn_cost`。正常流程还满足 `harvested_total - delivered_total = Σ Creep.inventory`。

## Python 接口

```python
from ordiva.sim import create_colony, load_colony, SimulationError

colony = create_colony("My Colony")       # 或 load_colony("colony.json")
colony.advance(15)                       # 单步 advance(1) 的原子推进
snapshot = colony.snapshot()             # 脱离世界的纯数据；适合查看/画界面
print(snapshot["tick"], snapshot["controller"]["credit"], snapshot["economy"])
print(colony.events(10))                 # 新事件在前；默认 limit=100
colony.save("colony.json")               # 先写临时文件，再原子替换
resumed = load_colony("colony.json")
print(resumed.data.digest())             # 同一份已提交世界数据
```

- `colony.data` 是底层 `WorldData`，`colony.tick/name` 是快捷读取，`colony.last_error` 保存最近一次被拒规则原因。
- `colony.request_spawn(colony.controller.id)` 是显式宿主命令：付得起且有位置时立即创建并返回 `True`；合法身份但不满足条件时返回 `False` 且世界/事件不变；用错身份抛出 `SimulationError`。它不代替 Tick 工作阶段，也不自行推进时钟。
- `colony.save/load_colony` 持久化的是世界数据（UUID、坐标、状态、库存、控制器/Base 金库、累计账目等）；事件流是内存观察历史，重载后不恢复旧事件，但世界继续遵守同一守恒账。连续续跑与等价的连续单次运行在测试中比对数据。

## 交互页面怎么读

- 顶部：Tick、全局 Credit 及其 `issued/burned` 说明、Controller 金库/编制、Base 金库、累计采收与交付。
- 左侧 16×16 地图：青色是 Creep，琥珀色是资源点，菱形是 Base，四周细字是坐标。资源点的库存数字是真实 Node 库存；Creep 圆点是实际坐标和状态颜色。点击格子选中该格真实 Creep > Node > Base 的选取优先级；点击无实体的格子保留该格坐标供检查。
- − / + 改地图格子像素大小（26/30/34/38/42px），地图宽于容器时只有地图区域纵向容器内部横向滚动，窄屏页面本身不撑开。
- 中间检查器显示选中实体的 UUID、类型、数值、位置、状态、目标和 Controller 等；下方索引列可以按实体身份选择，不会选中画面上“看起来像”的同名对象。索引不是独立状态。
- 右侧事件流最新在前，显示最新 60 条真实事件（moved / assign / harvest begin / harvest / return / deliver 等），并显示总 trace 数；页面刷新后事件流从头开始。
- Autoplay 每 0.8 秒调用一次真实 `advance(1)`，到 Tick 200 自动暂停；暂停不推进。`Step +1 Tick`、`+5 Ticks` 都走同一个方法，`Reset` 换回新世界并清除事件与选中项。
- 所有控件回调都在服务器修改真实世界，再整页读取新快照重绘。前端不维护第二套余额、库存、坐标或产量状态。

## 验证与复现

```powershell
# 全量标准库 unittest：136 项通过（原有九格/模板世界回归 + 16 项殖民运行时 + 10 项界面/CLI 呈现）
python -m unittest discover -s tests -t . -v

# 单独运行本次世界的运行时与界面测试
python -m unittest tests.test_colony_runtime tests.test_colony_interface -v
```

- `tests/test_colony_runtime.py` 覆盖模板物化、真实身份、自举、余额不足/满员拒绝、坏身份拒绝、故障回滚、无重复扣费、真实 Node/Creep/Base 数额同步、完整往返搬运、状态机、预算耗尽恢复、库存与守恒、持久化续跑、确定性、日志与事件的一致性等。
- `tests/test_colony_interface.py` 验证 CLI 与页面 HTML 均从真实快照生成、各实体检查器、地图、事件顺序和保存续跑。
- 还以非 CUA 的 Playwright 驱动本机真实 Edge 浏览器打开 `gui --colony`：点击 15 次单步，核对 KPI 从 Tick0 的 126/0/24/0/0/0 变为 Tick15 的 102/24/0/0/18/0；核对 Creep 检查器的 UUID、RETURNING、6/6、`(4,4)`、任务与 Controller；点击实际资源格核对 Node 库存 24 和坐标 `x12 · y3`；验证缩放控件、Autoplay 推进并暂停保持、Reset、+5 Ticks，以及 430px 宽窗口无页面横向溢出。最终 console error 与 page error 均为 0。此浏览器脚本是临时验收工具，不属于运行时依赖。

## 文件与取舍

```text
src/ordiva/sim/
├── __init__.py       # 公共导出：create_colony/load_colony/ColonyRuntime/SimulationError 等
├── template.py       # 纯数据的模板与 11 条规则；不含运行态或界面
├── runtime.py        # 实体原生扩展、固定阶段调度、移动、守卫与事务、存档恢复
├── cli.py            # colony 子命令：新世界/续跑/保存/摘要/JSON/追踪
├── gui.py            # NiceGUI 页面与控件，仅读取快照并调用运行时
└── assets/colony.css # 随包静态样式，无外部 CDN
```

**为什么不用每个对象一个重型 Python 类？** 持久化模型已经是一张有类型的实体表；状态是受范围约束的变量，能由数据规则表达的收支逻辑就留在模板里。把 Creep 状态机、每笔 Credit 转移、条件与上限写进可回滚的通用规则，比重写一套只存在于 Python 内存、存档时又要特殊转换的对象图更容易检查。移动和身份创建目前没有适合的通用 DSL 原语，就明确留在最小 Runtime；没有假装它们也已经是纯数据。

**为什么用 16×16 和四个点？** 足以让肉眼在 GUI 看清起步、分散、采集、满载返航、汇合交付和再投资；又不至于为了截图等待数百 Tick。地图、实体坐标与 UI 的 tile 都由世界数据决定，没有用 CSS 伪造运输过程。

**已知边界（有意保留）：**

- 还没有寻路障碍、地形、Creep 间碰撞/占位或抢占；多个 Creep 可以站在同一格，移动是贪心步进而不是 A*。资源只有一种 Credit，产能和成本是演示数值，没有完整科技树或市场。
- 只有一个 Controller、一个 Base 和固定辖区。没有多基地、战争、网络多人、动态权限、T2 自主智能体、DSL 任意函数/循环、通用创建任意实体的 DSL 原语或通用价值账本。
- 事件历史是当前进程/tab 的观测记录，最多保留最近 1,000 条供 `events()`；不是持久化日志。重载不保留旧事件，GUI 不提供存盘；保存/读取只经 CLI 或 Python API。
- `ColonyRuntime` 的所有者仍需被视为受信任宿主；游戏内实体关系校验不是对抗任意 Python 代码的安全沙箱。
- `core.world` 仍是显式调用规则，殖民运行时自己定义固定阶段节奏；`world advance` 不会据此自动运行。

更一般的模板语义可继续读 [模板世界指南](world-engine.md)；规则冲突等长期问题仍在 [TODO](../TODO.md)，新世界的经济与玩法是下一步可扩展的起点，不是最终游戏设计。
