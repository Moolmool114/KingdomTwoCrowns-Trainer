# 从源码运行 Crownwatch

这里的步骤适用于 Windows 10 或 Windows 11 64 位。本地运行使用 Python 和自己编译的配套组件。本分支的本地发布包（未签名本地修改版）可在 [本分支 Releases](https://github.com/ofeng486/KingdomTwoCrowns-Trainer/releases) 查看；作者的官方签名版仍以原作者发布为准。

## 1. 安装工具

- 安装 [Python 3.11 64 位](https://www.python.org/downloads/windows/)，保留标准安装中的 Tcl/Tk。
- 安装 [Visual Studio 2022 Build Tools](https://visualstudio.microsoft.com/downloads/#build-tools-for-visual-studio-2022)。在安装器选「使用 C++ 的桌面开发」，保留 MSVC x64/x86 工具、Windows 10 或 Windows 11 SDK。界面波纹会使用 SDK 中的 `fxc.exe`。
- 想连接游戏时，再从 Steam 安装 Windows 版《王国：两位君主》。只编译、运行界面和跑基础测试可以跳过这步。

## 2. 编译和打开界面

用 Git 克隆本分支 `adapt/new-game-version`，或从该分支下载源码 ZIP 并解压。在 PowerShell 进入解压或克隆后的目录，再逐行执行构建命令。

```powershell
git clone --branch adapt/new-game-version https://github.com/ofeng486/KingdomTwoCrowns-Trainer.git
```

```powershell
Set-Location source
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-runtime.txt
.\.venv\Scripts\python.exe tools\build_local.py
.\.venv\Scripts\python.exe KingdomTrainer.pyw
```

看到许可确认后按窗口步骤操作，再进入主界面。游戏未打开时，可以看界面、说明书和示例预览。启动支持的 Steam 构建后，等顶部显示「已连接游戏」。R165 原版的目标游戏是 Steam 2.5.2（构建 27257709）；本分支（ofeng486 本地适配，<https://github.com/ofeng486/KingdomTwoCrowns-Trainer>）当前本地适配目标是 Steam 2.5.4（构建 27444405）标准版（保留 2.5.3 等旧绑定），修改版的许可证与署名说明见根目录的 NOTICE 和 README。源码目录采用独立安装配置。

正常构建会编译核心 DLL、HUD 坐标读取 DLL、HUD 合成 DLL 和界面波纹 DLL。构建脚本会自动查找 Visual Studio。若使用非标准安装，运行 `tools\build_local.py --vcvars` 并传入 `vcvars64.bat` 的完整路径。构建产物写入 `build/`、`runtime_components/` 和被 Git 忽略的本地 DLL。

## 3. 检查改动

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-development.txt
.\.venv\Scripts\python.exe -m pytest -q
```

测试覆盖范围和需要游戏的检查见 [测试说明](source/tests/README.md)。修改地图、HUD 或游戏写入时，用新的本地单人档检查界面入口、效果和关闭后的恢复。

维护界面文本时直接编辑 Python 或本地化文件。修改说明书时编辑 `docs/使用说明书.md`，运行 `python tools/render_user_manual.py` 生成 HTML。调试模式仅在源码运行时按需配置，需把 `KINGDOM_DEV_MODE` 设为 `1`，把 `CROWNWATCH_LOCAL_DEBUG_PIN` 设为自行选择的四位数字，然后从启动窗进入。它应只用于自己的测试环境。

原作者官方玩家版和规则热更新有作者独立签章。本分支的 `version.json` 是 ofeng486 的**无签名**更新源，只供本分支更新检查使用（更新弹窗可用；安全公告仍需原作者签名）；`rules-v1.json` 仍沿用原作者的发布数据。日常编译不会改写它们。发布步骤见 [本分支发布说明](RELEASING_FORK.md)。

## English quick start

Install 64-bit Python 3.11, Visual Studio 2022 Build Tools with Desktop development with C++, and the Windows SDK. In the `source` directory run the PowerShell commands above. The local app can open without the game. A compatible Steam installation and a disposable local save are needed to verify gameplay features.
