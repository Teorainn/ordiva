# Ordiva Agent 工作约定

本文件适用于在本仓库工作的所有 Agent。窗口、会话和模型都可能更换，聊天记录不是持久记忆；开工与交付都以仓库里的文件为准，不要假设下一窗口还记得本轮上下文。

## 每次开工

1. 按顺序阅读 [项目任务书](docs/specification.md)、[README](README.md)、[CHANGELOG](CHANGELOG.md)、[TODO](TODO.md)，再看相关实现与测试。任务书是行为依据；CHANGELOG 记录已交付变化，TODO 是未完成事项和交接入口。
2. 检查 `git status --short --branch`、当前分支与最近提交。保留他人的未提交修改；不要让生成物、私有存档、密钥或模型原文进入提交。
3. 需要参考 `llm/chatgpt` 时先拉取，再引用明确提交；本机同名分支可能落后于远端：

   ```sh
   git fetch origin llm/chatgpt
   git rev-parse FETCH_HEAD
   git show FETCH_HEAD:AGENTS.md
   ```

   优先用 `git show FETCH_HEAD:AGENTS.md`、`FETCH_HEAD:docs/specification.md` 或 `FETCH_HEAD:.github/workflows/ci.yml` 只读查看，不覆盖当前改动。确有需要切换时，先保存未提交工作、确认目标引用已更新；切换回来再恢复，并在交付中说明。该分支是 Go/Web 实现和流程参考，不能整段复制为本分支的 Python 规则；如 `git fetch` 因凭据或网络失败，要记录失败，不能用过期本地引用冒充最新上游，可查该仓库对应分支的 GitHub 原始文件并注明所用提交或“最新远端”。

## 修改与验证

- 先复核审计或用户指出的调用链，再做范围明确的修复；规则变化应同时覆盖成功、拒绝、回滚、重载和必要的投影/界面路径。不要只修显示或只修一个入口。
- 测试使用隔离数据目录。不得为通过测试而放宽鉴权、吞掉保存/回滚失败、读取实时私密数据或调用真实外部模型。真实模型、真实双机和冻结包人工验收与自动测试分开记录。
- 任务书行为约定改变时同步维护它：按任务书第 0 章递增整书版本、更新被改小节及上级标题的版本与署名，并在附录 A 登记；未改章节保留原署名与版本。只修改实现说明时不要伪造任务书修订。

## 完工前必须完成的四件事

以下记录与代码修改放在同一个交付提交或同一组待提交修改里；不得只改代码后口头说“下次补”：

1. **CHANGELOG**：在 [CHANGELOG.md](CHANGELOG.md) 的 `Unreleased` 或本次版本下写清用户可见变化、修复和验证边界。准备发布时更新版本、日期和发布说明，不要改写已发布版本的记录。
2. **TODO**：更新 [TODO.md](TODO.md)。勾掉有证据的完成项，补充新发现、未验边界、阻塞原因和下一窗口第一步；不要把未实跑的事项写成已完成。
3. **README**：用户操作、环境、入口、版本、能力或限制变化时同步 [README.md](README.md)，保持它与实际命令和当前版本一致。即使纯内部改动，也要确认 README 中相关说明没有变得错误。
4. **BUILD**：在仓库根执行完整构建并保存结果，不能用语法检查替代构建：

   ```powershell
   powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\build_release.ps1
   .\.venv\Scripts\python.exe .\scripts\verify_release.py
   ```

   第一条包含锁文件环境、全仓测试、PyInstaller、wheel/sdist、ZIP 和校验和；`-SkipTests` 只用于排查，不算完整验收。若外部环境使构建无法完成，要在 TODO 与最终答复中写明具体命令、失败原因、已通过的前置检查以及仍未验证的产物，不能声称 build 成功。

若某一步不适用，在 TODO 和最终答复写“不适用 + 原因”，不能静默省略。发布还需要版本号、标签、环境与人工验收得到用户授权；本地构建成功不等于已获准发布。

## GitHub Actions 与交付

- 修改构建命令、依赖、Python/Node 版本或产物路径时，同步 [CI 工作流](.github/workflows/ci.yml) 和本文；保持本地与 Actions 使用同一锁文件、同一测试入口和同一打包脚本。
- 工作流权限从最小开始；PR/测试不接触发布凭据。外部 Action 固定完整提交号。标签只验证匹配项目版本后发布本次运行的已验证产物，不从未知分支或 PR 取文件。
- 最终交接写明：改动摘要、CHANGELOG/TODO/README 是否更新、实际运行的测试与构建命令、产物位置、失败或未验边界，以及本机 `git fetch` 上游是否成功。不用“应该可以”替代验证结果。
