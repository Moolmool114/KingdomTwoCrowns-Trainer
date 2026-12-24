# Crownwatch · 5.0.0 R177 源码

[从源码启动](BUILDING.md)　[做第一次修改](docs/ARCHITECTURE.md)　[查看验证记录](docs/VERIFICATION.md)　[现有玩家版](https://github.com/Moolmool114/KingdomTwoCrowns-Trainer/releases/latest)　[English](#english)

**现在可以从这个分支 Fork 出一套能运行的 Crownwatch。** 新界面、Windows 桌面窗口、前后端通信、HUD 和 Steam 2.5.5 的游戏适配源码都在这里。想做界面，可以用内置样本直接开发。想做游戏适配，可以在本机编译配套组件。

仅想游玩，请从 [R177 发布页](https://github.com/Moolmool114/KingdomTwoCrowns-Trainer/releases/tag/v5.0.0-R177) 下载玩家 ZIP。用源码运行时，窗口会标明「源码版」，配置与正式版分开存放。

R177 让金色鼠标指针跟随 HUD 的可点击区域出现。地图拖动、战报展开和钱袋确认共用这一套显示逻辑，按 Ctrl+M 仍可切换常驻。[查看指针实现](architecture/mouse_pointer.py) · [查看回归测试](architecture/tests/test_hud_cursor.py)

![液态玻璃主题下的 Crownwatch 主界面，左侧是专区和目录，右侧是快捷操作和当前状态](docs/screenshots/home.png)

*本页图片来自这份源码在 Windows 上运行的桌面窗口。画面中的游戏数据由样本提供。*

## 为什么重做 Crownwatch

随着岛屿导航、战报、建筑编辑和开发者工坊陆续加入，玩家在 Crownwatch 里完成的操作也越来越复杂。查看岛屿情报时，可能需要临时调整地图显示。编辑编组时，又需要切回游戏确认现场情况。每次切换都要重新找位置、选对象，就会打断原本的操作。

这次重构的重点，是让玩家在游戏、主窗口和工具窗口之间切换时，始终知道自己在哪里、刚才改了什么、接下来能做什么。

### 让导航和动效共同指明位置

新版将功能归入五个专区，左侧目录随当前专区更新。常用操作、当前状态和热键放在一起，知道功能名称时可以按 **Ctrl + K** 直接搜索。各专区独立保留滚动位置，返回时可以从上次浏览的地方继续。

页面切换的难点在于，内容变化越大，视线越容易失去参照。为此，新版把导航和内容区的动效连在了一起。切换专区时，左侧选中标记从原位置移向目标，右侧页面沿对应方向进入。展开设置时，周围的内容随面板一起移动，刚才点击的标题仍然是辨认位置的依据。

动效的节奏随使用频率调整。从欢迎页进入主界面时，完整的波纹转场为启动过程收尾。日常的切页、展开和拖动则采用更短的过渡，让操作可以随时改变方向。

<table>
<tr>
<td width="265"><img src="docs/screenshots/navigation.gif" width="249" alt="液态玻璃主题下，选中标记从通用区拖至挑战岛专区，再返回通用区"></td>
<td><strong>拖动时预选，松手后切换</strong><br><br>在液态玻璃主题下，按住选中标记可以直接拖到目标专区。经过其他专区时，当前页面保持不变，松手后才切换。这样即使跨过多个专区，也只需要打开一次页面。</td>
</tr>
</table>

调节移动速度时，滑块和倍率数字会同步变化。拖动期间显示「松手应用」，便于在提交前确认数值。下图分别展示了日间和液态玻璃主题下的同一段操作。

![左侧为日间主题，右侧为液态玻璃主题。拖动君主坐骑速度滑块时，倍率随之更新](docs/screenshots/speed.gif)

*两段动图均录自开发版样本窗口，按操作进度回放，用于展示交互过程，不代表实际帧率。*

三种主题共用相同的功能和布局。玩家可以分别设置界面动效和区块波纹，也可以开启「失焦暂停」，在切回游戏后暂停界面动效。

### 让设置与效果同时可见

过去，玩家要记住一串选项，再回游戏里找变化。现在，设置和预览可以并排看。以地图为例，左边选要显示的信息，右边看它们在一座岛上怎么排。开发者也能用同一份样本比较不同布局，无需为了改一个界面反复进入存档。

![日间主题的 HUD 专区，岛屿导航选项与示例地图并排显示](docs/screenshots/map.png)

### 在主窗口和独立工具之间保留编辑进度

工具默认在主窗口里打开。在单屏上可以集中完成一次操作，需要对照游戏画面时，也能把工具单独移出来。主窗口继续显示编辑摘要，收回时可以从原处接着做。两个窗口共用一份数据。

![夜间主题的工坊，单位库与当前编组同时可见](docs/screenshots/workshop.png)

<details>
<summary>看看同一份编组在两个窗口里怎么衔接</summary>

在独立窗口里选好单位，加入编组。

![独立窗口中的编组已有一行、一个单位](docs/screenshots/tool.png)

回到主窗口，右下角能看到相同的数量、单位和落点。点「一键收回」，就回到上图中的编辑界面。

![主窗口保留实时摘要和一键收回入口](docs/screenshots/summary.png)

</details>

## 界面响应与后台性能

要让这些交互在游戏运行期间保持连贯，窗口需要及时响应输入，后台也要持续读取游戏状态。新版由 React 负责页面布局和动效，Python 在独立进程中处理游戏数据。滚动、拖动等本地交互可以先响应，涉及游戏的操作则以后台返回的结果为准。

为了了解这次调整对后台处理速度的影响，我用同一份样本做了两组测试。先把五个专区各打开一次，再来回切换 25 次。随后把通用区全部展开，连续读取 20 次页面状态。

| 后台做的事 | 重构前 | 重构后 |
| --- | ---: | ---: |
| 切换专区并确认已切到目标页，取中位数 | 34.1 毫秒 | 1.5 毫秒 |
| 读取一次展开后的页面状态，取中位数 | 21.4 毫秒 | 4.2 毫秒 |
| 五个专区都打开过一次后，后台进程占用的内存 | 106.7 MiB | 68.7 MiB |

这组数据来自开发期间的 R165 过渡版和 R166，反映的是后台处理时间和内存占用。窗口绘制时间和浏览器渲染进程的内存未计入对比。

### 减少重复刷新

游戏中的人口、建筑状态等信息随时都在变化。主窗口记录上次收到的页面版本，桌面端据此判断哪些内容需要更新。切换岛屿、专区或双方记录不一致时，再传送完整页面。

在此前的 R174 开发版测试中，同一区块展开时，传给界面的数据从约 20 KB 减少到 7 KB，收起时从约 13 KB 减少到 218 字节。两轮测试均确认更新后的内容与完整页面一致。[查看具体数字和复测脚本](docs/VERIFICATION.md#页面更新的数据量)

### 游戏帧率与 HUD 跟随

桌面窗口的响应速度、游戏镜头的流畅度和 HUD 的跟随精度需要分别验证。例如骑马经过城墙时，整个场景出现停顿，需要检查游戏帧时间。如果场景移动平稳，只有血条相对城墙晃动，则需要检查 HUD 读取位置和绘制画面的时机。

新版 HUD 遇到绘制异常时会自动尝试恢复，连续失败后逐步延长重试间隔。玩家也可以手动选择兼容模式。镜头和 HUD 的实际表现仍需在相同岛屿、路线和显示条件下对照测试。

## 游戏更新后的维护与适配

界面开发和游戏适配可以同时进行。开发者可以利用样本检查布局、交互和中英文显示，负责适配的人员则能独立核对游戏文件和原生组件。

如果游戏的变化在现有规则支持的范围内，就有机会单独更新规则。涉及底层接口变化时，仍需更换配套的程序和核心。

等兼容性和性能稳定后，我会把日常改进尽量集中到一起发布，减少大家反复下载和替换文件的次数。影响存档安全或正常使用的问题仍会优先处理。

## 从哪里开始开发

| 你想做的事 | 从这里开始 |
| --- | --- |
| 跑起新界面，试试自己的改动 | [安装与启动](BUILDING.md) · [第一个可运行的修改示例](docs/ARCHITECTURE.md) |
| 改页面、主题或工具窗口 | [React 源码](architecture/frontend/src/) · [桌面入口](architecture/v5_host.py) |
| 了解一次点击怎样得到结果 | [会话与操作](architecture/native_session.py) · [跨进程通信](architecture/native_process.py) |
| 核对游戏版本或改进 HUD | [兼容性配置](architecture/assets/game_binding_families.json) · [原生源码](architecture/trainer_core.cpp) · [测试](architecture/tests/) |
| 复现问题、提交改动 | [验证记录](docs/VERIFICATION.md) · [参与贡献](CONTRIBUTING.md) |

感谢 **Jackof86（[@ofeng486](https://github.com/ofeng486)）** 在项目暂停更新期间，为玩家维护 Steam [2.5.3](https://github.com/ofeng486/KingdomTwoCrowns-Trainer/releases/tag/v4.0.0-R165-ofeng486)、[2.5.4](https://github.com/ofeng486/KingdomTwoCrowns-Trainer/releases/tag/v4.0.1-R166-ofeng486) 和 [2.5.5](https://github.com/ofeng486/KingdomTwoCrowns-Trainer/releases/tag/v4.0.3-R181-ofeng486) 社区适配版。

本分支中 Crownwatch 自有贡献适用 [PolyForm Noncommercial 1.0.0](LICENSE)。请查看[许可范围](LICENSE-SCOPE.md)、[署名声明](NOTICE.md)和[第三方许可](THIRD-PARTY-NOTICES.md)。旧版开发可继续使用 [R165 源码](https://github.com/Moolmool114/KingdomTwoCrowns-Trainer/tree/source/r165)。

## English

This branch contains a runnable Windows development workspace for Crownwatch. It includes the React UI, pywebview host, Python session, HUD and Steam 2.5.5 integration sources. The screenshots show the actual app running with sample data. You can develop the UI without Steam or a C++ compiler, and build the native components locally for game integration.

[Build and run](BUILDING.md#english) · [Architecture](docs/ARCHITECTURE.md) · [Validation](docs/VERIFICATION.md) · [License scope](LICENSE-SCOPE.md). [Download the signed R177 player ZIP](https://github.com/Moolmool114/KingdomTwoCrowns-Trainer/releases/tag/v5.0.0-R177).
