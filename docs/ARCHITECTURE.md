# 接手 Crownwatch 的第一处改动

先按 [构建指南](../BUILDING.md) 跑一次样本。工程目录是 [architecture](../architecture/)，下面提到的源码路径都从这里算起。

## 让窗口显示它正在模拟哪个游戏版本

在不同版本之间切换适配代码时，很容易把软件版本和游戏版本混在一起。这个练习让顶栏在「样本」后面显示当前模拟的游戏版本。数据从 Python 的样本配置传到 React，演示时无需安装游戏，也不修改正常连接时的状态。

![示例补丁生效后，左侧是软件版本，旁边是样本游戏版本](screenshots/sample-version.png)

关掉已有窗口。回到仓库根目录，在没有其他改动的练习分支里执行下面几行。可以先打开[示例差异](examples/sample-version.patch)看它改了什么。

```powershell
git apply --check docs/examples/sample-version.patch
git apply docs/examples/sample-version.patch
npm.cmd --prefix architecture/frontend run build
.\architecture\.venv\Scripts\python.exe architecture\v5_host.py --sample
```

进入主界面后，顶栏应显示「样本 2.5.5」。运行 `git diff` 可以看到两处修改。

1. [native_session.py](../architecture/native_session.py) 的 `Session.snapshot` 读取当前样本选用的版本配置，只在样本模式返回 `sampleGame`。
2. [LiveApp.tsx](../architecture/frontend/src/LiveApp.tsx) 的 `Snapshot` 声明这个可选字段。顶栏把它放在「样本」旁边。字段缺失时仍能显示原有标签。

版本号由[兼容性配置](../architecture/assets/game_binding_families.json)提供。试着读一读 [native_preview.py](../architecture/native_preview.py) 选择样本的地方，想一想自己要加的字段应该由哪一层提供。

要撤回这个练习，关闭窗口，在仓库根目录执行以下命令。若你已经继续修改了同一段代码，先看差异再处理。

```powershell
git apply --reverse --check docs/examples/sample-version.patch
git apply --reverse docs/examples/sample-version.patch
npm.cmd --prefix architecture/frontend run build
```

## 一次操作从哪里来，又回到哪里

以进入 HUD 专区为例。主窗口发送 `tab`，目标是 `overlays`。后台切换页面后，窗口再读一次 `state`，从返回值中的 `active` 和 `sections` 确认当前页面与可以展示的内容。[跨进程测试](../architecture/tests/test_session.py) 走的正是这条路。它还会展开 HUD 区块、检查结果并正常退出。

| 需要改什么 | 主要文件 | 验证方法 |
| --- | --- | --- |
| 页面、导航、主题 | [main.tsx](../architecture/frontend/src/main.tsx) · [LiveApp.tsx](../architecture/frontend/src/LiveApp.tsx) · [组件目录](../architecture/frontend/src/components/) | 样本切换中英文、明暗主题和窗口大小，检查键盘操作 |
| 独立工具与主窗摘要 | [ToolSurface.tsx](../architecture/frontend/src/ToolSurface.tsx) · [v5_host.py](../architecture/v5_host.py) | 弹出后编辑，再收回，检查摘要和选择是否一致 |
| 窗口与通信 | [desktop_shell.py](../architecture/desktop_shell.py) · [native_process.py](../architecture/native_process.py) | 调整窗口、快速切页、关闭并检查子进程退出 |
| 状态、操作和结果 | [native_session.py](../architecture/native_session.py) · [native_view.py](../architecture/native_view.py) · [view_delta.py](../architecture/view_delta.py) | 测正常返回、超时、重复点击和过期页面 |
| 原有功能与偏好 | [domain.py](../architecture/domain.py) · [crownwatch_ui](../architecture/crownwatch_ui/) · [v5_profiles.py](../architecture/v5_profiles.py) | 检查设置、冲突、重启和明确关闭 |
| HUD 数据与绘制 | [hud_motion.py](../architecture/hud_motion.py) · [hud_viewports.py](../architecture/hud_viewports.py) · [hud_compositor.cpp](../architecture/hud_compositor.cpp) · [v5_recovery.py](../architecture/v5_recovery.py) | 先做离线绘制测试，实机再分别测镜头移动、HUD 相对位移和帧时间 |
| 游戏识别与适配 | [game_compatibility.py](../architecture/game_compatibility.py) · [2.5.5 测试](../architecture/tests/test_game255_compatibility.py) · [原生核心](../architecture/trainer_core.cpp) | 先核对实际安装文件，重新编译，按战役和场景验证 |

### 为什么还会看到旧控件的名字

Windows 窗口里实际显示的是 React 页面。原来的功能模块仍保留了大量控件状态、规则和回调。[cwmodel.py](../architecture/cwmodel.py) 在后台承接这些状态，[native_view.py](../architecture/native_view.py) 把它们整理成页面能读取的数据。重做显示方式时可以沿用已有的功能判断。阅读源码时，可以先从一个按钮追到对应回调，再判断要改页面、后台规则还是游戏适配。

### 怎样避免把操作做两次

保持一个会话处理同一份状态。主窗口和独立窗口都通过桌面端发请求。操作返回待确认时，先查看回执和下一次状态读取的结果。修改有副作用的动作时，为超时、重复提交、切岛和失效对象写测试，并确认在界面上能看出结果。

### 怎样判断测试证明了什么

样本可以证明界面和通信是否连通。文件检查可以确认识别的是哪个游戏构建。要证明一次游戏操作真的生效，还需要在可恢复的测试存档里观察前后变化，核对关闭和重进后的结果。不同层的证据请分开记录。

[验证记录](VERIFICATION.md) · [返回项目介绍](../README.md)
