# Ordiva 代码审计报告 · DS-2026-12-23-01

| 项目 | 记录 |
| --- | --- |
| 被审版本 | `llm/deepseek` · `c6803cd310deea8472f291fe210b98fc345f9013` · 产品 `0.2.0-alpha.2` |
| 审计人 | DeepSeek Harness 审计 Agent · OpenAI GPT-6.3 Astra（`gpt-6.3-astra`） |
| 接收人 | DeepSeek 开发 Agent · 2026-12-23 |
| 依据 | [任务书 v1.3.0](specification.md)、本分支原始设计与 R01–R60、源码、锁文件和现有测试 |
| 意见 | **暂缓将当前版本认定为生产、战斗与联机闭环通过。** 审计基线为 2 项 P0、5 项 P1、5 项 P2；原始发现保留于下文，修复处置见 §6。 |

## 1 范围、方法与测试证据

核对仓库受控目录、入口、配置、历史设计、发布文档与夹具；重点跟踪浏览器 → HTTP → 服务 → 引擎 → 事件、投影与磁盘的读写顺序。审查卡片、模型授权与缓存、自动推进、归档和发布脚本。旧 `core/`、`sim/` 用于区分兼容边界和测试归属，未逐行复核其全部算法。下文源文件行号均相对本次提交的 `src/ordiva/game/`，`web/app.js` 同理。

**动态证据**：Windows、Python 3.14.6、uv 0.11.31。初次系统解释器缺 NiceGUI、FastAPI，两个测试模块未能导入；其余 46 项单独执行通过。随后使用仓库外临时环境，按锁文件从本机离线缓存同步依赖（`uv sync --offline --locked --no-install-project`），`PYTHONPATH` 指向本仓库 `src`，执行 `python -B -m unittest discover -s tests -t .`：**Ran 60 tests in 1.024s，OK**。46 项是子集，不叠加。

| 测试归属 | 数量 | 证明范围 |
| --- | ---: | --- |
| `test_game_v12` | 4 | 当前教程初态、两轮经济、卡片补款顺序、防御维护；不含生产成功、击毁或手动卸货。 |
| `test_release_packaging` | 4 | 版本、存档路径与冻结入口参数；不运行最终 ZIP。 |
| `test_colony_interface`、`test_colony_runtime` | 10 + 16 | 旧模拟、命令行与界面辅助函数。 |
| `test_world_runtime`、`test_world_template` | 17 + 9 | 旧世界模板、数据与回滚；不是主线事务测试。 |

**证据界限**：以下发现是静态调用链结论，复验项是给修复者的测试设计，不是本次运行记录。没有新增用例、调用真实模型、启动 GUI 或联机、运行内置自检、重打包或验证旧二进制。历史发布记录不计入本轮。`selfcheck.py:97–109,136–164` 检查同席同号与世界 ID 变化，不能证明浏览器会发送请求号、旧写入被拒或跨文件崩溃恢复。

P0 表示正常主流程可出现资产丢失或失败后已提交；P1 表示关键规则、数据隔离或恢复保证不成立；P2 表示接口错配、边界缺陷或误导性反馈。优先级是修复建议，不代表已发生线上事故。

## 2 P0 · 先恢复交易与事件的一致性

### A01　生产和致死攻击在变更状态后抛出异常

**证据**：`engine.py:113–129,1333–1365,1182–1222`。`_event` 首参名为 `kind`。生产和击毁均已通过位置参数给出事件种类，又传入同名关键字 `kind` 表示单位类型。Python 在进入事件函数前即抛出 `TypeError`。此时生产已扣地面款及额度、增加单位和占位；致死攻击已扣费、扣血、清占位，却没有完成击毁事件。

**影响**：`engine.py:2217–2239` 只隔离 `GameError`。`service.py:208–232,426–443` 的手动命令异常分支仍保存世界并返回 `internal-error`；自动线程则停机，内存可能领先磁盘。改掉参数重名只消除本次触发点，不能证明异常回滚。

**复验与关闭**：在隔离空白局用 A 核心 100、额度 10、合法空格、默认采集卡、启动金 8 生产。成功应余 31 和 9，出现一个钱包 8 的单位、一份占位及一笔生产事件，重载一致。另验自动生产和恰好致死的攻击，核对费用、HP、占位与事件。事件或保存失败时不得同时出现失败回执与未说明的已提交资产变化；不得靠重新点击消除错误。

### A02　手动卸货减少货舱却未增加地面，流水与实际相反

**证据**：`engine.py:205–206,537–566,1024–1055`。`g` 与 `_ground_add` 操作同一库存对象。`drop` 先写入新值，随后 `g[resource] = old` 恢复旧地面值，再减货舱；事件却报告 `old + amount`。`pickup/drop` 均未扣 GUI 承诺的行动费（`web/app.js:319–320,542`）。自动 `deliver` 另走 `engine.py:895–949`，所以教程测试可全部通过。

**复验与关闭**：暂停教程，在核心用“地面 ⇄ 随身”拿起 3 credit 再放下 3。地面应为 100 → 97 → 100，货舱 0 → 3 → 0，钱包按每次 1 从 8 降至 6。比对事件、回执、玩家投影与重启余额。再验非 credit、容量不足、刚好触顶、缺费，拒绝时三处账均不变。

## 3 P1 · 联机、恢复与规则边界

### A03　切局只更换世界 ID，旧页面写入未闭合

**证据**：`server.py:57–74,164–173` 仅在查询参数非空时比对世界，且检查与进入服务锁分离。`web/app.js:34–44,78–88,613–630` 对轮询和导出附带世界 ID，普通写入没有。`service.py:93–103,446–451,461–482` 重置和导入会换纪元，但不轮换既有席位凭据。故轮询收到 409 并不能证明上一笔写入未误入新局。

**关闭条件**：同席打开两个隔离测试页，一页切局，另一页保留未提交动作。所有改变世界的请求在提交点确认期望纪元；过期或缺失纪元不得误写，客户端不得自动向新局重放。明确邀请是否跨局有效，复验重置和导入两条路径。

### A04　请求去重不是端到端保证

**证据**：`web/app.js:34–44,537–554,630` 常规动作未生成稳定请求号。`server.py:164–186` 两个入口取号方式不同。`service.py:108–114,198–232` 用世界 ID 和请求号查历史，早于动作分派，未区分玩家及命令内容；旧结果有被错误复用的风险。世界先存、回执后存，二者之间中断后不能承诺恰好一次。超出保留窗口也不能依赖旧回执。

**关闭条件**：按世界和实际席位隔离请求，区分原样重试与同号异义。验证丢回执后重连、跨席位同号、同号不同动作、写档后中断及历史淘汰；只允许原请求取得原结果。无法确定提交状态时先对账，不提示无条件重试。

### A05　读取或会话保存失败可能导致当前档被新教程覆盖

**证据**：`service.py:60–103` 将读档、模式调整、会话保存放在同一宽泛异常处理中。即使世界可读但会话保存失败，也进入坏档路径。复制失败被忽略，随后仍新建教程并写回同一 `current.json`。`engine.py:94–98,755–765,1818–1841` 检查格式、规则版本和活单位重叠，但未全面核验房间、本体、库存及已装规则。不能把“拒绝不兼容版本”等同于“原档必然安全”。

**关闭条件**：只用临时副本，分别模拟版本不符、无效 JSON、会话目录不可写、备份失败和同版结构不一致。原档须可恢复，无法可靠保全时停止覆盖并明确告知 Host；恢复后逐项核对世界 ID、时钟、库存、占位和卡版本。

### A06　普通视图的字段过滤与事件公开范围不一致

**证据**：`views.py:28–38,115–147,187–207` 隐去对方专户和不可见来源余额，但原样收录公开事件。`engine.py:483–494,2195–2203` 公开发行和维护记录含库存、专户前后值与文字摘要；`views.py:141–144` 还返回来源观察者。`hide_tick` 只删少数字段，`scheduled_tick`、`tick_completed` 和消息文字仍可保留时点（`engine.py:2243–2244`）。另有 `engine.py:640–668` 同时提供 `tick` 与固定为假的 `world.tick_readable`；调试投影不是执行权限。

**关闭条件**：双房视野不重合时分别比对两席的事件、账本、来源、导出和普通视图；公开结果与私有明细分离。对隐藏时钟分别验证结构字段、自然语言、历史及 DSL，保持权威时间继续推进。先明确哪些世界信息确属公开，不靠前端遮盖。

### A07　生产范围和攻入条件偏离房间管理约束

**证据**：`service.py:289–294` 核对 T3 所有者，`engine.py:1290–1305` 手选出生格只要求位于某个房间且无障碍和 T2，未与生产者房间比对；自动选格在 `1367–1376` 则限本房。`engine.py:1224–1268,1280–1282` 投放采用 `1 ≤ 曼哈顿距离 ≤ 射程`，排除同格，成功未收攻击方投放费。与原设计“抵达本体、合法投放、支付行动费”不一致。

**关闭条件**：手动和自动生产使用相同管理范围；同房与跨房移动仍连续。用同格、邻格、远程、缺费、已占控制槽和成功拦截对照。若保留射程投放，须先确认设计变更并统一界面、费用和验收；失能不得变更资产归属。

## 4 P2 · 接口、能力与反馈

| 编号 | 证据与影响 | 复验与关闭条件 |
| --- | --- | --- |
| A08 模型连接检查 | `llm.py:143–150,163–175`：`check` 传完整模型列表地址，`_call` 又拼接端点；生成走另一条 URL 组装路径。检查失败不等于生成不可用。 | 用受控服务分别验证基址和完整补全地址，检查只请求一次正确的模型列表路径；区分可达、模型在列、生成成功。真实费用另行授权。 |
| A09 模型缓存与私卡 | `llm.py:206–245,301–310` 缓存键无玩家、端点和能力，命中直接装存量卡；`engine.py:409–429,779–785` 又限制私卡归属。第二位玩家同目标可能命中他人版本后被拒，不能据此推定已读到私卡。 | 两席同目标分别首发、各自复用、切模型来源及换不具采集能力的单位；费用、归属、版本和拒绝原因独立。 |
| A10 局部写主体不匹配 | `service.py:389–391` 传 `unit_id`；`engine.py:1631–1653` 要求 `local_t1@坐标` 形式的主体。常规 `u.1` 不符合，合法本格写也被拒。 | 先定义真实 T1 绑定与授权来源，再测本人合法本格、异格、失效主体、保留时间名、正式 T4 防守和隔离撤防。不能靠放宽所有写权限解决。 |
| A11 教程与默认参数漂移 | `engine.py:1677–1681,1724–1736,1805–1814` 删除乙房等对象但保留乙区库存和障碍。`README.md:3` 的 16×16、`web/app.js:317` 的钱包 18 与当前地图、赠送钱包 8 不符。`service.py:294` 省略启动金取 18，`engine.py:38`、`web/app.js:349,554` 为 8。 | 对照教程新建、重置、重载的完整数据，剔除孤立资产；分别检查直接调用、GUI 与省略参数路径，记录兼容决策。 |
| A12 库存下界检查不完整 | `engine.py:1422–1454` 调整范围只比较最大库存，最大值合法不能证明较小余额满足新下界。`1024–1041` 拿取只查够不够，未校验扣后地面下界。 | 用多个不同余额、正下界、零库存和缺省库存测试；明确零与未建桶语义。范围修改不得遗留非法存量，交易前后均满足同一定义。 |

## 5 交接与复审

1. **先处理 A01、A02**。保留隔离档的前后对账证据；对主线补失败回滚与重启断言，不把旧 `WorldRuntime` 的测试移作证明。
2. **再处理 A03–A07**。先确认纪元、请求、恢复和可见性契约，再做双端验收。涉及玩法选择的项目单独向用户确认，不以现有缺陷作为设计理由。
3. **最后复核 A08–A12 与发版路径**。每项登记修复提交、回归用例、实际结果、残余风险和复核者。完整测试、GUI、真实模型、两机局域网及最终分发包分别出具证据；缺条件的项目保持未验。

本报告是该提交的审计快照，不是漏洞利用验证、全量设计验收或修复证明。后续关闭记录应保留原始编号与证据基线。

## 6 修复处置记录 · 2026-12-23

处置基线仍为上述 `c6803cd`。以下修复及首版处置记录由 `07136e5` 先行纳入本地历史，随后持久化工作流、任务书 v1.4.0、发行烟测修正与本文更新一并纳入交付提交；**均未经过独立复核**，不改写原始审计结论。新增回归集中在 [tests/test_audit_regressions.py](../tests/test_audit_regressions.py)，使用真实引擎与服务，仅在故障注入点替换保存/事件边界。

| 编号 | 工作树处置 | 自动回归证据与边界 |
| --- | --- | --- |
| A01 | `_event` 的事件种类与单位类型字段分开；公共交易统一由原子边界回滚，预拦截成功用 `committed` 明确表达；服务只保留一个提交点，`advance_tick(persist=False)` 供 tick 命令和自动线程与回执同次保存，直接引擎调用仍默认保存。 | `test_a01_default_production_debits_once_and_never_double_charges`、`test_a01_failed_event_or_save_rolls_back_every_asset`、`test_a07_event_failure_rolls_back_lethal_damage_and_fee`、`test_tick_command_has_a_single_commit_point`、`test_auto_tick_failure_rolls_back_world_and_cache_epoch_together`。覆盖费用、事件、占位、HP 与重载一致性。 |
| A02 | `drop` 不再用旧地面值覆盖入库；每次 ground 交接扣 `TRANSFER_FEE` 并记账，失败整笔回滚。 | `test_a02_ground_handoff_debits_three_then_refunds_three_with_events`、`test_a02_noncredit_and_missing_fee_are_atomic`。覆盖 100→97→100、货舱 0→3→0、钱包 8→6 与拒绝时不变。 |
| A03 | 所有改变世界的 HTTP 写入口在服务锁内要求所依据的 `world_id` 和 `world_epoch`，字段可在版本头、查询或 JSON 正文提供；重置/导入同时轮换两席凭据和纪元；页面为写入发送版本，并在重置/导入成功后仅采用响应中新会话，不向新局重放旧动作。 | `test_a03_reset_and_import_invalidate_old_page_epoch_and_tokens`、`test_a03_version_guard_accepts_body_epoch_and_rejects_a_stale_one` 与既有服务/HTTP 回归；最终冻结烟测通过版本正文推进 7 tick。范围是自动测试和静态接口核对；未在两台真实浏览器或两机 LAN 上验收。 |
| A04 | 回执按世界、席位和请求号隔离并核对命令指纹；成功回执随世界原子保存，另以追加且带哈希链的日志记录失败尝试；前端以会话存储稳定请求号，传输失败只对同号重试。 | `test_a04_request_id_is_scoped_by_seat_replayed_without_dispatch_and_conflict_rejected`、`test_a04_unsaved_or_failed_receipt_does_not_become_a_false_success`。覆盖跨席同号、同号异义、重启回执与保存失败；最终冻结烟测确认成功回执存在于 `current.json.command_receipts`。未宣称所有外部故障均能自动对账。 |
| A05 | 读档失败不再被宽泛异常吞掉后重建教程；重置/导入在备份、保存、会话写入失败时恢复旧内存、世界 ID、纪元、凭据和原档字节；加载增加结构、时间、卡片与库存等完整性校验。 | `test_a05_bad_version_bad_json_and_failed_session_preserve_the_old_world`、`test_a05_backup_failure_never_reaches_world_replace` 与加载完整性回归。使用临时目录，不操作真实存档。 |
| A06 | 敏感发行、维护、政策、攻防等事件改为私有并按席投影；来源只显示本人观察关系；隐藏时钟同时移除结构字段、历史事件、文字时点、卡内时点与来源相对日程，权威时钟继续推进。 | `test_a06_public_event_never_carries_a_private_ledger_view`、`test_a06_hidden_clock_removes_structural_and_prose_ticks_but_world_advances`、`test_a06_export_and_source_observer_are_scoped`、`test_hidden_tick_view_removes_chinese_clock_prose_and_source_schedules`。未执行真实 GUI 视觉走查。 |
| A07 | 手动与自动生产复用同一 T3 房间约束；攻入要求与 T3 同格、恰成一次成功才扣费用，失败与已付费预拦截区分提交语义。 | `test_a07_invasion_requires_the_core_cell_and_charges_only_on_success`、`test_a07_failed_invasion_and_paid_interception_keep_distinct_commit_semantics` 与生产/自动生产回归。 |
| A08 | 兼容 OpenAI 基址或完整补全地址，模型列表与补全路径只拼接一次；状态区分端点可达、模型在列与真实生成已成功，连通性测试不再冒充生成验证。 | `test_a08_client_accepts_v1_base_and_does_not_double_the_chat_path`、`test_a08_failed_load_rolls_back_generation_charge_cache_and_card`。使用受控本地服务，未调用真实模型、未产生真实费用。 |
| A09 | 模型缓存键纳入席位、端点、模型及能力/目标与卡版本；命中后仍校验装入单位权限和实际装载能力。 | `test_a09_model_cache_is_scoped_to_seat_endpoint_model_and_capability`，覆盖双席首发/复用、换来源和不可装载单位。 |
| A10 | 局部 T1 写绑定到存活 T2 主体、所有者、当前坐标与席位凭据，使用真实局部变量；时间变量只读，正式 T4 防守仍拒绝普通写入。 | `test_a10_local_write_is_bound_to_live_unit_seat_and_credentials`、`test_a10_tick_is_readonly_and_normal_t4_defenses_still_block`。 |
| A11 | 教程新建/重置/重载清理孤立库存和障碍；直接调用、服务省略参数与 GUI 统一默认钱包 8；文档地图尺寸校正为引擎实际的 16 × 10。 | `test_a11_default_start_wallet_is_eight_everywhere` 与教程/重载一致性回归。历史 `ordiva-prompt-v1.2.md` 与旧 `sim/` 保留为历史/兼容边界，未冒充主线。 |
| A12 | 范围修改对全部实际与缺省库存桶校验；交易和费用扣减前后使用同一下界/上界定义，非法存量拒绝整笔写入。 | `test_a12_limits_are_checked_for_all_holders_and_rejected_writes_roll_back`、`test_a12_bounds_setter_rejects_stale_stock_and_uses_exclusive_upper_bound`。 |

**本轮执行记录（2026-12-23）**：在 Windows、项目 `.venv` 中运行 `python -B -m unittest discover -s tests -t . -q`，结果 **Ran 93 tests, OK**。另运行 `powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\build_release.ps1`，退出码 0，生成产品版本 `0.2.0-alpha.2` 的 PyInstaller Windows 包、wheel、sdist、ZIP 和校验和；运行 `.\.venv\Scripts\python.exe .\scripts\verify_release.py`，结果 `ok: true`、7 tick 钱包 `[2]`/core `[150]`、内置自检 `7/7`、成功回执与世界同次保存。CI workflow 经 actionlint 和 YAML 解析静态校验，Actions 尚未实跑。两个预期失败注入会在标准错误输出异常堆栈，但测试断言通过。该记录证明自动回归和本地冻结包烟测，不替代独立安全复审、真实模型费用验证、人工浏览器/两机联机或干净机验收。
