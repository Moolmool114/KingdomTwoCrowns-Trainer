# Crownwatch · 新架构开发版

[从源码启动](BUILDING.md)　[做第一次修改](docs/ARCHITECTURE.md)　[查看验证记录](docs/VERIFICATION.md)　[现有玩家版](https://github.com/Moolmool114/KingdomTwoCrowns-Trainer/releases/latest)　[English](#english)

**现在可以从这个分支 Fork 出一套能运行的 Crownwatch。** 新界面、Windows 桌面窗口、前后端通信、HUD 和 Steam 2.5.5 的游戏适配源码都在这里。想做界面，可以用内置样本直接开发。想做游戏适配，可以在本机编译配套组件。

这次公开的是开发源码。新架构的玩家版仍在测试，现有玩家无需更新。

> —Any attempt to seal off information and knowledge will, in the end, leave those who attempt it battered and bloodied. Only radical open-sourcing can shatter the monopoly of capital.

![液态玻璃主题下的 Crownwatch 主界面，左侧是专区和目录，右侧是快捷操作和当前状态](docs/screenshots/home.png)

*本页图片来自这份源码在 Windows 上运行的桌面窗口。画面中的游戏数据由样本提供。*

## 为什么重做 Crownwatch

最初，Crownwatch 只需要让玩家快速找到几个开关。后来有了岛屿导航、战报、建筑编辑和开发者工坊。大家开始用它观察整个王国，调整画面里的信息，有时还要一边玩，一边反复比较和修改。把这些操作继续塞进一排排按钮，找功能、看结果、接着刚才的进度做下去，都会变得越来越费劲。

这次重做，希望解决三个常见的问题。

### 功能越来越多，怎样更快找到要用的那一个

左侧按玩法分成五个专区。选中专区，下面的目录就换成这一页的内容。常用操作、当前状态和对应热键放在一起，更多选项可以按需展开。知道名字时，按 **Ctrl + K** 就能直接搜索。日间、夜间和液态玻璃共用同一套布局，换主题也不用重新找位置。

### 调完设置，怎样知道它会是什么样子

过去，玩家要记住一串选项，再回游戏里找变化。现在，设置和预览可以并排看。以地图为例，左边选要显示的信息，右边看它们在一座岛上怎么排。开发者也能用同一份样本比较不同布局，无需为了改一个界面反复进入存档。

![日间主题的 HUD 专区，岛屿导航选项与示例地图并排显示](docs/screenshots/map.png)

### 临时去做别的事，怎样保留手头的进度

工具默认在主窗口里打开。在单屏上可以集中完成一次操作，需要对照游戏画面时，也能把工具单独移出来。主窗口继续显示编辑摘要，收回时可以从原处接着做。两个窗口共用一份数据。

![夜间主题的工坊，单位库与当前编组同时可见](docs/screenshots/workshop.png)

<details>
<summary>看看同一份编组在两个窗口里怎么衔接</summary>

在独立窗口里选好单位，加入编组。

![独立窗口中的编组已有一行、一个单位](docs/screenshots/tool.png)

回到主窗口，右下角能看到相同的数量、单位和落点。点「一键收回」，就回到上图中的编辑界面。

![主窗口保留实时摘要和一键收回入口](docs/screenshots/summary.png)

</details>

## 为什么这对后续更新有用

**界面和游戏可以分开改。** React 负责页面和交互，pywebview 把页面放进 Windows 窗口。Python 在独立进程里管理操作、配置和游戏状态。大多数界面修改都能用样本单独验证。游戏更新时，开发者可以先集中核对变化的游戏文件和适配代码。

**操作结果有地方可查。** 主窗口和工具窗口共用同一个会话。后台返回结果后，界面根据当前状态更新。可以确认哪些内容发生变化时，窗口只接收这部分变化。切换页面或场景后，程序重新核对完整状态。这样能减少重复传输，也便于分清一次操作停在了界面、后台还是游戏。

**不同问题可以分别验证。** 页面交互、进程通信、HUD 绘制和游戏版本识别都有各自的测试。以后遇到卡顿，可以把窗口响应、游戏帧时间和 HUD 跟随分开测。实际游戏的流畅度仍要在相同场景下对照，不能从截图或编译结果推断。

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

[Build and run](BUILDING.md#english) · [Architecture](docs/ARCHITECTURE.md) · [Validation](docs/VERIFICATION.md) · [License scope](LICENSE-SCOPE.md). The current [player download](https://github.com/Moolmool114/KingdomTwoCrowns-Trainer/releases/latest) is unchanged.
