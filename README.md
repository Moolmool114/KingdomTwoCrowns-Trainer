# Crownwatch · 王国：两位君主辅助工具

> **本仓库是 ofeng486 的本地适配分支（`adapt/new-game-version`），原作者为如言陌雨（Moolmool114），属非原作者发布。**
>
> - 修改版维护者：ofeng486 · GitHub 项目：https://github.com/ofeng486/KingdomTwoCrowns-Trainer
> - 基于原作者如言陌雨（Moolmool114）的 Crownwatch 4.0.0 R165；原作者仓库：https://github.com/Moolmool114/KingdomTwoCrowns-Trainer
> - 下载本分支本地包：[本分支 Releases](https://github.com/ofeng486/KingdomTwoCrowns-Trainer/releases)
> - 当前本分支源码版本：Crownwatch **4.0.2 R180**
> - 原作者署名、版权声明和许可证保持不变；原作者发布链接与作者签名版本仍以原作者为准。
>
> 下方保留原作者 R165 README 的说明文字（功能与许可）；玩家下载和构建入口已改为本分支，支持范围以本分支实际适配为准。

本分支基于 **Crownwatch 4.0.0 R165** 源码，当前适配 Windows x64 Steam **2.5.5（构建 27502081，标准版）**，并保留 2.5.4（27444405）、2.5.3（27314101）等旧构建的绑定；原作者 R165 原版对应 Steam 2.5.2（构建 27257709）。本分支的本地适配已完成经典写入、钱包/容量、战报、国库与界面调整的实机验证；仅按标准版（无 DLC）范围验证。可在本机编译和验证。[源码构建步骤](BUILDING.md) · [游戏更新自助适配](AI-ADAPTATION-PROMPT.md)

[下载玩家版](https://github.com/ofeng486/KingdomTwoCrowns-Trainer/releases) · [图文说明书](source/docs/使用说明书.md) · [从源码运行](BUILDING.md) · [贡献指南](CONTRIBUTING.md) · [游戏更新适配提示词](AI-ADAPTATION-PROMPT.md) · [English](#english)

Crownwatch 是面向 Steam 版《王国：两位君主》的免费 Windows 辅助工具。它在游戏里显示岛屿地图、建筑卡和施工进度，也能按需开启单人辅助功能。软件提供简体中文和英文界面。

## 玩家从这里开始

当前最新已发布包为 [v4.0.2-R180-ofeng486](https://github.com/ofeng486/KingdomTwoCrowns-Trainer/releases/tag/v4.0.2-R180-ofeng486)

1. 从 [本分支 Releases](https://github.com/ofeng486/KingdomTwoCrowns-Trainer/releases) 下载 ZIP，完整解压到同一个文件夹；若 Releases 暂无附件，可按 [构建指南](BUILDING.md) 从 `adapt/new-game-version` 分支自行构建。
2. 启动 Steam 游戏（标准版 2.5.5）和 `KingdomTrainer.exe`。看到软件显示「已连接游戏」，再打开想用的功能。
3. 点软件顶栏「使用说明书」查看带图步骤。遇到问题可进入「故障排查」查看本机检测结果。只想在网页阅读时，也可以打开 [同一份图文说明书](source/docs/使用说明书.md)。

| 想做什么 | 去哪里找 |
| --- | --- |
| 看建筑耐久、升级费用或夜间战报 | 在 HUD 专区打开总开关，再选择想看的内容 |
| 找隐士、传送门或城墙 | 打开小地图，在地图搜索框中输入地点名称 |
| 调整画面与音效 | 可分别调整地图、建筑卡和音效，配置可在「记忆」中导入、导出 |
| 查询游戏更新后的兼容性 | 在「游戏适配」先执行本地检查，再处理仍未匹配的功能 |
| 入手工坊或玩法插件 | 先用新单人存档体验。涉及存档的操作前可在「档案」留一个回档点 |

![岛屿小地图实机效果](source/docs/compatibility/effect-map-located.png)

## 源码与开发资料

- [`source/`](source/) 包含 Python 界面、地图与 HUD、兼容规则、插件框架和 C++／汇编核心。自带用户说明书、诊断图解、字体与音效许可、测试及构建工具。
- [`art/`](art/) 保存四套小地图画风的初版可编辑矢量图。程序实际读取的图标在 `source/assets/map_icons/`。
- [构建指南](BUILDING.md) 从干净环境开始，讲解安装依赖、编译四个原生组件、运行源码和执行测试。
- [项目结构](docs/ARCHITECTURE.md) 说明界面、HUD、规则、原生层和测试分别从哪里入手。
- [贡献指南](CONTRIBUTING.md) 写明提问题、改代码和验证改动的方式。[安全问题与个人信息](SECURITY.md) 说明如何私下反馈。

- [Steam 2.4.6 历史适配归档](history/steam-2.4.6-rev25892/) 收录当时的公开源码检查点和实机核对记录。

## 许可与项目来源

新版 Crownwatch 自有内容依 [PolyForm Noncommercial 1.0.0](LICENSE) 公开源码，保留对商业用途的限制。历史已获得的 MIT 授权继续有效。游戏版权和第三方素材适用各自的权利与许可。见 [许可范围](LICENSE-SCOPE.md)、[署名](NOTICE.md) 和 [第三方许可](THIRD-PARTY-NOTICES.md)。

项目与游戏开发商、发行商无关联。原作者为如言陌雨（Moolmool114），[原作者主页](https://space.bilibili.com/310615592) · [原作者发布页](https://github.com/Moolmool114/KingdomTwoCrowns-Trainer/releases)。本分支维护者为 ofeng486，下载请看 [本分支 Releases](https://github.com/ofeng486/KingdomTwoCrowns-Trainer/releases)。

需要对照旧版功能时，可看 [R49 中英图解](docs/R49-GUIDE.md)。

## English

Crownwatch is a free standalone Windows companion for the Steam edition of *Kingdom Two Crowns*. It adds an island map, in-game HUD, building information cards, and optional single-player gameplay assists. The application supports English and Simplified Chinese.

- [Download the local adaptation package](https://github.com/ofeng486/KingdomTwoCrowns-Trainer/releases) from this fork's Releases; the source targets 64-bit Windows and Steam 2.5.5 (build 27502081) standard edition, retaining the 2.5.4 (build 27444405) bindings. R172 adds ktc-game255 with native layout 7 and fixes the 1x panorama framing to the currently mapped island content instead of blank, not-yet-revealed coast. R173 fixes an R172 crash: four hook signatures with nonzero match offsets were remapped from the wrong address, so free_spend's native bridge executed invalid bytes after save feature-memory restore. R174 makes the 1x panorama follow the single live game camera viewport, matching its pixels-per-world scale through the HUD inset so markers and terrain line up horizontally with the game at windowed and maximized sizes; camera changes invalidate the cached map. R175 superseded that viewport-only default with an anchored warp, but that made the entire map move with the player; R176 removes the warp. The 1x overview is now a fixed map (bounds come only from landmarks/structures/forests, never moving actors). Landmarks and terrain stay at the same pixels while the monarch marker moves along that axis; new buildings/mapped regions update the map when they appear. R177 keeps that static overview at every zoom level as the single base, clears stale pan on each zoom change so >1x follows the centred monarch, and routes pan/focus clamping through the same fitted bounds. R168's off-screen texture path was reported to lag behind gestures. R169 responds immediately: it uses an owned texture for direct wheel and thumb scrolling when available and immediate native scrolling while no texture is ready, without freezing or synthesized catch-up frames. Live resize commits layout and size while the pointer is still down and re-primes the texture for the visible size. R170 fixes R169 losing some UI settings on restart: software/alert sounds, topmost window, HUD visibility and bars, radar, and the hotkey deck are now saved and restored, while the R169 scroll, live-resize, and follow-system theme improvements remain. R170 is a local self-test build only; it has not been pushed or published, and its live feel still needs player validation. Build from the `adapt/new-game-version` branch with [BUILDING.md](BUILDING.md) if you want to inspect it. Extract the ZIP and run `KingdomTrainer.exe` alongside the game. Use the built-in help or try new gameplay features on a separate save.
- [Build the source](BUILDING.md) with 64-bit Python 3.11, the VS 2022 C++ tools, and a Windows SDK. The guide includes steps for Windows and a local test command.
- [Contribute](CONTRIBUTING.md) or [report a security issue privately](SECURITY.md).

New Crownwatch-owned work is released under [PolyForm Noncommercial 1.0.0](LICENSE). Previously granted MIT permissions and separately licensed dependencies retain their terms. [License scope](LICENSE-SCOPE.md) · [Third-party notices](THIRD-PARTY-NOTICES.md)
