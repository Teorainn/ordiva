# Ordiva v0.2.0-alpha.2 · 炉心与回响

日期：2026-12-21

这是 Ordiva 项目 **v0.2.0-alpha.2** 的发布说明。项目版本独立于任务书 `ordiva-prompt-v1.2.md` 的 prompt 版本与规则版本 v1.2。

紧随任务书的第一版项目构建是 **v0.2.0-alpha.1**（界面修补前的上一版）。当前 **v0.2.0-alpha.2** 沿用同一实现路径，在 alpha.1 的基础上包含教程展开状态与右侧检视栏滚动位置的修复，不更换规则或玩法。

## 下载选哪一个

| 资产 | 适合谁 | 怎么用 |
|---|---|---|
| `Ordiva-v0.2.0-alpha.2-win-x64.zip` | 只想试玩的 Windows 用户 | 完整解压后双击 `Ordiva.exe`；不需要安装 Python |
| `ordiva-0.2.0a2-py3-none-any.whl` | 已有 Python 3.14+ 的开发者 | 安装 wheel 后运行 `ordiva gui --host 127.0.0.1` |
| `ordiva-0.2.0a2.tar.gz` | 想从源码审计或构建的人 | 解压后按仓库 README / 打包脚本重建 |
| `SHA256SUMS.txt` | 所有下载者 | 核对下载文件是否完整、未被替换 |
| `RELEASE_NOTES.md` | 发布页读者 | 本说明 |

## 独立应用的默认行为

- 双击 `Ordiva.exe` 等价于启动本机图形 Host：只监听 `127.0.0.1`，默认端口 `8787`，并打开系统默认浏览器。因此本机演练不会主动开放局域网端口。
- 存档默认放在 `%LOCALAPPDATA%\Ordiva\worlds`，不依赖当前工作目录，也不写进解压后的程序目录；设置 `ORDIVA_DATA_DIR` 可覆盖位置。需要指定位置时亦可运行 `Ordiva.exe gui --data-dir D:\OrdivaRuns\demo`。
- 程序支持原有显式参数：`--version`、`--help`、`gui`、`colony`。完整界面、规则、模型、档案导入导出与内置自检均随应用打包，没有另起一套网页或规则实现。
- 图形 Host、默认教程和孤立世界自检可离线运行。真实模型仅在 Host 主动配置 OpenAI 兼容端点、模型并授权后才会联网；API Key 只在当前 Host 进程内存中，不写入存档、导出或归档。本次发布验证未调用真实外部模型。

## 验证摘要

- 全仓单元测试通过（含 v1.2 经济循环、权限投影、HTTP 会话、存档与打包钩子回归）。
- 从独立于仓库的工作目录启动最终冻结应用：`/api/health`、`/world`、静态 JS/CSS、带会话令牌的 `POST /api/tick`、`POST /api/selftest` 通过；推进到 tick 7 后采集员钱包 2、核心地面 150，内置自检 7/7。
- 默认数据目录验证：清空指向的测试 `LOCALAPPDATA` 后启动，自动在 `Ordiva\worlds` 创建存档，外部工作目录没有写入。
- 从最终 ZIP 解压到干净目录再次启动验证，并对 `SHA256SUMS.txt` 做实际哈希校验。
- 界面交互专项回归：在真实无头 Edge 中验证教程不会因轮询、动作回执、地图或侧栏点击、工具栏推进而自动折叠；右侧检视栏经鼠标滚轮向下滚动后，在轮询刷新、卡片切换与动作执行后保持滚动位置，底部操作仍可点击。
- 应用版本元数据为 `0.2.0-alpha.2`；Windows x64 文件属性含产品名与 Ordiva 图标，`Ordiva.exe --version` 输出 `Ordiva 0.2.0-alpha.2`。

## 已知边界

- Windows 包为 x64 未签名便携构建；没有代码签名证书。Windows SmartScreen 可能显示未识别发布者的提示，请先校验 SHA-256。应用不要求管理员权限；若用户主动监听非回环地址，Windows 防火墙可能询问网络访问。
- 独立应用体积主要来自 Python/NiceGUI/WebView 依赖（解压约 64 MiB，ZIP 更小）。请完整解压，不要把单个 EXE 与 `_internal` 分离。
- wheel 需要 Python 3.14+；Windows 独立包不需要另装 Python。旧 `colony` 命令为兼容保留，不是 v1.2 图形玩法的入口。
- 真实模型连通性取决于用户自己的端点、模型与授权；离线发布验证只保证未配置时如实报告、明确授权后才会发请求，不宣称某个外部模型可用。
