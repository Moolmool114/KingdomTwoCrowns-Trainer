# Crownwatch · 王国：两位君主辅助工具

[下载玩家版](https://github.com/Moolmool114/KingdomTwoCrowns-Trainer/releases/latest) · [图文说明书](https://github.com/Moolmool114/KingdomTwoCrowns-Trainer/blob/source/r165/source/docs/使用说明书.md) · [R165 源码](https://github.com/Moolmool114/KingdomTwoCrowns-Trainer/tree/source/r165) · [贡献指南](CONTRIBUTING.md) · [游戏更新适配提示词](AI-ADAPTATION-PROMPT.md) · [English](#english)

Crownwatch 是面向 Steam 版《王国：两位君主》的免费 Windows 辅助工具。它在游戏里显示岛屿地图、建筑卡和施工进度，也能按需开启单人辅助功能。软件提供简体中文和英文界面。

> —Any attempt to seal off information and knowledge will, in the end, leave those who attempt it battered and bloodied. Only radical open-sourcing can shatter the monopoly of capital.

## 新架构进展

**[查看新界面、开发源码和测试](https://github.com/Moolmool114/KingdomTwoCrowns-Trainer/tree/source/architecture-preview)**　新架构的玩家版尚未发布，现有玩家无需更新。

随着岛屿导航、战报和开发者工坊陆续加入，Crownwatch 的使用方式也发生了变化。玩家经常需要一边观察游戏，一边调整设置、查看结果，再回到之前的操作。新版围绕这段使用过程，重新设计了桌面界面。

五个专区共用一套导航和搜索，各自保留浏览位置。地图设置与效果预览并排显示，工坊工具可以在主窗口和独立窗口之间切换，已选对象和编辑进度随之保留。

动效设计也围绕同一个目标展开。切换专区时，选中标记与页面同步移动。展开设置时，相邻内容平滑让出空间。即使页面布局发生变化，玩家也能看清自己所在的位置和刚才操作的对象。

[查看界面设计、实际截图与后台性能对照](https://github.com/Moolmool114/KingdomTwoCrowns-Trainer/tree/source/architecture-preview)

开发者现在可以从 [新架构分支](https://github.com/Moolmool114/KingdomTwoCrowns-Trainer/tree/source/architecture-preview) 继续开发。分支包含 React 界面、pywebview 桌面窗口、Python 后台、HUD 和 Steam 2.5.5 适配源码。只改界面时，无需启动游戏就能运行样本。[从 Fork 到第一次运行](https://github.com/Moolmool114/KingdomTwoCrowns-Trainer/blob/source/architecture-preview/BUILDING.md)

等游戏版本趋于稳定，新架构通过兼容性和性能测试后，再安排玩家版发布。我希望把日常修复集中到一起，减少大家反复下载和替换文件的次数。影响存档安全或正常使用的问题，仍会优先处理。

## 玩家从这里开始

当前玩家版是 **4.0.0 R165**。适配 Windows x64 Steam **2.5.2（27257709）**，保留 2.5.1、2.5.0、2.4.8 和 2.4.7 的绑定。源代码和玩家版可以分别获取。

1. 从 [R165 发布页](https://github.com/Moolmool114/KingdomTwoCrowns-Trainer/releases/tag/v4.0.0-R165) 下载 ZIP，完整解压到同一个文件夹。
2. 启动 Steam 游戏和 `KingdomTrainer.exe`。看到软件显示「已连接游戏」，再打开想用的功能。
3. 点软件顶栏「使用说明书」查看带图步骤。遇到问题可进入「故障排查」查看本机检测结果。只想在网页阅读时，也可以打开 [同一份图文说明书](https://github.com/Moolmool114/KingdomTwoCrowns-Trainer/blob/source/r165/source/docs/使用说明书.md)。

| 想做什么 | 去哪里找 |
| --- | --- |
| 看建筑耐久、升级费用或夜间战报 | 在 HUD 专区打开总开关，再选择想看的内容 |
| 找隐士、传送门或城墙 | 打开小地图，在地图搜索框中输入地点名称 |
| 调整画面与音效 | 可分别调整地图、建筑卡和音效，配置可在「记忆」中导入、导出 |
| 查询游戏更新后的兼容性 | 在「游戏适配」先执行本地检查，再处理仍未匹配的功能 |
| 入手工坊或玩法插件 | 先用新单人存档体验。涉及存档的操作前可在「档案」留一个回档点 |

![岛屿小地图实机效果](https://raw.githubusercontent.com/Moolmool114/KingdomTwoCrowns-Trainer/08c43571de30674629039187eb5adb1873400a10/source/docs/compatibility/effect-map-located.png)

## 源码与开发资料

- [新架构开发源码](https://github.com/Moolmool114/KingdomTwoCrowns-Trainer/tree/source/architecture-preview) 包含可运行的样本、前后端源码、Steam 2.5.5 适配和配套测试。
- [R165 完整源码](https://github.com/Moolmool114/KingdomTwoCrowns-Trainer/tree/source/r165) 包含 Python 界面、地图与 HUD、兼容规则、插件框架和 C++／汇编核心。自带用户说明书、诊断图解、字体与音效许可、测试及构建工具。
- [`art/`](art/) 保存四套小地图画风的初版可编辑矢量图。程序实际读取的图标在 `source/assets/map_icons/`。
- [R165 构建指南](https://github.com/Moolmool114/KingdomTwoCrowns-Trainer/blob/source/r165/BUILDING.md) 从干净环境开始，讲解安装依赖、编译四个原生组件、运行源码和执行测试。
- [项目结构](docs/ARCHITECTURE.md) 说明界面、HUD、规则、原生层和测试分别从哪里入手。
- [贡献指南](CONTRIBUTING.md) 写明提问题、改代码和验证改动的方式。[安全问题与个人信息](SECURITY.md) 说明如何私下反馈。

- [Steam 2.4.6 历史适配归档](history/steam-2.4.6-rev25892/) 收录当时的公开源码检查点和实机核对记录。

## 许可与项目来源

新版 Crownwatch 自有内容依 [PolyForm Noncommercial 1.0.0](LICENSE) 公开源码，保留对商业用途的限制。历史已获得的 MIT 授权继续有效。游戏版权和第三方素材适用各自的权利与许可。见 [许可范围](LICENSE-SCOPE.md)、[署名](NOTICE.md) 和 [第三方许可](THIRD-PARTY-NOTICES.md)。

项目与游戏开发商、发行商无关联。作者为如言陌雨（Moolmool114）。[作者主页](https://space.bilibili.com/310615592) · [历史玩家版](https://github.com/Moolmool114/KingdomTwoCrowns-Trainer/releases)

需要对照旧版功能时，可看 [R49 中英图解](docs/R49-GUIDE.md)。

## English

Crownwatch is a free standalone Windows companion for the Steam edition of *Kingdom Two Crowns*. It adds an island map, in-game HUD, building information cards, and optional single-player gameplay assists. The application supports English and Simplified Chinese.

- [New architecture workspace](https://github.com/Moolmool114/KingdomTwoCrowns-Trainer/tree/source/architecture-preview) includes the React UI, pywebview host, Python backend, HUD, Steam 2.5.5 integration sources and tests. You can run the sample without Steam. There is no new player download. A player build is planned once game updates settle down and compatibility and performance checks pass.
- [Download R165](https://github.com/Moolmool114/KingdomTwoCrowns-Trainer/releases/tag/v4.0.0-R165) for 64-bit Windows and Steam game 2.5.2 (27257709). Extract the ZIP and run `KingdomTrainer.exe` alongside the game. Use the built-in help or try new gameplay features on a separate save.
- [Build R165](https://github.com/Moolmool114/KingdomTwoCrowns-Trainer/blob/source/r165/BUILDING.md) from [source](https://github.com/Moolmool114/KingdomTwoCrowns-Trainer/tree/source/r165) with 64-bit Python 3.11, the VS 2022 C++ tools, and a Windows SDK. The guide includes steps for Windows and a local test command.
- [Contribute](CONTRIBUTING.md) or [report a security issue privately](SECURITY.md).

New Crownwatch-owned work is released under [PolyForm Noncommercial 1.0.0](LICENSE). Previously granted MIT permissions and separately licensed dependencies retain their terms. [License scope](LICENSE-SCOPE.md) · [Third-party notices](THIRD-PARTY-NOTICES.md)
