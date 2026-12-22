# Ordiva

A vibe-coded simulation sandbox exploring abstract, nested structures and emergent behavior through a DSL-governed world.

Ordiva 是一款持续运行的群岛策略游戏。你给采运机组合策略卡，让它们从负熵点带回信用币，再把收入投入生产、运输和防守。每座生产点都有独立库存。即便两间房都归你管理，物资也得由单位实际运到。

**[v0.1.0-alpha.2 预发布版](https://github.com/Teorainn/ordiva/releases/tag/v0.1.0-alpha.2)**，面向 Windows 和 Linux x86-64 图形桌面。单机玩法可离线运行，模型功能使用本地模拟数据。跨设备局域网仍待实测。

[玩家手册](docs/PLAY.md) · [构建与验证](docs/BUILD.md) · [项目决策](docs/DECISIONS.md) · [验收报告](docs/ACCEPTANCE.md) · [更新日志](CHANGELOG.md) · [待办事项](TODO.md)

## 开发分支

本轮改动尚未发布。查看[开发版验收记录](docs/ACCEPTANCE.md)或按[构建说明](docs/BUILD.md)从源码运行。

点击顶部或弹窗右上角的地球图标，可随时在中文和英文之间切换。也可以打开「设置与退出 → 界面语言」。界面中的信用币、词元、芯片分别对应 Credit、Token、Chip。桌面和 iOS 启动器优先复用上次的本机端口，以便重新打开加密配置。启动游戏页面之前的错误提示使用系统语言。语言保存在当前浏览器来源，不改变其他玩家的界面或世界进度。游戏内的确认框和选文件按钮跟随界面语言，打开后的系统文件浏览器使用设备语言。调试预览可切换到原始 JSON，便于核对卡片。

默认采运机会预留来回路线、采集、交付和下次取货的行动费。产量暂时过低时会等待发行。若满载也无法覆盖往返费，机器在取款前等待清障或换线。九课引导都可以在达到目标后完成，也可随时跳过或回顾。独立练习可在同一存档完成全部九课。

**每个 T3V 为 15 × 15 格**，整间房的 225 格都由同一个 T3 管理。T4 位于世界原点 `(0, 0)`，也是所在房间的局部原点。每个房间都以房心为局部 `(0, 0)`，两轴范围均为 `−7…7`。选中小格就能同时看到局部和世界坐标。T3 生产点相对所属房心的横纵偏移各不超过两格，房心保持固定。详见[坐标换算与跨房移动](docs/PLAY.md#看地图与查原因)。

首次教程和新建世界都使用随机种子，填写 731 可复现手册中的坐标。开发版采用 `orbit-3`。桌面存档为 `islands-orbit-3.sqlite`，网页版为 `ordiva.orbit-3`。旧版本的存档保持原样，请用原版本打开。

## 下载已发布的 alpha.2

从[发布页](https://github.com/Teorainn/ordiva/releases/tag/v0.1.0-alpha.2)下载对应桌面包，完整解压到可写目录。压缩包内附 `快速开始.txt` 和离线手册，无需安装开发工具。GitHub 的 Source code 压缩包供开发者使用。

| 系统 | 游戏包 | 启动方式 |
| --- | --- | --- |
| Windows x64 | [Ordiva-windows-x86_64.zip](https://github.com/Teorainn/ordiva/releases/download/v0.1.0-alpha.2/Ordiva-windows-x86_64.zip) | 解压后双击 `Ordiva.exe`，使用系统默认浏览器。 |
| Linux x86-64 | [Ordiva-linux-x86_64.tar.gz](https://github.com/Teorainn/ordiva/releases/download/v0.1.0-alpha.2/Ordiva-linux-x86_64.tar.gz) | 双击 `Ordiva`，需要默认浏览器和 `xdg-open`。必要时在文件属性里允许执行。 |

Windows 程序暂未签名。请先把文件的 SHA-256 与发布说明核对。Windows 可用 PowerShell 的 `Get-FileHash .\Ordiva-windows-x86_64.zip`，Linux 可用 `sha256sum Ordiva-linux-x86_64.tar.gz`。升级前先退出 Host 并备份整个 `Ordiva-data`。

## 在开发分支第一次玩

1. 进入单房教程，点击「运行默认策略」。跟着 1 号采运机从生产点右侧出发，到金色晶体处采集，再回到生产点旁交货。
2. 顶部显示三种独立余额。**Credit** 用于世界行动，**Token** 用于模型生成或修改卡片，装载时消耗 **Chip**。卸载不返还，重装会重新消耗 Chip。执行已装卡不会反复消耗 Token 或 Chip。
3. 用地图底部的暂停和单步按钮核对默认开局。第二次交付后，打开「生产」，选生产点左侧空格造第二台采运机。

| 时点 | 生产点 Credit | 采运机随身 Credit | Token | Chip |
| --- | ---: | ---: | ---: | ---: |
| 第 0 步，首台已生产 | 31 | 8 | 10 | 6 |
| 第 6 步，首次交付 50 | 81 | 2 | 10 | 6 |
| 第 7 步，取回 7 并支付 1 | 74 | 8 | 10 | 6 |
| 第 13 步，第二次交付 50 | 124 | 2 | 10 | 6 |

单位停住时，点它查看「下一步」，再打开「账本 → 仅拒绝」查看缺料、堵路、满仓或拦截原因。想从零组装第一台单位，可进入「世界与存档 → 新建世界 → 独立练习」。

## 可玩的模式

| 模式 | 适合做什么 |
| --- | --- |
| 单房教程、独立练习 | 跟随九课学习采运、造机、破障、建造与防守，再自己完成两轮交付。 |
| 正式世界 | 自选策略、分管多个房间，安排生产、运输和攻防。世界按统一时钟持续推进。 |
| 多方推演、隔离试验 | 让模拟玩家交战，切换观察者，复制试验存档，对照策略和费用。 |
| 局域网 | Host 显式开启联机，来宾通过浏览器和一次性席位码加入。只在可信局域网使用，连接为明文 HTTP。 |

开发分支提供三种策略入口。进入「策略」后选择装载对象。

- **个人接口** 支持 OpenAI 兼容的 Chat Completions。浏览器直接联系玩家配置的服务。配置用独立口令在浏览器加密，游戏主机没有密钥配置接口。需使用本机回环或 HTTPS 页面，且服务商允许跨域访问。普通局域网 HTTP 页面可使用异地导入。首次使用请先看[隐私与兼容说明](docs/PLAY.md#个人接口与异地导入)。
- **异地导入** 生成一份带实体上下文、权限和 DSL 规范的提示词。把模型输出粘贴回来或读取 JSON 文件，校验并注册不消耗 Token。
- **模拟生成** 可离线练习「有 30 就交回生产点，来源空了时有货也先回来」。它仅识别有限的回运条件，无需下载模型。

注册后需要另点装载。个人接口和导入共用同一套校验。成功生成新版本默认扣 3 Token，每张实际装载扣 2 Chip。外部服务商费用由玩家自行核对。

## 保存与退出

每次结算自动写入启动器旁的 `Ordiva-data/`。关闭浏览器标签页后，Host 仍会运行。要完全停止，选「设置与退出 → 保存并退出主机」。再次启动时，运行中的世界会补算离线时间。备份前先退出 Host，再复制整个数据目录。

联机时仅分享「局域网联机」面板提供的加入地址和对应席位码。请勿分享本机启动地址或存档目录。

## 从源码构建

`llm/chatgpt` 分支提供源码，生成的可执行文件和游戏包不随 Git 提交。Go 负责世界结算和 SQLite 存档，React、TypeScript 与 PixiJS 负责界面和地图。Vite 构建的客户端嵌入启动器。

准备 Go 1.24+、Node.js 24、npm、Python 3.10+，打包桌面版另需 Pandoc。以 Linux 为例，在仓库根目录执行以下命令。

```sh
go mod download
npm ci --prefix frontend --no-audit --no-fund
python3 scripts/build.py desktop
```

`desktop` 同时生成 Windows 和 Linux 游戏包，输出目录为 `out/`。也可单独指定 `windows`、`linux`、`macos`、`web` 或 `ios`。macOS 目标生成 Apple 芯片用的测试包。Web 版使用 WebAssembly 与 IndexedDB。iOS 需要 macOS 和 Xcode，生成未签名的 arm64 应用。详见[平台构建与验证](docs/BUILD.md)。

## GitHub Actions

分支推送、Pull Request 或手动运行 **Ordiva CI** 会构建 Linux x64、Windows x64 与 macOS ARM64。成功的包在运行页面的 **Artifacts** 中保留 14 天。手动入口需要默认分支包含[入口工作流](.github/workflows/ci.yml)。

新推送 `v1.2.3` 这类正式版本标签时，所有目标通过后会创建 GitHub Release，只附 Windows 和 Linux 包以及说明中的 SHA-256。预发布标签不会触发正式发布。详见[调整目标、安全设置与跨仓库复用](docs/BUILD.md#github-actions)。

## 验收与维护

开发版已通过 47 个 Go 顶层测试、竞态检测、9 组 Chromium 回归和静态网页版测试。进入「调试中心 → 图形化测试中心」可复跑 53 项引擎检查。完整的 60 项列表中还有 4 项未执行、3 项受阻。个人接口使用本机模拟响应验证。真实模型、两台独立设备联机及原生 Windows、iOS 测试尚未完成。详见[验收报告](docs/ACCEPTANCE.md)。

每个开发阶段提交前，同步核对 README、CHANGELOG 和 TODO。更新受影响的用法，记录已交付的改动，并按实际验证结果勾选或补充待办。详见[维护清单](TODO.md)。

## 许可

项目采用 [MIT 许可证](LICENSE)。游戏包中的第三方组件声明见 `Third-Party-Notices.txt`。
