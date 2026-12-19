# Crownwatch · 王国：两位君主辅助工具

> **本仓库是 ofeng486 的本地适配分支（`adapt/new-game-version`），原作者为如言陌雨（Moolmool114），属非原作者发布。**
>
> - 修改版维护者：ofeng486 · GitHub 项目：https://github.com/ofeng486/KingdomTwoCrowns-Trainer
> - 下载本分支本地包：[本分支 Releases](https://github.com/ofeng486/KingdomTwoCrowns-Trainer/releases)
> - 基于原作者如言陌雨（Moolmool114）的 Crownwatch 4.0.0 R165；原作者仓库：https://github.com/Moolmool114/KingdomTwoCrowns-Trainer
> - 当前本分支源码版本：Crownwatch **4.0.2 R180**（本地适配版，原作者：如言陌雨/Moolmool114，非原作者发布；R180把数字版本从4.0.1升到4.0.2并统一署名措辞；撤销R179实验性的“还需N”进度牌，只保留原版缺币时缺失尾部红框与“×缺少数”；保留R179精简置顶的「?」帮助、R177缩放、R176固定全岛、R173闪退修复；已发布 [GitHub Release v4.0.2-R180-ofeng486](https://github.com/ofeng486/KingdomTwoCrowns-Trainer/releases/tag/v4.0.2-R180-ofeng486)）。
> - 本分支修改：对Steam 新版本的适配。
> - 软件内更新检查：读取本分支的 [version.json](https://raw.githubusercontent.com/ofeng486/KingdomTwoCrowns-Trainer/adapt/new-game-version/version.json)，下载地址指向本分支 Releases。发布新版本时按 [本分支发布说明](RELEASING_FORK.md) 同步提高版本号并更新该文件。
> - 原作者署名、版权声明和许可证保持不变；原作者发布链接与作者签名版本仍以原作者为准。
>
> 下方保留原作者 R165 README 的说明文字（功能与许可）；玩家下载和构建入口已改为本分支，支持范围以本分支实际适配为准。

本分支基于 **Crownwatch 4.0.0 R165** 源码，当前适配 Windows x64 Steam **2.5.5（构建 27502081，标准版）**，并保留 2.5.4（27444405）、2.5.3（27314101）等旧构建的绑定；原作者 R165 原版对应 Steam 2.5.2（构建 27257709）。本分支的本地适配已完成经典写入、钱包/容量、战报、国库与界面调整的实机验证；仅按标准版（无 DLC）范围验证。可在本机编译和验证。[源码构建步骤](BUILDING.md) · [游戏更新自助适配](AI-ADAPTATION-PROMPT.md)

[下载玩家版](https://github.com/ofeng486/KingdomTwoCrowns-Trainer/releases) · [图文说明书](source/docs/使用说明书.md) · [从源码运行](BUILDING.md) · [贡献指南](CONTRIBUTING.md) · [游戏更新适配提示词](AI-ADAPTATION-PROMPT.md) · [English](#english)

Crownwatch 是面向 Steam 版《王国：两位君主》的免费 Windows 辅助工具。它在游戏里显示岛屿地图、建筑卡和施工进度，也能按需开启单人辅助功能。软件提供简体中文和英文界面。

## 玩家从这里开始

本分支当前基于 **Crownwatch 4.0.0 R165**，适配 Windows x64 Steam **2.5.5（构建 27502081）标准版**；DLC 专属功能未在本分支验证。R172 适配了游戏自动更新后的 2.5.5（新增 ktc-game255 与原生布局 7，重建控制/写入/战报/HUD 合同），并修复 1× 全岛概览按含空白海岸的世界边界取景导致已映射内容挤在左侧、右侧大段留白的问题；现在概览按当前已映射地点与森林取景，标记仍按同一世界坐标线性投影。R173 修复了 R172 新签名映射的一个严重回归：4 个带非零 match_offset 的 hook 被错误地从偏移后的位置匹配，导致免费消费的原生桥接跳入无效字节，加载存档并自动恢复功能后游戏访问冲突闪退；现在这 4 个 hook 指向真实函数入口且原字节正确。请勿继续使用 R172 包。R174 根据实机反馈进一步调整1×像素全景：不再用已映射内容范围压缩取景，而按单个游戏镜头视口（cam_x/cam_w）投影到HUD内侧可用宽度，标记、地形与游戏世界同一水平像素坐标；窗口化与最大化随镜头更新。R173 的原生闪退修复保留。R175 采纳“全岛与角色对齐都要”的反馈：恢复R173的内容范围全岛地标，不再默认只显示镜头局部；对每个地标/地形用“玩家左侧映射到HUD左段、右侧映射到右段”的连续分段投影，君主像素严格等于游戏实景人物像素。整岛仍同时可见；因全岛跨度远大于游戏视野，非君主地标保留世界顺序但不是与游戏1:1比例。R176根据用户反馈移除该默认锚定变形：全岛地图固定不动（bounds只由地标/建筑/森林等静态内容确定，不再包含玩家、伙伴、单位、隐士等移动角色），君主标记在固定地图上按真实坐标移动；走出已映射范围时先停在边缘，新建筑或新揭示区域才更新/重新取景。R173闪退修复保留。R177 修复缩放：此前1×用已映射内容范围，而>1×暗中换回原始世界范围，1×/1.25×/1.5×等步进不成真正倍数；且放大时切换倍率不清除旧的手动拖动中心，会让4×等倍率围绕旧位置偏移。现在全部倍率乘同一静态范围，每次缩放重置为跟随玩家居中，拖动/搜索中心也按同一范围钳制。1×仍是整岛固定总览，标尺指示岛上真实世界位置而不是必须居中；>1×才跟随玩家居中。R178 将默认建议1×看全岛、2×约半座岛看人物附近、4×约四分之一及切档会重置跟随写入使用说明书并重新生成HTML；旧版Tk界面与新版crownwatch_ui的缩放控件旁都增加「?」按钮，鼠标移入或键盘聚焦显示相同说明。R179再把悬停文案精简为3行、窗口内换行定位并置顶，避免文字在后层或被主窗口挡住；R179曾试加金币槽上方“还需 N”进度牌，R180按用户要求撤销，只保留原版缺币时缺失尾部红框与“×缺少数”。R180将数字版本从4.0.1提升到4.0.2（构建号R180），署名说明统一为原作者如言陌雨（Moolmool114）、非原作者发布。当前最新已发布包为 [v4.0.2-R180-ofeng486](https://github.com/ofeng486/KingdomTwoCrowns-Trainer/releases/tag/v4.0.2-R180-ofeng486)；旧版 [v4.0.1-R166-ofeng486](https://github.com/ofeng486/KingdomTwoCrowns-Trainer/releases/tag/v4.0.1-R166-ofeng486) 保留给2.5.4玩家。R168 的离屏纹理方案在实际操作中会出现等待和不跟手；R169 改为立即响应：有可用纹理时滚轮和拖动直接跟随画面，纹理尚未就绪时立即使用原生滚动，不再冻结或补帧；拖动窗口边框时实时提交布局和尺寸，并在可见尺寸稳定后重新准备纹理。R170 修复了 R169 中部分界面设置重启后丢失的问题：软件音效、警报音效、窗口置顶、HUD 总开关与各显示条、雷达和快捷键面板等设置会保存，并在下次启动时恢复；R169 的滚动、实时缩放和跟随系统主题改进保留。R170 仅作为本地修复自测包构建，尚未推送或发布；公开 `version.json` 暂不自指本地包。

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
