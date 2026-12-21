# Crownwatch · 新架构开发版

[从源码启动](BUILDING.md)　[做第一次修改](docs/ARCHITECTURE.md)　[查看验证记录](docs/VERIFICATION.md)　[现有玩家版](https://github.com/Moolmool114/KingdomTwoCrowns-Trainer/releases/latest)　[English](#english)

**现在可以从这个分支 Fork 出一套能运行的 Crownwatch。** 新界面、Windows 桌面窗口、前后端通信、HUD 和 Steam 2.5.5 的游戏适配源码都在这里。想做界面，可以用内置样本直接开发。想做游戏适配，可以在本机编译配套组件。

这次公开的是开发源码。新架构的玩家版仍在测试，现有玩家无需更新。

> —Any attempt to seal off information and knowledge will, in the end, leave those who attempt it battered and bloodied. Only radical open-sourcing can shatter the monopoly of capital.

![液态玻璃主题下的 Crownwatch 主界面，左侧是专区和目录，右侧是快捷操作和当前状态](docs/screenshots/home.png)

*本页图片来自这份源码在 Windows 上运行的桌面窗口。画面中的游戏数据由样本提供。*

## 为什么重做 Crownwatch

最初，Crownwatch 只需要让玩家快速找到几个开关。后来有了岛屿导航、战报、建筑编辑和开发者工坊。大家开始用它观察整个王国，调整画面里的信息，有时还要一边玩，一边反复比较和修改。把这些操作继续塞进一排排按钮，找功能、看结果、接着刚才的进度做下去，都会变得越来越费劲。

我自己觉得，判断这次重做有没有用，最简单的办法是看第二次操作。第一次找到一个功能，花一点时间熟悉很正常。第二次回来，还要不要重新找位置、重新选对象、重新摆窗口？

### 功能越来越多，怎样更快找到要用的那一个

左侧按玩法分成五个专区。选中专区，下面的目录就换成这一页的内容。常用操作、当前状态和对应热键放在一起，更多选项可以按需展开。知道名字时，按 **Ctrl + K** 就能直接搜索。日间、夜间和液态玻璃共用同一套布局，换主题也不用重新找位置。

比如你正在工坊里排编组，临时想去看一眼岛屿情报。看完再切回来，工坊会记住刚才滚到的位置。每个专区各记各的，来回切换也不用一直往下翻。页面很长时，滚动条上的标记还能帮你找到章节和搜索结果。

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

## 为什么连动效也值得重新做一遍

大家看到的可能只是点一下，面板展开了，画面上掠过一道波纹。旧版为了做出这一下，得先记住展开前的画面，等控件排好位置，再拿到展开后的画面，最后交给专门写的程序把两幅画面接起来。还得考虑窗口缩放了怎么办，动画播到一半，你又点了别的地方怎么办。

做动效时，体积也很容易超出想象。拿当时参考过的 Waves at Home 波纹制作流程来说，光是把一段动画逐帧存成图片，临时目录就可能占到约 1 GB。这部分空间用在制作视频的过程中。软件里的交互动效会根据当下的画面实时生成，大家不用为这段效果下载整套图片。

新版把更多动效放回了界面本身。打开面板，下面的内容跟着让出位置。切换专区，选中标记跟着移动。液态玻璃主题下，拖动滑块时，高光也跟着手柄走。窗口宽一点、窄一点，或者界面从中文切成英文，控件都会按现在的位置和大小来画。以后再改一张卡片，动效也能跟着新的排版走。

当然，有时候大家就想安安静静地玩游戏。所以「界面动效」「区块波纹」「失焦暂停」分开保留。喜欢普通的展开和收起，可以只关波纹。希望切回游戏后少做些后台绘制，就打开失焦暂停。

## 用起来到底快了多少

我最在意的是，点完一个地方，下一步能不能马上接着做。以前页面越复杂，要跟着检查、更新的控件就越多。所以我想知道，等大家把常用的页面都打开过一遍，再来回切换时，后台到底要忙多久。

重做过程中，我用同一份样本，让早期接入新界面的后台和重构后的后台做了一遍相同的操作。先把五个专区各打开一次，再来回切换 25 次。另一次把通用区全部展开，连续读取 20 次页面状态。

| 后台做的事 | 重构前 | 重构后 |
| --- | ---: | ---: |
| 切换专区并确认已切到目标页，取中位数 | 34.1 毫秒 | 1.5 毫秒 |
| 读取一次展开后的页面状态，取中位数 | 21.4 毫秒 | 4.2 毫秒 |
| 五个专区都打开过一次后，后台进程占用的内存 | 106.7 MiB | 68.7 MiB |

这是开发期间 R165 过渡版和 R166 的一次后台对照。它能说明处理这些操作少花了多少时间。窗口把画面画出来还要时间，表里也没算浏览器渲染进程的内存。大家实际用到的新版会有多快，还是要看正式版整套软件的表现。

### 页面一直在更新，为什么不用一直重画整页

想象一下，你正在往下翻设置，这时游戏里的人口变了。你需要看到的是新的数字，手里的滚动和刚才选中的东西都应该留在原处。

现在界面负责处理输入和显示，后台单独读取游戏状态。主窗口记得自己收到了哪一版内容。能对上时，桌面端只把变化的部分交给它。要是中间换了岛、切了专区，或者两边的记录对不上，就重新取一份完整内容。

我又在这次公开的开发版上测了两轮。同一个区块，展开时传给界面的数据从约 20 KB 降到 7 KB，收起时从约 13 KB 降到 218 字节。两轮都把结果逐项核对过，显示需要的数据一项也没少。[查看具体数字和复测脚本](docs/VERIFICATION.md#页面更新的数据量)

### 那游戏里的镜头和 HUD 呢

这两件事得单独看。骑马跑过一排城墙，树和城墙一起一卡一卡地往后退，要看游戏每一帧花了多长时间。如果城墙移动很顺，只有上面的血条在晃，就要看 HUD 读到的位置和画出来的位置能不能跟上同一帧。

新版把桌面窗口和游戏里的 HUD 分开处理。遇到绘制异常，HUD 默认会尝试恢复。连续失败时会把重试间隔拉长，也可以手动切到兼容模式。至于跑图时能稳多少，还得在同一座岛、同一路线、同样多的显示项下实测。上面的切页数据回答不了这个问题。

## 以后游戏更新了，还得重新下载吗

以前改界面和跟进游戏更新常常挤在一起。现在做界面的人可以直接打开样本，改排版、试手柄、检查中英文。做游戏适配的人可以同时核对新的游戏文件，检查哪些功能还能沿用，哪些需要重新适配。遇到问题，也更容易把出错的那一步单独拿出来复现。

对玩家来说，如果变化在现有程序支持的规则范围内，就有机会只更新规则。要是游戏改了底层接口，仍然得换配套的程序和核心。这个区别也决定了哪些修复能直接送到旧版，哪些要等新版本。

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
