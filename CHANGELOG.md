# 变更记录

本文件记录 `llm/deepseek` 分支的交付变化。包版本以 `pyproject.toml` 为准；`Unreleased` 表示尚未创建对应发布标签的改动。发布说明另存于 [docs/RELEASE_NOTES.md](docs/RELEASE_NOTES.md)。

## 0.2.0-alpha.3 — 2026-12-24

### Fixed

- 修复 Windows 独立版启动读取早期教程档时，因已撤销乙区遗留的房外库存而报 `地面库存 cell:12,2 位于未定义房间` 的问题。仅针对缺少 `world_epoch` 的 v1.2 教程档清理不可达地面库存及房外变量单元覆盖，保留全部可达资产；清理后递增纪元并记录事件，Host 启动先把原档另存到 `archives/` 再原子写回。当前格式、正式/空白档与其他损坏仍拒绝，不静默重建教程。
- 按 [代码审计](docs/code-audit.md) A01–A12 修复生产、击毁、地面交接、库存和攻入结算的原子性与边界。
- 世界写入在锁内校验纪元；tick 和自动推进共用单一提交点；请求回执与去重日志持久化，重置或导入失败时保留原世界和席位。
- 私有事件、隐藏时钟与模型凭据不再泄漏到普通投影或导出；模型缓存、连接状态、URL 和 T1 局部写按席位/世界隔离。
- 版本校验同时接受正文 `world_id` / `world_epoch`；发布烟测按新契约推进世界并校验成功回执，修复审计后旧烟测的 HTTP 428 和过期回执落盘检查问题。

### Added

- 增加根目录 [AGENTS.md](AGENTS.md)、本变更记录和 [TODO.md](TODO.md)，作为跨窗口开工与交付入口。
- 增加 GitHub Actions：Ubuntu/Windows 锁文件测试、Windows 完整打包与冻结包烟测、匹配标签的 GitHub Release 发布。
- 增加工作流契约回归测试，并忽略与清理测试产生的审计存档。
- 将 [项目任务书](docs/specification.md) 升至 v1.4.1，同步 Windows 旧教程档有限兼容清理与拒绝边界；保留 A01–A12 审计修复后的现行规则。
- 对照上游 `llm/chatgpt` 的流程加固 Actions：测试 runner 固定为 Ubuntu 24.04 / Windows 2025，标签触发限定数字版本，标签版本校验不经脚本内插值。

### Verification

- 2026-12-24 回归：`python -m unittest discover -s tests -t . -q`，98 tests OK；新增 5 个 Windows 旧教程档兼容迁移用例，覆盖清理范围、可达资产、幂等重载、启动备份写回及非法档仍拒绝。
- 2026-12-24 完整构建：`powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\build_release.ps1` 退出码 0；98 tests OK，生成 `Ordiva-v0.2.0-alpha.3-win-x64.zip`、`ordiva-0.2.0a3-py3-none-any.whl`、`ordiva-0.2.0a3.tar.gz`、ZIP/发布说明及 `SHA256SUMS.txt`。
- 2026-12-24 最终 ZIP 验证：`.\.venv\Scripts\python.exe .\scripts\verify_release.py` 退出码 0，核对 4 个校验和；`--version` 为 `Ordiva 0.2.0-alpha.3`，从独立隔离工作目录启动后 `/api/health` tick 0、推进 7 tick 后钱包 `[2]` / 核心 `[150]`、内置自检 `7/7`，且成功回执随世界原子保存。另以最终冻结 EXE 启动合成的 pre-epoch 教程旧档，确认自动清理为 epoch 2、仅保留可达库存、`archives/` 中原档字节哈希不变。此轮未调用真实模型，也未推送或触发远端 Actions/发布。

## 0.2.0-alpha.2 — 2026-12-21

- 修复教程刷新后自动折叠，以及右侧检视栏在轮询和操作后丢失滚动位置的问题。
- 发布 Windows x64 独立 ZIP、Python wheel、sdist 与 SHA-256 清单；规则版本和玩法路径不变。

## 0.2.0-alpha.1 — 2026-12-21

- 基于 codex prompt v1.2 的首个可分发项目构建，包含本机图形 Host、规则引擎、模型与档案界面。
