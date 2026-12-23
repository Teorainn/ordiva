# ORDIVA · 炉心工坊练习

以 [ordiva-prompt-v1.2.md](ordiva-prompt-v1.2.md) 为实现依据的 Ordiva 项目 **v0.2.0-alpha.3**。任务书的 v1.2 是 prompt 版本，规则版本也仍为 v1.2，均不等同于项目版本。玩家在 16 × 10 的局部可见地图上，用 credit 生产可移动单位、为目标生成或组合决策卡，再让同一套规则引擎执行采集、回运、续款和再生产。教程、正式双人对局与空白练习只是不同初始局面，**不是三个硬编码演示**。

![Ordiva v1.2：采集员完成第二轮回运后的真实界面](docs/screenshot.png)

上图来自本机真实 `+1 tick` 推进到 tick 15 的运行存档：采集员在核心处，钱包 2、货舱空，核心地面 193，来源可采 102。界面读数来自服务端权威世界经权限裁剪后的玩家视图，不是前端另存的一套库存。

## 快速启动

需要 Python 3.14+。仓库已有虚拟环境时可直接使用其中解释器；要重建环境，可执行 `uv sync --locked`。

```powershell
# 启动 v1.2 本机 GUI（只监听回环地址，适合本机试玩）
.\.venv\Scripts\python.exe main.py gui --host 127.0.0.1 --port 8787 --no-open

# 打开终端打印的地址（默认场景为教程演练）
# http://127.0.0.1:8787/world
```

`gui` 常用参数：`--port`、`--host`、`--no-open`、`--reload`、`--data-dir`、`--assets-dir`。默认数据保存在 `data/worlds/`；也可像验收时一样用 `--data-dir data\my-run` 另开一份存档。Host 的模型 API Key 仅保存在当前 Host 进程内存，不写入世界、导出或归档。

旧 `colony` 子命令及旧 Credit Colony 测试为兼容保留，**不是 v1.2 界面的主路径**。v1.2 的规则、存档与 HTTP 服务都位于 `src/ordiva/game/`，并由 `main.py gui` 加载。

## 一轮真正可运行的经济

教程初始值为：A 的采集员钱包 8、货舱空；核心地面 100（这是生产账户）；防御专户 0；核心旁初始来源可采 200；Host 模型额度 10。预装综合采集卡的参数为阈值 50、空源也回运、核心维护目标钱包 8。默认赠卡已装载，不占玩家首次理解 DSL、装载和运行的成本。

默认卡每一步都是普通 DSL 规则，不是定时脚本。实际推进结果如下：

| tick | 采集员位置 | 行为 | 钱包 | 货舱 | 核心地面 |
|---:|---|---|---:|---:|---:|
| 0 | (2,4) | 初始构造，准备采集 | 8 | 空 | 100 |
| 1–2 | (2,3) → (2,2) | 向来源移动，每步行动费 1 | 6 | 空 | 100 |
| 3 | (2,2) | 采集 50，付行动费 1 | 5 | 50 credit | 100 |
| 4–6 | (2,3) → (2,4) | 带货运回核心 | 2 | 50 credit | 100 |
| 7 | (2,4) | 向核心地面交付 50，付行动费 1 | 2 | 空 | 150 |
| 8 | (2,4) | 规则 `replenish_wallet` 从核心补 6 到钱包 8，另付行动费 1 | 8 | 空 | 143 |
| 9–14 | 出勤并再次交付 | 第二轮采集、回运、交付 | 2 | 空 | 193 |
| 15 | (2,4) | 完成第二轮，仍在核心待补款 | 2 | 空 | 193 |

第 10 tick 时，仍在观察的来源按 10 tick 的周期发行 2 credit，因此 tick 15 时来源可采为 102（200 − 50 − 50 + 2）；这是来源发行，不是生产点或采集员凭空铸造。Host 模型额度与 credit 分开记账；已装卡继续运行不消耗额度。生产 T2 的投入、行动费与启动钱包也分开列账：默认造价 60、行动费 1、启动资金 8。默认补款不再靠人工点“续款”，且不会把钱包补到 8 以上。

**防御维护费只对已开启的防御收取。** 每个 tick 从对应 T3 的防御专户扣 2；未开启防御的 T3 不扣费、不会因专户为 0 而失能。专户不足时只有防御失效并给出可见原因，T3 与已装 T2 保留并继续行动。教程核心因此不会在第一次交付前被维护费拖垮。

## 三个场景和两张玩家视角

- **教程演练**：单个房间、单个 T3、A 的预装采集员与来源；用于直接推进、观察和换卡。
- **正式双人对局**：A（`owner`）与 B（`rival`）各有独立实体、核心、来源与启动单位；Host 从 DEBUG → 会话与网络生成邀请链接。B 的会话不能使用 A 的 token，也不能进入调试视图。
- **空白练习**：双玩家、无预装单位和已装卡；适合从登记资源、试算配方与组合卡牌开始。

地图、实体、库存、事件与账本数据均从同一个 `WorldEngine` 快照生成。玩家视图按各自可见性裁剪；Host 可在 DEBUG 页明确切换调试视角、导出证据或查看只读诊断。界面中的地面库存、来源可用量以及 T3 的核心地面/防御专户是三个不同的账目，不再混为同一个余额。

## 自然语言、卡牌与执行器

“卡牌与模型”页可先用确定性解析把“有 30 就交回生产点，来源空了时有货也先回来”等目标变成结构化阈值、空源回运和保留额，再由模拟模型或已配置的真实模型生成并装载。**模拟生成不调用外网**；真实模型必须由 Host 配置端点/模型并明确勾选授权，未授权会在发网前被拒绝。新生成的采集卡也由同一个卡牌构造器生成，自动带 `min_wallet` 与核心补款规则。

卡牌包含可读的版本、适用尺度、参数和顺序规则。执行器先验证卡牌结构与权限，再由规则条件决定一次动作；未知字段、错误尺度、越界数值或不足资源都会拒绝且不产生部分副作用。支持的 T2 动作包括采集、移动、回运、交付、续款、核心补款、装载/换卡、转移和攻击等；T3 有本体策略、生产与资源规则。`replenish_wallet` 只能在核心同格执行，花费 1 行动费，从核心地面转入，受库存上限和原子性约束。卡牌库、组合、修订、恢复与版本历史在界面中可查看。

Host 模型额度的生成费与装载费、真实请求授权、同目标缓存、装入多单位的运行规则及账本在卡牌页可见。模型不可用时，离线基础卡、教程和正式对局仍可完整运行。

## 资源、T4 与持久化

- “资源与配方”页支持登记资源、试算配方、制造、再加工和拆解。配方检查投入/产出精确价值、取整边界与额外损耗；行动费和 Host 额度另列账。试算不改世界。
- DEBUG / T4 页提供受审查网关：登记变量/资源/配方、调整合法范围、设置 T4 逐格变量、配置来源周期、归档、重置、导入、导出和运行内置自检。非 Host 不能调用这些写操作。
- 每次推进或写入都会持久化为权威存档；重置先归档旧局，再生成新 `world_id` 与身份；旧页面继续写入会收到冲突，不能误改新世界。支持当前存档重新加载、归档导入与证据导出。
- alpha.3 修复 Windows 独立版读取早期教程档时因已撤销乙区的房外库存而无法启动的问题。仅对缺少 `world_epoch` 的 v1.2 教程档移除不可达的房外库存及变量单元覆盖，保留可达资产并记录清理事件，递增纪元；Host 启动会先把原档另存到 `archives/`，再原子写回修复结果。当前格式、正式/空白档和其他损坏仍明确拒绝，不放宽校验。

## 测试与已验证范围

```powershell
# 新增的 v1.2 经济/投影/防御回归测试
.\.venv\Scripts\python.exe -m unittest tests.test_game_v12 -v

# 全仓测试（v1.2 回归 + 保留的旧引擎/CLI 测试）
.\.venv\Scripts\python.exe -m unittest discover -s tests -t . -v
```

2026-12-21 的本机实跑结果：全仓 **60 tests OK**（56 个原有引擎/CLI/视图测试 + 4 个发布打包回归）；内置 `/api/selftest` 隔离检查 **7/7**（场景/规则版本、身份与导出边界、归属与幂等、模拟模型与真实请求授权、配方与 T4 网关、归档/导入/纪元、磁盘往返）；真实 Edge 无头浏览器点 `+1 tick` 两次共 15 tick 核对到上表数值，控制台/页面/HTTP≥400 错误为 0。随后点击“开始自动”到 tick 18，看到 tick 16 补款、tick 17–18 正常出勤，核心仍为活动状态。真实外部模型调用未纳入本次离线验证；未配置端点时它按设计保持未连接，不伪装成功。

2026-12-23 审计修复后的自动回归见 [代码审计处置记录](docs/code-audit.md#6-修复处置记录--2026-12-23)，当时全仓 93 tests OK。2026-12-24 增加 5 个 Windows 旧教程档兼容迁移用例后，全仓 **98 tests OK**；覆盖仅清理房外遗留、可达资产不变、运行与重新读档幂等、Host 启动先保全再写回、当前档及正式旧档/其他损坏仍拒绝。它不替代真实模型调用、两机联机或人工验收。

2026-12-24 的 alpha.3 完整构建已在本机通过（`scripts/build_release.ps1` 退出码 0，98 tests OK），最终 ZIP 经 `scripts/verify_release.py` 核对 4 个 SHA-256 项，冻结 EXE `--version` 为 `Ordiva 0.2.0-alpha.3`，从独立隔离工作目录启动后 tick 0→7、钱包 `[2]` / 核心 `[150]`、自检 `7/7`，并确认成功回执同次存档。另以最终 EXE 读取合成的 pre-epoch 教程旧档，实际完成 epoch 2 迁移、仅保留可达库存，并确认 `archives/` 备份与迁移前原档字节一致。真实模型、人工浏览器、两机联机、远端 Actions 与发布仍未由本轮验证。

实现说明：`src/ordiva/game/engine.py` 是唯一规则执行器；`dsl.py` 校验表达式与动作；`presets.py` 提供可运行基础卡与生成卡构造器；`llm.py` 负责解析、额度、缓存与授权调用；`service.py`/`server.py` 管理会话、并发写入、自动 tick、归档与导出；`views.py` 生成玩家视图；`web/` 是无额外前端构建步骤的界面。原任务书 (`ordiva-prompt-v1.2.md`) 与设计参考 (`ordiva-design-v1.2.html`) 原样保留。

## 维护、交接与持续集成

换窗口或换模型不等于保留聊天记忆；本仓库用文件交接。开工先读 [AGENTS.md](AGENTS.md)、[项目任务书](docs/specification.md)、本文、[CHANGELOG.md](CHANGELOG.md) 和 [TODO.md](TODO.md)。每次交付按 AGENTS 的清单，在同一个提交同步 CHANGELOG、TODO、必要的 README 更新以及完整构建与验证；未验证事项必须留成 TODO，不能写成已完成。参考 `llm/chatgpt` 前先拉取，再用 `FETCH_HEAD` 只读查看或放到隔离工作树；旧本地分支不能冒充最新上游。

[CI 工作流](.github/workflows/ci.yml) 在 push、PR 与手动触发时对 Ubuntu/Windows 执行锁文件安装、全仓测试、Python 编译检查和前端脚本语法检查；通过后在该次运行的 Windows runner 上用同一个 `scripts/build_release.ps1` 与 `scripts/verify_release.py` 构建并冒烟验证，上传 ZIP、wheel、sdist、校验和与说明 14 天。只有 `v<版本>` 或 `llm/deepseek-v<版本>` 标签与包版本相符，且标签仍指向已验证提交时，才创建 GitHub Release；普通 PR/测试不获得 `contents: write`。第三方 Action 固定完整提交号，发布只消费本次已验证产物。本地或远端 Actions 的实际执行记录都记在 TODO，未执行时保持未勾选。

2026-12-24 对照上游 `llm/chatgpt` 的 [`bd495e8`](https://github.com/Teorainn/ordiva/commit/bd495e81d0f4ee726766afc93f4e8f074c83b7a5)：本机 `git fetch` 因 Windows 凭据错误未成功，改由 GitHub API 和该提交的原始文件只读核对。采用其中的任务书修订规则、固定版本 runner、最小工作流权限、不可变 Action 提交号，以及“标签仍指向本次已验证提交才发布”的边界；Go 多平台构建没有照搬到本分支，本分支仍使用 Python 锁文件与 Windows 打包脚本。

## 可分发的 Release 构建

项目发布版本为 **v0.2.0-alpha.3**；紧随 codex prompt v1.2 的第一个项目版本是 **v0.2.0-alpha.1**（界面修补前），当前 alpha.3 包含界面修补、A01–A12 审计修复及 Windows 旧教程档兼容修复。规则版本仍为 v1.2，既有源码启动方式和游戏路径不变。Windows 独立版采用 PyInstaller 打包为绿色 ZIP；另有标准 Python wheel / sdist。生成物位于 `release/`（不纳入 Git），每次构建从锁文件重建。

```powershell
# 一条命令：同步构建环境 → 全仓测试 → 图标 → 独立 EXE → wheel/sdist → ZIP → SHA-256
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\build_release.ps1

# 没有网络但锁文件依赖已缓存时
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\build_release.ps1 -Offline

# 仅重建独立程序，跳过回归测试
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\build_release.ps1 -SkipTests

# 对最终 ZIP 验哈希，再从解压副本启动冻结 Host 做端到端冒烟
.\.venv\Scripts\python.exe .\scripts\verify_release.py
```

需要在构建机预先装有 `uv`，锁文件会安装 Python 依赖与固定版本 PyInstaller 6.22.3。脚本先验证 `pyproject.toml` 与包内版本一致，再测试、打包，并用冻结 EXE 亲自确认 `--version`；最后计算校验和。工具链入口在 `packaging/entrypoint.py` / `packaging/Ordiva.spec`，图标由纯标准库脚本生成至 `packaging/ordiva.ico`，EXE 文件属性含 0.2.0-alpha.3 产品版本。

构建产物：

- `Ordiva-v0.2.0-alpha.3-win-x64.zip`：**下载后完整解压，双击 `Ordiva.exe`**。无参数时等价于 `gui --host 127.0.0.1`，默认端口 8787，只监听回环地址并自动打开浏览器；显式的 `gui`、`colony`、`--version` 等原有参数照常生效。独立版的默认存档放在 `%LOCALAPPDATA%\Ordiva\worlds`（或 `ORDIVA_DATA_DIR`），与解压目录、当前工作目录和源码版的 `data/worlds/` 分开，升级或移动程序不会丢档。该默认值只影响存档路径，不改变玩法实现。
- `ordiva-0.2.0a3-py3-none-any.whl`：Python 3.14+ 可 `pip install`，提供同样的 `ordiva` 命令。
- `ordiva-0.2.0a3.tar.gz`：源码分发。
- `SHA256SUMS.txt` 与 `RELEASE_NOTES.md`：校验和及发布说明（也可看 [docs/RELEASE_NOTES.md](docs/RELEASE_NOTES.md)）。ZIP 内另带 `README.txt` 快速上手与 `LICENSE`。

`verify_release.py` 只使用标准库：核对 `SHA256SUMS.txt` 后把最终 ZIP 解到一个独立目录，从仓库外的工作目录启动里面的 `Ordiva.exe --version` 与 `gui --host 127.0.0.1 --port <空闲端口> --no-open`；使用隔离的 `LOCALAPPDATA` 验证默认存档目录，通过真实回环 HTTP 读取页面、JS、CSS、bootstrap 与 Host 调试态，按正文版本契约推进 7 tick 后核对采集员钱包 2、核心地面 150，再调用打包进 EXE 的自检 7/7，确认成功回执随世界原子保存，并确认没有写进解压目录。默认放在 `build/release-verify` 的临时现场成功后会删除，加 `--keep` 可保留日志与数据供排查。

独立包是未签名的 Windows x64 构建，首次启动可能遇到 SmartScreen 提示；请先验哈希。真实模型的网络/授权规则与源码版完全一致，仍需用户配置与明确授权，发布验收不包含外部模型调用。`packaging/` 与 `scripts/build_icon.py` 只参与制作分发物，不是游戏运行路径的一部分。

## 验收截图对应关系

`docs/screenshot.png` 是当前实现的真实运行截屏；不是旧 Credit Colony 图。先前用于验证的手工操作脚本和临时目录不属于运行依赖，交付前已清理。要重新核验，启动新 `--data-dir`，在世界总览连续点击“推进 +1”观察 tick 7、8、15 的钱包、货舱、核心地面和来源库存，或在 DEBUG 页查看账本、运行自检。
