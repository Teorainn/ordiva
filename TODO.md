# Ordiva 待办与交接

> 这是跨窗口的持久交接页。每次开工读它，每次交付先更新它；完成项要有命令、测试或产物证据。当前产品版本为 `0.2.0-alpha.2`，`Unreleased` 的审计修复尚未创建新发布标签。

更新时间：2026-12-24

## 已完成（保留证据）

- [x] A01–A12 审计修复及回归；全仓 93 tests OK，证据见 [代码审计处置记录](docs/code-audit.md#6-修复处置记录--2026-12-23)。
- [x] 新增 [AGENTS.md](AGENTS.md)、[CHANGELOG.md](CHANGELOG.md) 并更新 README，规定换窗口后的阅读、更新和构建清单；[项目任务书](docs/specification.md) 升至 v1.4.0，配套 5 个交接/CI 契约用例。
- [x] 清理被前次提交误纳入版本库的 `ordiva-audit-*`、`tmp6rnuch33` 临时存档，并补充忽略规则。

## 本轮已完成验证

- [x] 2026-12-23 在仓库根运行 `powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\build_release.ps1`：全仓 **93 tests OK**，PyInstaller、wheel、sdist、ZIP 与校验和构建成功，`release/` 为产品版本 `0.2.0-alpha.2`。
- [x] 运行 `.\.venv\Scripts\python.exe .\scripts\verify_release.py`：冻结 Host 可启动，7 tick 后钱包 `[2]`、core `[150]`，内置自检 `7/7`，成功回执确认已随 `current.json` 原子保存，默认 `LOCALAPPDATA` 落盘且 cwd 无写入；`ok: true`。
- [x] `.github/workflows/ci.yml` 的 YAML 解析和 actionlint 本地检查通过；仅 tag 发布作业具有 `contents: write`，第三方 Action 固定完整提交号。没有远端运行凭据或 Actions 实跑结果。
- [x] 本次持久化文档、清理、CI、任务书与烟测修复纳入本地交付提交（查看其内容用 `git show --stat HEAD`）。
- [x] 2026-12-24 对照上游 `llm/chatgpt` 提交 `bd495e81d0f4ee726766afc93f4e8f074c83b7a5` 复核 AGENTS 与构建/发布工作流；本机 `git fetch` 报 `SEC_E_NO_CREDENTIALS`，改用 GitHub API 与原始文件精确 SHA 只读取得。采纳固定 runner 和标签触发收紧，未照搬 Go 多平台实现。
- [x] 2026-12-24 工作流加固后复跑 `actionlint`（1.7.12）、PyYAML、93 项全仓测试、`compileall`、`node --check` 与 `git diff --check`，全部通过。产品源码与上一轮完整 build/verify 时相同；远端 Actions 和发布仍未执行。

## 尚未完成 / 需要后续窗口

- [ ] 推送本分支到 `origin/llm/deepseek`，在 GitHub Actions 实跑 Ubuntu/Windows 测试及 Windows 打包（本地验证不等于远端通过）。
- [ ] 经用户确认发布时，提升项目版本并更新源码、打包元数据、README、RELEASE_NOTES 与 CHANGELOG；仅推匹配版本的新标签，再核对 Release 附件与 SHA-256。
- [ ] 真实外部模型的有效授权、回执、失败恢复与凭据隔离；自动测试只使用模拟响应。
- [ ] 真实浏览器人工交互、最终干净 Windows 用户环境双击验收及两机可信局域网联机；现有自动回归不替代这些验收。
- [ ] 对 A01–A12 改动做独立安全复审；本轮测试是修复方自核，不冒充独立复核。
- [ ] 继续核对任务书第 3.3 节的玩法缺口与待决设计；未获用户确认前不擅自增加规则或兼容承诺。

## 下一窗口第一步

先运行 `git status --short --branch` 和 `git log -3 --oneline`，再读 [AGENTS.md](AGENTS.md)；若要参考上游流程，先 `git fetch origin llm/chatgpt`，确认引用后只读查看，不要带着当前改动直接切分支。
