# 变更记录

本文件记录 `llm/deepseek` 分支的交付变化。包版本以 `pyproject.toml` 为准；`Unreleased` 表示尚未创建对应发布标签的改动。发布说明另存于 [docs/RELEASE_NOTES.md](docs/RELEASE_NOTES.md)。

## Unreleased

### Fixed

- 按 [代码审计](docs/code-audit.md) A01–A12 修复生产、击毁、地面交接、库存和攻入结算的原子性与边界。
- 世界写入在锁内校验纪元；tick 和自动推进共用单一提交点；请求回执与去重日志持久化，重置或导入失败时保留原世界和席位。
- 私有事件、隐藏时钟与模型凭据不再泄漏到普通投影或导出；模型缓存、连接状态、URL 和 T1 局部写按席位/世界隔离。
- 版本校验同时接受正文 `world_id` / `world_epoch`；发布烟测按新契约推进世界并校验成功回执，修复审计后旧烟测的 HTTP 428 和过期回执落盘检查问题。

### Added

- 增加根目录 [AGENTS.md](AGENTS.md)、本变更记录和 [TODO.md](TODO.md)，作为跨窗口开工与交付入口。
- 增加 GitHub Actions：Ubuntu/Windows 锁文件测试、Windows 完整打包与冻结包烟测、匹配标签的 GitHub Release 发布。
- 增加工作流契约回归测试，并忽略与清理测试产生的审计存档。
- 将 [项目任务书](docs/specification.md) 升至 v1.4.0，同步现行结算、恢复、模型缓存、投影、写入版本与 CI 交付约定。
- 对照上游 `llm/chatgpt` 的流程加固 Actions：测试 runner 固定为 Ubuntu 24.04 / Windows 2025，标签触发限定数字版本，标签版本校验不经脚本内插值。

### Verification

- 审计回归：`python -m unittest discover -s tests -t . -q`，93 tests OK（详见代码审计第 6 节）。
- 2026-12-23 本地完整构建成功；`verify_release.py` 对冻结包返回 `ok: true`（7 tick、钱包 2、core 150、自检 7/7）。工作流仅本地静态校验，远端 Actions 运行结果在推送后记录。

## 0.2.0-alpha.2 — 2026-12-21

- 修复教程刷新后自动折叠，以及右侧检视栏在轮询和操作后丢失滚动位置的问题。
- 发布 Windows x64 独立 ZIP、Python wheel、sdist 与 SHA-256 清单；规则版本和玩法路径不变。

## 0.2.0-alpha.1 — 2026-12-21

- 基于 prompt v1.2 的首个可分发项目构建，包含本机图形 Host、规则引擎、模型与档案界面。
