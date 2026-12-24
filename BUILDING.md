# 从源码运行 Crownwatch

**Crownwatch 5.0.0 R177** 使用 React 和 pywebview。请先打开 [R177 开发工程](https://github.com/Moolmool114/KingdomTwoCrowns-Trainer/tree/source/r177)，按[新版构建指南](https://github.com/Moolmool114/KingdomTwoCrowns-Trainer/blob/source/r177/BUILDING.md)启动样本或编译配套组件。

## 旧版 4.0 的构建方法

这里的步骤适用于 Windows 10 或 Windows 11 64 位。本地运行使用 Python 和自己编译的配套组件。玩家可从 [Releases](https://github.com/Moolmool114/KingdomTwoCrowns-Trainer/releases/latest) 下载已签名的 Windows 程序。

## 1. 安装工具

- 安装 [Python 3.11 64 位](https://www.python.org/downloads/windows/)，保留标准安装中的 Tcl/Tk。
- 安装 [Visual Studio 2022 Build Tools](https://visualstudio.microsoft.com/downloads/#build-tools-for-visual-studio-2022)。在安装器选「使用 C++ 的桌面开发」，保留 MSVC x64/x86 工具、Windows 10 或 Windows 11 SDK。界面波纹会使用 SDK 中的 `fxc.exe`。
- 想连接游戏时，再从 Steam 安装 Windows 版《王国：两位君主》。只编译、运行界面和跑基础测试可以跳过这步。

## 2. 编译和打开界面

把仓库 ZIP 解压到自己的开发目录，或用 Git 克隆。打开 PowerShell，进入仓库后逐行执行。

```powershell
Set-Location source
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-runtime.txt
.\.venv\Scripts\python.exe tools\build_local.py
.\.venv\Scripts\python.exe KingdomTrainer.pyw
```

看到许可确认后按窗口步骤操作，再进入主界面。游戏未打开时，可以看界面、说明书和示例预览。启动支持的 Steam 构建后，等顶部显示「已连接游戏」。源码目录采用独立安装配置。

正常构建会编译核心 DLL、HUD 坐标读取 DLL、HUD 合成 DLL 和界面波纹 DLL。构建脚本会自动查找 Visual Studio。若使用非标准安装，运行 `tools\build_local.py --vcvars` 并传入 `vcvars64.bat` 的完整路径。构建产物写入 `build/`、`runtime_components/` 和被 Git 忽略的本地 DLL。

## 3. 检查改动

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-development.txt
.\.venv\Scripts\python.exe -m pytest -q
```

测试覆盖范围和需要游戏的检查见 [测试说明](source/tests/README.md)。修改地图、HUD 或游戏写入时，用新的本地单人档检查界面入口、效果和关闭后的恢复。

维护界面文本时直接编辑 Python 或本地化文件。修改说明书时编辑 `docs/使用说明书.md`，运行 `python tools/render_user_manual.py` 生成 HTML。调试模式仅在源码运行时按需配置，需把 `KINGDOM_DEV_MODE` 设为 `1`，把 `CROWNWATCH_LOCAL_DEBUG_PIN` 设为自行选择的四位数字，然后从启动窗进入。它应只用于自己的测试环境。

正式玩家版和规则热更新有作者独立签章。仓库里的 `version.json`、`rules-v1.json` 是公开的发布数据，日常编译不会改写它们。

## English quick start

Install 64-bit Python 3.11, Visual Studio 2022 Build Tools with Desktop development with C++, and the Windows SDK. In the `source` directory run the PowerShell commands above. The local app can open without the game. A compatible Steam installation and a disposable local save are needed to verify gameplay features.
