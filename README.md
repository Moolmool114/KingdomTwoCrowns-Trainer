# Crownwatch · 王国：两位君主辅助工具

[下载玩家版](https://github.com/Moolmool114/KingdomTwoCrowns-Trainer/releases/tag/v5.0.0-R177) · [图文说明书](https://github.com/Moolmool114/KingdomTwoCrowns-Trainer/blob/source/r177/architecture/docs/使用说明书.md) · [R177 源码](https://github.com/Moolmool114/KingdomTwoCrowns-Trainer/tree/source/r177) · [贡献指南](CONTRIBUTING.md) · [游戏更新适配提示词](AI-ADAPTATION-PROMPT.md) · [English](#english)

Crownwatch 是面向 Steam 版《王国：两位君主》的免费 Windows 辅助工具。它在游戏里显示岛屿地图、建筑卡和施工进度，也能按需开启单人辅助功能。软件提供简体中文和英文界面。

## Crownwatch 5.0

**[5.0.0 R177 玩家版](https://github.com/Moolmool114/KingdomTwoCrowns-Trainer/releases/tag/v5.0.0-R177) 已发布**，适配 Windows 上的 Steam 2.5.5。新版把常用操作留在主窗口，需要对照游戏的工具可以独立打开。

随着岛屿导航、战报和开发者工坊陆续加入，Crownwatch 的使用方式也发生了变化。玩家经常需要一边观察游戏，一边调整设置、查看结果，再回到之前的操作。新版围绕这段使用过程，重新设计了桌面界面。

五个专区共用一套导航和搜索，各自保留浏览位置。地图设置与效果预览并排显示，工坊工具可以在主窗口和独立窗口之间切换，已选对象和编辑进度随之保留。

动效设计也围绕同一个目标展开。切换专区时，选中标记与页面同步移动。展开设置时，相邻内容平滑让出空间。即使页面布局发生变化，玩家也能看清自己所在的位置和刚才操作的对象。

[查看界面设计、实际截图与后台性能对照](https://github.com/Moolmool114/KingdomTwoCrowns-Trainer/tree/source/architecture-preview)

开发者现在可以从 [新架构分支](https://github.com/Moolmool114/KingdomTwoCrowns-Trainer/tree/source/architecture-preview) 继续开发。分支包含 React 界面、pywebview 桌面窗口、Python 后台、HUD 和 Steam 2.5.5 适配源码。只改界面时，无需启动游戏就能运行样本。[从 Fork 到第一次运行](https://github.com/Moolmool114/KingdomTwoCrowns-Trainer/blob/source/architecture-preview/BUILDING.md)

在游戏里，鼠标移到地图、战报、祝福或施工列表的翻页按钮上，金色指针就会出现。拖动地图、展开详情或确认转存时，指针会留在画面里。平时想一直看见它，按一次 **Ctrl+M** 即可。

## 玩家从这里开始

当前玩家版是 **5.0.0 R177**，适配 Windows x64 Steam **2.5.5（构建 27502081）**。软件保留旧版游戏的适配配置。升级前请保留之前能用的版本，并备份存档。

1. 从 [R177 发布页](https://github.com/Moolmool114/KingdomTwoCrowns-Trainer/releases/tag/v5.0.0-R177) 下载以 **Crownwatch_v5.0.0_R177** 开头的 ZIP，完整解压到新文件夹。
2. 运行 `KingdomTrainer.exe`，按提示读完本版协议和「开始游玩前」。完成后再次打开同一版本可直接进入主页。
3. 在 Steam 中进入可以走动的岛屿。左上角显示「已连接游戏」后再打开需要的功能。遇到问题，先看左侧「排查」和[图文说明书](https://github.com/Moolmool114/KingdomTwoCrowns-Trainer/blob/source/r177/architecture/docs/使用说明书.md)。

| 想做什么 | 去哪里找 |
| --- | --- |
| 看建筑耐久、升级费用或夜间战报 | 在 HUD 专区打开总开关，再选择想看的内容 |
| 找隐士、传送门或城墙 | 打开小地图，在地图搜索框中输入地点名称 |
| 调整画面与音效 | 可分别调整地图、建筑卡和音效，配置可在「记忆」中导入、导出 |
| 查询游戏更新后的兼容性 | 在「游戏适配」先执行本地检查，再处理仍未匹配的功能 |
| 入手工坊或玩法插件 | 先用新单人存档体验。涉及存档的操作前可在「档案」留一个回档点 |

![旧版岛屿小地图实机示意](https://raw.githubusercontent.com/Moolmool114/KingdomTwoCrowns-Trainer/08c43571de30674629039187eb5adb1873400a10/source/docs/compatibility/effect-map-located.png)

## 源码与开发资料

- [R177 完整开发工程](https://github.com/Moolmool114/KingdomTwoCrowns-Trainer/tree/source/r177) 包含可运行的界面样本、前后端源码、Steam 2.5.5 适配和配套测试。可从[构建指南](https://github.com/Moolmool114/KingdomTwoCrowns-Trainer/blob/source/r177/BUILDING.md)开始。
- 需要回到旧版时，可以下载 [R165 玩家版](https://github.com/Moolmool114/KingdomTwoCrowns-Trainer/releases/tag/v4.0.0-R165)，也可以查看 [R165 源码](https://github.com/Moolmool114/KingdomTwoCrowns-Trainer/tree/source/r165) 和[旧版构建指南](https://github.com/Moolmool114/KingdomTwoCrowns-Trainer/blob/source/r165/BUILDING.md)。
- [`art/`](art/) 保存四套小地图画风的初版可编辑矢量图。程序实际读取的图标在 `architecture/assets/map_icons/`。

- [项目结构](https://github.com/Moolmool114/KingdomTwoCrowns-Trainer/blob/source/r177/docs/ARCHITECTURE.md) 说明界面、HUD、原生层和测试分别从哪里入手。[验证记录](https://github.com/Moolmool114/KingdomTwoCrowns-Trainer/blob/source/r177/docs/VERIFICATION.md) 列出了测过的范围和仍需实机确认的项目。
- [贡献指南](CONTRIBUTING.md) 写明提问题、改代码和验证改动的方式。[安全问题与个人信息](SECURITY.md) 说明如何私下反馈。

- [Steam 2.4.6 历史适配归档](history/steam-2.4.6-rev25892/) 收录当时的公开源码检查点和实机核对记录。

## 许可与项目来源

新版 Crownwatch 自有内容依 [PolyForm Noncommercial 1.0.0](LICENSE) 公开源码，保留对商业用途的限制。历史已获得的 MIT 授权继续有效。游戏版权和第三方素材适用各自的权利与许可。见 [许可范围](LICENSE-SCOPE.md)、[署名](NOTICE.md) 和 [第三方许可](THIRD-PARTY-NOTICES.md)。

项目与游戏开发商、发行商无关联。作者为如言陌雨（Moolmool114）。[作者主页](https://space.bilibili.com/310615592) · [历史玩家版](https://github.com/Moolmool114/KingdomTwoCrowns-Trainer/releases)

需要对照旧版功能时，可看 [R49 中英图解](docs/R49-GUIDE.md)。

## English

Crownwatch is a free standalone Windows companion for the Steam edition of *Kingdom Two Crowns*. It adds an island map, in-game HUD, building information cards, and optional single-player gameplay assists. The application supports English and Simplified Chinese.

- [Download R177](https://github.com/Moolmool114/KingdomTwoCrowns-Trainer/releases/tag/v5.0.0-R177) for 64-bit Windows and Steam game 2.5.5 (27502081). Extract the player ZIP to a new folder and run `KingdomTrainer.exe`.
- Hover over the map or a clickable HUD control to see the pointer. It stays visible while dragging the map or responding to a prompt. Press Ctrl+M to keep it on.
- [Build R177](https://github.com/Moolmool114/KingdomTwoCrowns-Trainer/blob/source/r177/BUILDING.md) from [source](https://github.com/Moolmool114/KingdomTwoCrowns-Trainer/tree/source/r177). The sample runs without Steam. The [previous release](https://github.com/Moolmool114/KingdomTwoCrowns-Trainer/releases/tag/v4.0.0-R165) is still available.
- [Contribute](CONTRIBUTING.md) or [report a security issue privately](SECURITY.md).

New Crownwatch-owned work is released under [PolyForm Noncommercial 1.0.0](LICENSE). Previously granted MIT permissions and separately licensed dependencies retain their terms. [License scope](LICENSE-SCOPE.md) · [Third-party notices](THIRD-PARTY-NOTICES.md)
