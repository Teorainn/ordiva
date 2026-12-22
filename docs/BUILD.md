# Ordiva · 构建与验证

给维护者的本地复现说明。桌面玩家只需完整解压对应的 Windows 或 Linux 包，按玩家手册双击启动器。

## 环境

交付验证使用 Linux x86-64、Go 1.26.12、Node 24.22.3、npm 11.19.1、Python Playwright 1.62.0 和系统 Chromium 156。Go 模块声明最低 1.24，依赖锁定在 `go.sum`、`frontend/package-lock.json`。桌面启动需有图形会话和系统默认浏览器。Linux 通过 `xdg-open` 启动，通过 `xmessage` 提示错误。Windows 使用 ShellExecute 和原生消息框。交付包构建额外使用 Pandoc 3.1.11.1 渲染本地文档。

以下命令在源码根目录执行。首次获取依赖需要相应的软件包源或预先填充的缓存。没有模型依赖。

```sh
go mod download
go mod verify
npm ci --prefix frontend --no-audit --no-fund
make build
make test
go test -race -count=1 ./...
```

`make build` 先类型检查并构建客户端，再把生成的页面编入 `out/Ordiva`。使用静态 Linux AMD64 目标，去除本地路径和 VCS 注记。Go 的竞态检测需开发机上可用的 C 工具链。运行时 SQLite 采用纯 Go 驱动。请勿在 Web 构建前直接将 Go 包当成可供玩家使用的成品。

## 多平台构建

脚本要求 Python 3.10+。在上方下载依赖后运行 `python3 scripts/build.py 目标`。桌面打包需要 Pandoc。Make 快捷命令与脚本共享同一实现，构建操作本身不会发布任何内容。

| 目标 | 快捷命令 | 输出与要求 |
| --- | --- | --- |
| `windows` 或 `win` | `make windows` | Windows x64 图形程序 `out/Ordiva.exe` 和 `out/Ordiva-windows-x86_64.zip`，未签名。 |
| `linux` | `make linux` | Linux x86-64 静态程序 `out/Ordiva` 和 `out/Ordiva-linux-x86_64.tar.gz`。 |
| `macos` | `make macos` | macOS ARM64 测试程序 `out/macos/Ordiva` 和 `out/Ordiva-macos-arm64.tar.gz`。未做开发者签名或公证。 |
| `desktop` | `make desktop` | 一次编译前端，交叉构建上述两个桌面包。 |
| `web` | `make web` | 独立静态站点 `out/web/`，含 `ordiva.wasm` 和匹配的 Go 运行时。 |
| `ios` | `make ios` | 需 macOS、完整 Xcode 与 iPhoneOS SDK。生成未签名的 `out/ios/Ordiva.app`，目标为 iOS 16+ arm64 真机。 |
| `all` | `make platforms` | 在装好 Xcode 的 Mac 上依次构建所有目标。Linux 可分别运行 `desktop`、`macos` 和 `web`。 |

桌面包校验清单 `out/SHA256SUMS-desktop` 仅包含本次选择的桌面目标。在 Linux 上进入 `out` 后运行 `sha256sum -c SHA256SUMS-desktop`。Windows 可用 PowerShell 的 `Get-FileHash` 比对 SHA-256。开发时只编译供 Go 嵌入的浏览器界面可用 `make client`。

### Web 与 iOS 的差异

- 本地测试 Web 时，在根目录运行 `python3 -m http.server 3000 --bind 127.0.0.1 --directory out/web`，打开 `http://127.0.0.1:3000/`。远程静态托管需要 HTTPS。直接打开 HTML 文件无法加载 WebAssembly。请为游戏使用独立来源。
- Web 版通过 Web Locks 限制同一来源的并发写入。IndexedDB 按来源保存世界、复现点和回执。换端口、切换浏览器或清除站点数据都会影响可用存档。运行中的世界会在重新进入时补算，单机和推演可用，无法开设局域网。要复验请在构建后运行 `python3 tests/web.py`。
- iOS 脚本将 Go Host 编译成静态库，用 UIKit 和 WKWebView 打开本机回环地址，存档写入应用沙盒。脚本不读取签名身份，不创建 IPA 或上传至商店。真机安装需自行配置有效的 Bundle ID、开发者签名和描述文件。[macOS 运行器](https://github.com/Teorainn/ordiva/actions/runs/50807491519/job/156796851785)曾为早期版本使用 Xcode 完成链接，验证了 Info.plist、arm64 和 iPhoneOS 平台。iOS 请使用提交 `7a7905d` 或更新的构建脚本，旧版在链接后的架构检查会误报。本次新增的语言资源和固定来源尚未在 Xcode 中重新链接，未做签名和真机验证。

## GitHub Actions

入口为 `.github/workflows/ci.yml`。推送任意分支、打开或更新 Pull Request、重新打开 Pull Request 都会自动构建。该文件进入默认分支后，可从 **Actions → Ordiva CI → Run workflow** 选择分支或标签手动构建。手动运行只构建和保存产物。

| Runner | 目标与产物名 | 项目执行的检查 | 正式发布附件 |
| --- | --- | --- | --- |
| `ubuntu-24.04` | `linux-amd64` | `make test` 和解压后启动回归 | `Ordiva-linux-x86_64.tar.gz` |
| `windows-2025` | `windows-amd64` | 启动器单测和解压后启动回归 | `Ordiva-windows-x86_64.zip` |
| `macos-15` | `macos-arm64` | 启动器单测、解压后启动回归、未签名 iPhoneOS 链接检查 | 仅保留 macOS 测试包作为 Actions 产物 |

每个目标独立执行。某个目标失败时，其他目标继续运行。通过检查的包保留 14 天，打开对应运行的 **Artifacts** 即可下载。解开外层 ZIP 后再按本地构建格式使用。下载 PR 产物前请先核实代码来源。

### 发正式版本

1. 在仓库规则中限制 `v*` 标签的创建、更新和删除权限。检查目标提交和工作流改动，确认要发布的代码已推送。
2. 以 `v1.2.3` 为例，在待发布提交上执行 `git tag -a v1.2.3 -m "Ordiva 1.2.3"`，再执行 `git push origin refs/tags/v1.2.3`。请替换成实际版本。仅新建的 `v数字.数字.数字` 标签触发正式发布，移动、删除标签和 `-alpha` 等后缀均不发布。
3. 全部目标成功后，发布任务只下载同一次运行的产物，核对摘要、附件清单和远端标签对应的提交，再用 GitHub CLI 创建正式 Release。发布说明附 SHA-256 和 GitHub 自动生成的变更记录。缺包、空包、同名冲突、标签已移动或已存在同名 Release 时停止，避免覆盖。

构建只读仓库，不持久化检出凭据，不传入仓库 Secrets。Fork PR 使用 `pull_request` 和 GitHub 托管的临时运行器。请勿为 Fork PR 启用写令牌或发送 Secrets。仅发布任务获得 `contents: write`，使用内置令牌，无需个人访问令牌。发布任务不检出仓库，也不执行产物。外部 Actions 固定到完整提交 SHA，升级时核对官方版本和对应提交。

### 调整或复用

- 在 `ci.yml` 的 `matrix.include` 增删目标。每行明确写出 `runner`、`target`、`arch` 和 `paths`。Runner 表示编译机器，目标和架构交给项目处理。每个 `target-arch` 组合必须唯一。修改目标时同步核对 `release.with.assets`。
- 通用的 `build.yml` 检出调用方代码，然后运行调用方的 `.github/actions/build/action.yml`。项目在该组合 Action 中指定工具链、Shell、依赖、编译和测试步骤。环境变量为 `BUILD_TARGET`、`BUILD_ARCH`、`BUILD_PATHS`。例如只需运行一个脚本的项目可将组合 Action 写成下方示例。

```yaml
name: Build project
description: Run the repository build script
runs:
  using: composite
  steps:
    - shell: bash
      run: bash scripts/build.sh "$BUILD_TARGET" "$BUILD_ARCH"
```

- `paths` 使用 `upload-artifact` 的文件、目录或匹配模式，每行一条。没有任何匹配会报错。请将需要保留权限的程序先打成 tar 包。只选择本次要交付的文件，排除存档、凭据、测试导出和日志。
- 可选的 `release.yml` 从 `assets` 逐行读取准确的文件名。每个名称需在所有产物中唯一，可用英文字母、数字、下划线、点和连字符，首字符限字母、数字或下划线。只做构建时删除入口的 `release` 任务即可。
- 其他仓库可复制通用工作流和入口，替换矩阵、项目组合 Action 与发布清单。也可将入口的 `uses` 改成 `OWNER/REPO/.github/workflows/build.yml@完整提交SHA` 和对应的 `release.yml`。调用方仍保留自己的组合 Action。矩阵和发布清单使用受版本控制的配置，避免把 PR 标题等事件内容当命令。

## 验证与分发

已安装 Python Playwright 和 Chromium 时运行下列命令。使用其他 Chromium 可执行文件时设置 `CHROMIUM` 环境变量。所有浏览器回归都使用独立临时数据目录。

```sh
make qa
make package
```

- `make test` 运行 go vet、Go 测试、TypeScript 检查与独立精确算例。Go 测试覆盖图形中心的实际断言、SQLite 持久化、权限投影、重发和长时间恢复。`go test -short ./...` 可略过整日用例和 500 局采运回归。
- `make qa` 另跑教程与策略、窄屏布局、跨房检查、动态变量与权限、实体物流、正式世界、同机双端、个人接口与异地导入、中英文界面的 9 组浏览器测试。个人接口测试仅运行本机合成响应服务，不读取玩家凭据。默认写入 `out/evidence`。可通过 `ORDIVA_EVIDENCE` 指向空白证据目录，`ORDIVA_EXE` 可指定已解压的启动器。自动化使用测试模式跳过桌面唤起，手动双击需要独立留证。
- `tests/gui_lan.py` 默认仅创建回环入口。即使在经授权的测试网络设置 `ORDIVA_PRIVATE_LAN=1` 后运行，脚本仍在同一台电脑上，不能代替两台设备。不要在公网暴露此程序。
- `make package` 生成 `out/Ordiva-linux-x86_64.tar.gz`，只收入启动器、快速开始文本、四份离线文档和许可说明。校验解包后的字节与执行权限。Git 不跟踪二进制、证据、缓存、SQLite、启动凭据和个人存档。
- 旧版独立证据另含 `go-tests.txt`、`race.txt`、`time-trials.txt`、GUI 导出及截图。引擎中心用固定种子 731 重建隔离场景，手动试玩记录和外部验收缺口见验收报告。测试用例中的直接构造状态只服务于隔离断言。
- 界面排版按 Prettier 3.8.1 的单引号、无分号、110 列设置整理，Go 使用 gofmt。格式化工具无需随游戏分发。

## 代码入口

| 文件夹 | 职责 |
|---|---|
| `cmd/ordiva` | 单实例锁、浏览器启动、回环服务、关停和数据目录 |
| `internal/sim` | 状态、地形、视线、意图顺序、事务、时间、卡片、推演及图形测试中心用例 |
| `internal/host` | SQLite 事务和回执、Host 身份、席位、HTTP 与 WebSocket、游戏请求与回执去重 |
| `internal/ui` | 嵌入并提供 Vite 构建产物 |
| `frontend/src` | 场景绘制、地图定位、教程、策略工坊、存档、房间管理、调试和证据导出 |
| `tests` | 独立算例与生产界面回归 |
| `scripts` | 静态文档和发布包生成 |

## 运行边界与维护

应用默认在启动器所在目录建立 `Ordiva-data`，通过目录锁复用运行实例。默认本机端口按数据目录复用，`browser.port` 只记录端口数字，原端口被占用时改用临时端口。指定 `--port` 时不读写该偏好。桌面入口包含本机 Host 的临时授权信息，切勿分享。与普通 LAN 席位分开校验。局域网使用可信私网 HTTP，无法防止同一网络上的窃听。局域网会话和一次性码不跨 Host 重启保留，世界和已结算请求会保留。

开发版 `orbit-3` 使用 `islands-orbit-3.sqlite`。静态网页使用浏览器来源内的 `ordiva.orbit-3` 数据库和同名写锁。旧世界须由相应版本打开，改文件名无法转换地图坐标。

世界与动作回执存储于同一个 SQLite 事务。网络失联期间浏览器在当前标签页保留待核对命令，恢复后复用原请求号。内存中的世界状态只保留最近一段事件，完整事件另存在审计表中。当前原型未实现跨版本迁移、长期审计归档、多 Host 故障转移或远程备份。运行中的世界会累计审计数据，请关注可用磁盘空间。

运行 `python3 tests/gui_i18n.py` 可复验中英文切换、加入页、教程、调试输出、生成与装载、错误提示及语言偏好。客户端用 `src/i18n` 在 React 显示层翻译文本和辅助标签。新增固定文本和引擎消息时请同步更新 `messages.ts`，保留格式参数顺序。选项的提交值、原始 DSL 以及玩家的输入不应翻译。

个人配置仅保存在浏览器端。运行 `python3 tests/gui_provider.py` 可用本机临时 CORS 服务测试实际请求、密文恢复、错误处理、凭据隔离和外部导入。整个脚本只用合成数据，不访问真实模型。详见[玩家手册](PLAY.md#个人接口与异地导入)。

## 复现预发布版

从版本标签 `v0.1.0-alpha.2` 获取源码，按上文准备依赖并运行 `python3 scripts/build.py desktop`。不同工具链或文档渲染器可能改变压缩包字节。下载发布包时请与发布说明列出的 SHA-256 核对。

使用临时目录执行 `python3 tests/desktop.py out/Ordiva`，Windows 下改用 `python tests/desktop.py out/Ordiva.exe`。在装有 Wine 的 Linux 上也可运行 `python3 tests/desktop.py out/Ordiva.exe --wine wine64`。测试会在含中文和空格的目录里启动程序，检查第 6 步交付、退出、重新加载和相同请求去重。该测试使用无界面模式，默认浏览器唤起仍需原生桌面验证。

[历史桌面发布记录](https://github.com/Teorainn/ordiva/actions/runs/50806794634)对应 `v0.1.0-alpha.2`。在该版本的源码中运行 `python3 scripts/release_notes.py v0.1.0-alpha.2` 可在本地检查两个压缩包的清单和程序架构，生成 `out/desktop-notes.md`。实际下载校验以 GitHub 发布页显示的哈希值为准。

本次仅分发 Windows ZIP 和 Linux tar.gz。请勿上传整个 `out/` 目录、Web、iOS、存档、启动凭据或测试导出。
