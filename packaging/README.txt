ORDIVA v0.2.0-alpha.3 · 炉心与回响
========================================
Windows x64 绿色版 / standalone portable build

启动
----
1. 请先完整解压整个 ZIP；Ordiva.exe 必须与旁边的 _internal 文件夹保持相对位置，
   不要单独把 EXE 拖到桌面。
2. 双击 Ordiva.exe。它只在本机回环地址启动图形 Host，并自动打开默认浏览器。
   默认端口 8787；浏览器没有自动打开时，请访问终端打印的 http://127.0.0.1:8787/world。
3. 默认进入“教程演练”。默认数据保存在 %LOCALAPPDATA%\Ordiva\worlds，
   不写程序目录，也不需要管理员权限。可用 ORDIVA_DATA_DIR 指定其他目录。

命令行
------
  Ordiva.exe --version
  Ordiva.exe --help
  Ordiva.exe gui --host 127.0.0.1 --port 8787 --no-open
  Ordiva.exe gui --host 127.0.0.1 --data-dir D:\OrdivaRuns\demo --no-open
  Ordiva.exe colony --ticks 2 --json

从源码运行
----------
需要 Python 3.14+，仓库根目录执行：
  uv sync --locked
  .\.venv\Scripts\python.exe main.py gui --host 127.0.0.1 --port 8787
也可从 PyPI 格式的 wheel 安装：python -m pip install ordiva-0.2.0a3-py3-none-any.whl
然后运行：ordiva --version / ordiva gui --host 127.0.0.1

说明
----
* 内置自检位于“DEBUG / T4”页；它不访问外网，真实模型的配置与调用需要 Host
  主动连接并明确授权。模拟模型与离线规则引擎不需要 API Key。
* 首次以自定义端口监听非回环地址时，Windows 防火墙可能询问是否允许访问。
* 这是未签名的社区构建。若 SmartScreen 显示警告，请先用同目录下的 SHA256SUMS.txt
  核对下载文件的 SHA-256，再决定是否运行。
* 更完整的玩法、规则边界、测试及发布校验说明见仓库 README.md。
