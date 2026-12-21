# 从 Fork 到第一次运行

适用于 `source/architecture-preview` 分支。切到仓库根目录后，在同一个 PowerShell 窗口按下面的顺序操作。目录名可以自选。

## 1. 取到开发分支

想直接试跑源码，可以这样克隆。

```powershell
git clone --single-branch --branch source/architecture-preview https://github.com/Moolmool114/KingdomTwoCrowns-Trainer.git Crownwatch-dev
Set-Location Crownwatch-dev
```

已经 Fork 过项目，即使自己的仓库里只有 `main`，也可以在自己的克隆目录里执行以下命令。请先保存手头的修改。下面会从上游开发分支创建一个本地分支，保留你的 `origin`。

```powershell
git fetch https://github.com/Moolmool114/KingdomTwoCrowns-Trainer.git refs/heads/source/architecture-preview
git switch -c my-crownwatch FETCH_HEAD
```

看到 [architecture/v5_host.py](architecture/v5_host.py) 和 [architecture/frontend/package-lock.json](architecture/frontend/package-lock.json) 就找对了工程。

## 2. 启动样本

准备 Windows 10/11 x64、64 位 Python 3.11、Node.js 22.17 或更高版本、npm 和 Microsoft Edge WebView2 Runtime。首次安装依赖需要能访问 PyPI 和 npm。编辑和预览界面无需 Steam、游戏文件或 Visual Studio。

```powershell
Set-Location architecture
py -3.11 bootstrap.py --sample
```

[准备脚本](architecture/bootstrap.py) 在当前目录创建 `.venv`，安装 Python 开发依赖，按锁文件安装前端依赖，再编译主窗口和工具窗口。加上 `--sample` 会在准备好后打开桌面预览。已有的 `frontend/node_modules` 会由 `npm ci` 按锁文件重新安装。只想准备环境时可省略 `--sample`。

沿欢迎页向右进入主界面，顶栏应显示「源码版」和「样本」。试着打开 **HUD 专区 → 地图**，或在 **开发者工坊 → 斗蛐蛐** 读取清单、弹出工具，再从主窗口收回。样本用临时配置和预设数据，退出时不保留本轮场景。样本只实现部分操作，不能用来判断游戏里是否生效。

## 3. 日常修改

以下命令都在 `architecture` 内运行。改完 Python 关闭窗口重开即可。改完前端先执行第一行再重开。只用第二行就能再次启动已经编好的样本。

```powershell
npm.cmd --prefix frontend run build
.\.venv\Scripts\python.exe v5_host.py --sample
```

连续改界面时，可以在另一个终端执行 `npm.cmd --prefix frontend run watch`。它会在文件保存后更新生成的页面。桌面程序加载的是 `frontend/dist`，请重开窗口看新内容。要试一次跨前后端的小改动，按[示例教程](docs/ARCHITECTURE.md)操作。

## 4. 本地编译游戏组件

只做界面开发可以跳过本节。要连接游戏，请安装 Visual Studio 2022 或 Build Tools，勾选「使用 C++ 的桌面开发」、MSVC x64 和包含 `fxc.exe` 的 Windows SDK。需要一份自己的 Windows x64 Steam 游戏。本次核对的版本为 **2.5.5，构建 27502081**。

```powershell
.\.venv\Scripts\python.exe tools\build_local.py
```

编译完成后，[检查脚本](architecture/tools/check_native.py) 会按程序启动时的逻辑查找核心、核对摘要、加载本机组件并检查接口。没有检测到编译器时，把 `--vcvars "你的路径\vcvars64.bat"` 加在编译命令末尾。

| 生成位置 | 内容 |
| --- | --- |
| `runtime_components/<BUILD_ID>/` | `trainer_core.dll`、`hud_positions.dll` 和本次编译的 `core_manifest.json` |
| `hud_compositor.dll` | HUD 合成组件 |
| `build/ui_wave/` | 区块波纹组件和摘要 |

本地编译会生成自己的摘要，保留仓库里的版本记录。代码变动后请重新编译相应组件，避免混用旧版文件。无需把文件放进 Steam 游戏目录。

先做[只读文件检查](#5-运行测试)，再按需打开正常入口。

```powershell
.\.venv\Scripts\python.exe v5_host.py
```

正常入口首次启动有使用协议和「开始游玩前」提示，配置保存在 `%LOCALAPPDATA%\Crownwatch\V5\source`。启动自己的游戏并进入可操作的地图，先核对连接状态、版本和 HUD 读数。涉及游戏改动时请使用已备份、可恢复的测试存档。遇到版本不匹配，先检查构建与文件，不要强行沿用旧版参数。

## 5. 运行测试

```powershell
.\.venv\Scripts\python.exe -m pytest -q -rs test_architecture.py tests
$env:CW_BROWSER_CHANNEL = "msedge"
npm.cmd --prefix frontend test
```

浏览器测试使用本机 Edge。也可在 `frontend` 目录用 `npx.cmd playwright install chromium` 安装 Chromium，并在没有设置 `CW_BROWSER_CHANNEL` 的终端执行 `npm.cmd test`。

需要核对已安装的游戏时，把路径换成包含 `GameAssembly.dll` 的目录。以下命令只读游戏文件，不启动游戏。

```powershell
$env:CROWNWATCH_GAME_DIR = "D:\Games\Steam\steamapps\common\Kingdom Two Crowns"
.\.venv\Scripts\python.exe -m pytest -q -rs tests/test_game255_compatibility.py
```

没有对应版本游戏或本地组件的项目会明确跳过。各项验证覆盖的范围见[本次记录](docs/VERIFICATION.md)。

## English

Use the first clone command above to get `source/architecture-preview`. On 64-bit Windows, install Python 3.11 x64, Node.js 22.17+ with npm and WebView2 Runtime. From `architecture`, run `py -3.11 bootstrap.py --sample`. This installs the dependencies, builds both windows and opens an isolated sample without Steam or native DLLs.

For local game integration, install the MSVC x64 toolchain and the Windows SDK with `fxc.exe`. Run `.\.venv\Scripts\python.exe tools\build_local.py`, then `.\.venv\Scripts\python.exe v5_host.py`. Use a disposable save for gameplay checks. The source branch contains no signed player build.
