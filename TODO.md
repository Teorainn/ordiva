# Ordiva 待办与交接

> 这是跨窗口的持久交接页。每次开工读它，每次交付先更新它；完成项要有命令、测试或产物证据。当前产品版本为 `0.2.0-alpha.3`，本地交付修改、完整构建与冻结包验证已完成；待推送、远端 Actions 与发布。

更新时间：2026-12-24

## 已完成（保留证据）

- [x] 修复 Windows 旧教程档因已撤销乙区遗留的房外库存而启动失败：仅对缺少 `world_epoch` 的 v1.2 `tutorial` 清理不在现存房间的地面库存及变量单元覆盖，保留可达资产，记录 `legacy-tutorial-cleanup` 事件并递增纪元；Host 启动先把原档另存到 `archives/` 再原子写回。当前格式、旧正式/空白档与其他损坏仍拒绝。
- [x] 对用户本机的真实旧教程档做只读内存加载复验：tick 77、甲房单房、可达资产完整，仅移除 `cell:12,2` / `cell:13,4` 孤立信用和乙区两个房外变量覆盖；原文件未改。复制到隔离目录后由 `WorldService` 启动并重载，备份存在、迁移只记录一次且世界往返相等。
- [x] A01–A12 审计修复及回归；证据见 [代码审计处置记录](docs/code-audit.md#6-修复处置记录--2026-12-23)。含交接/CI 契约、事务、纪元、回执、恢复、私有投影、模型缓存与局部写回归。
- [x] [项目任务书](docs/specification.md) 升至 v1.4.1，登记旧教程档有限兼容清理、备份写回与拒绝边界；CHANGELOG、README、RELEASE_NOTES 同步版本 `0.2.0-alpha.3`。
- [x] 源码、包元数据、GUI 标题、CLI、打包文件属性、发布脚本与断言、`uv.lock` 同步为 `0.2.0-alpha.3`（Python 分发名为 `0.2.0a3`）。

## 本轮已完成验证

- [x] 2026-12-24 在仓库根用项目环境运行 `.venv\Scripts\python.exe -m unittest discover -s tests -q`：**98 tests OK**。新增的 `tests/test_windows_legacy_save.py` 含 5 个用例，覆盖清理范围、可达资产、事件/纪元、幂等重载、Host 启动备份写回，以及当前格式/旧正式档/其他损坏仍拒绝。故障注入用例按预期打印异常堆栈但断言通过。
- [x] 真实旧档只读复验与临时副本 `WorldService` 启动/重载成功，未调用真实外部模型。
- [x] 2026-12-24 最终完整构建：`powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\build_release.ps1` 退出码 0；锁环境同步、**98 tests OK**、PyInstaller 6.22.3 打包成功；`release/` 生成 alpha.3 ZIP、`ordiva-0.2.0a3` wheel/sdist、发布说明与 `SHA256SUMS.txt`。本次以 alpha.3 产物为准，没有沿用 alpha.2 产物。
- [x] 2026-12-24 最终 ZIP 的 `.\.venv\Scripts\python.exe .\scripts\verify_release.py` 退出码 0，`ok: true`、4 个校验和通过、EXE 版本 `Ordiva 0.2.0-alpha.3`、服务 `ordiva-v1.2`、规则 `ordiva-rules-v1.2`、tick 0→7、钱包 `[2]` / 核心 `[150]`、内置自检 `7/7`、成功 tick 回执与世界同次保存，且从独立隔离工作目录运行、未写入那里。
- [x] 2026-12-24 最终冻结 EXE 读取合成 pre-epoch 教程旧档的隔离烟测：自动进入 epoch 2，只保留可达库存 `cell:2,2` / `cell:2,4` 与可达变量格，记录一次 `legacy-tutorial-cleanup`，并且 `archives/` 中原档与迁移前字节哈希相同。真实旧档此前只读内存加载和临时副本 `WorldService` 启动复验见上。

## 尚未完成 / 需要后续窗口

- [ ] 推送本分支到 `origin/llm/deepseek`，在 GitHub Actions 实跑 Ubuntu/Windows 测试及 Windows 打包（本地验证不等于远端通过）。
- [ ] 仅在用户明确要求发布时创建匹配标签并核对 Release 附件与 SHA-256；本轮不推送、不打标签。
- [ ] 真实外部模型的有效授权、回执、失败恢复与凭据隔离；自动测试只使用模拟响应。
- [ ] 最终干净 Windows 用户环境双击验收、真实浏览器人工交互与两机可信局域网联机；自动回归与冻结包烟测不替代这些验收。alpha.3 的界面路径未重新做无头 Edge 专项交互。
- [ ] 对 A01–A12 及旧档迁移改动做独立安全复审；本轮测试是修复方自核，不冒充独立复核。
- [ ] 继续核对任务书第 3.3 节的玩法缺口与待决设计；未获用户确认前不擅自增加规则或兼容承诺。

## 下一窗口第一步

先运行 `git status --short --branch` 和 `git log -3 --oneline`，再读 [AGENTS.md](AGENTS.md)、[项目任务书](docs/specification.md) 与本页；核对最终构建/验证证据是否已经写入 CHANGELOG 和本页。若要参考上游流程，先 `git fetch origin llm/chatgpt`，确认引用后只读查看，不要带着当前改动直接切分支。
