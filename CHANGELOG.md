# 更新记录

## 未发布

### 新增

- 新增可运行的 **Credit Colony**（`ordiva.sim`）：16×16 世界中的真实 Controller、Base、四个 Resource Node 与运行时创建的 Creep；每条规则保留为模板数据，运行时负责固定 Tick 阶段、移动、身份/归属守卫、原子回滚和存档恢复。Controller 用 Base 的资金支付 8 Credit 创建 Creep；Creep 实际采集节点库存、携带 6 容量背包、返航交付。完整运行说明、经济守恒核对与边界见 [docs/credit-colony.md](docs/credit-colony.md)。
- 新增 `ordiva colony` 命令行：新世界默认推进 30 Tick，可指定 `--ticks`、`--save`、`--load` 续跑、`--trace` 查看本次真实事件、`--json` 输出快照/事件。新增独立 `ordiva gui --colony` 页面：真实 16×16 地图、缩放、Creep/节点/Controller 检查器、实体索引、真实事件流及 Step/+5/Autoplay/Reset；每个标签页独立内存世界，刷新或 Reset 回到新世界。
- 新增 `tests/test_colony_runtime.py` 与 `tests/test_colony_interface.py`，覆盖真实出生与拒绝、坏身份拒绝、失败整 Tick/出生命令回滚、回滚不泄漏拨款事件、采收/返航/交付的逐笔余额与账本、状态机、恢复、UUID/位置/库存存读一致、确定性、CLI 与页面渲染；全量标准库 unittest 现为 136 项通过。另以真实 Edge 浏览器脚本完成桌面/窄屏、点击、缩放、自动推进暂停、Reset、+5 和错误监听验收，并保存实际 Tick 15 截图 [docs/screenshots/09-credit-colony-tick15.png](docs/screenshots/09-credit-colony-tick15.png)。
- 模板世界加固：布局实体类型不能同时作为控制器类型；WorldRuntime 可声明有限的原生扩展实体类型，并核对持久化数据仍符合模板布局的实体、父子关系、Controller 归属与无环；普通模板世界仍拒绝布局外的记录。为上述校验补充回归测试。
- 新增模板世界引擎：严格 JSON 的静态模板描述实体类型、受约束的整数/布尔变量、数据式规则和布局；`initialize_world` 将蓝图物化为独立 UUID 和初始值的持久化世界数据，模板摘要把实例绑定到其规则版本。
- 新增 `WorldRuntime`：外部调用权限、规则直接写入权限、有限表达式、作用域和内部规则调用；每次调用统一以全实体快照回滚，成功才追加追踪并原子保存。规则只能显式调用，`advance` 只移动 Tick，不自动求值。
- 新增 `world validate` / `init` / `show` / `call` / `advance` 命令行入口，可初始化、只读检查、调用规则并保存结果，以及独立推进持久化时钟。
- 新增 `frontier-v1` 模板和初始化数据作为示例：268 个实体、`set_negentropy`、`set_credit`、`add_credit`、`transfer_credit`、`spend_credit`，展示铸币门控、跨实体转账的原子性和 T1 规则经 T4 规则写入受保护变量。文档见 [docs/world-engine.md](docs/world-engine.md)。
- 新增模板静态校验、实例化/运行时/事务/CLI 的单元测试；原有九格实验继续使用旧场景格式和独立运行时，GUI 未接入新模板世界。
- 将原先误放在 `examples/defense.json` 的伪代码原样保留为 [docs/defense-draft.jsonc](docs/defense-draft.jsonc)，原九格可运行场景更名为 [examples/frozen_growth.json](examples/frozen_growth.json)，同步其测试与 README 引用。

### 整理

- 源码按职责重组为 `ordiva.core`（世界模型、Runtime、预置与实验）和 `ordiva.console`（会话、NiceGUI 页面与静态样式资源）；两层之间保持单向依赖，顶层公共导出与 CLI 入口不变。
- 移除 `core/core.py` 占位兼容文件；控制台会话改名为 `console/session.py`，页面改名为 `console/app.py`，样式移入 `console/assets/`。
- 测试同步更名为 `test_console_session.py` / `test_console_app.py`，并更新导入路径；README 增补目录树与分层说明。

## 0.1.0 — 2026-12-19

首个可运行实验版本。范围是机制验证，不是完整模拟游戏。

### 新增

- 单辖区 3×3 同构格子与静态整数 T2V 变量模型。
- 数据式 T1 规则 DSL：目标变量、整数表达式、比较与受限布尔组合；静态节点/深度校验和每 Tick 规则预算，禁止函数调用、循环与递归。
- Runtime 的统一写入路径、单 T1 单变量绑定检查、快照求值、上限与非负整数强制、追踪事件和状态摘要。
- 与普通变量分离的能量账户；T4 授权生成器、每 Tick 预先扣费的 T3 统一变化限制协议、余额检查与不可透支的永久失效。
- 两个可选的冲突裁判实验开关：`constraints_bind_writers` 与 `t4_appointee_exempt`。
- 确定性惰性局部环境：按格完整重放、历史费用记录、与 eager 的逻辑状态等价及实际执行次数统计。
- 内置防御协议与惰性实验、JSON 场景格式、两个示例场景，以及 `run` / `demo` 命令行入口。
- 交互式 NiceGUI 世界控制台：`gui` 子命令、每标签页独立的 `WorldSession`、实时 KPI、九格地图与变量检查器、最新 80 条事件流、单步/五步/自动推进/重置、三个可切换实验、惰性格子的显式观测和唤醒集。
- 深色响应式控制台样式、离线内联 SVG 与能量历史曲线；附带桌面各实验状态和 430px 窄屏的实际渲染截图。
- 当时的标准库 `unittest` 自动化测试为 76 项，新增展示状态、事件文案、惰性观察语义与渲染回归测试；另以独立无头浏览器完成 102 项交互与布局断言。未发布分支后续已扩充至 136 项。
