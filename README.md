# Crownwatch · 新架构源码预览

[项目首页](https://github.com/Moolmool114/KingdomTwoCrowns-Trainer) · [当前玩家版](https://github.com/Moolmool114/KingdomTwoCrowns-Trainer/releases/latest) · [R165 完整源码](https://github.com/Moolmool114/KingdomTwoCrowns-Trainer/tree/source/r165) · [English](#english)

> —Any attempt to seal off information and knowledge will, in the end, leave those who attempt it battered and bloodied. Only radical open-sourcing can shatter the monopoly of capital.

这个分支公开了 Crownwatch 新架构的三个部分和配套测试。只想玩游戏的朋友，请从[发布页](https://github.com/Moolmool114/KingdomTwoCrowns-Trainer/releases/latest)下载现有玩家版。这里没有新安装包，分支 ZIP 也不能直接运行 Crownwatch。

## 从一次操作看新架构

主窗口用 React 显示页面，通过 pywebview 向 Python 桌面端请求状态。打开钱袋区时，桌面端可以只返回刚展开的区块。切换存档后，旧页面不能继续接收新存档的数据，桌面端会重新发送整页。

| 想了解的问题 | 实际源码 | 可以验证什么 |
| --- | --- | --- |
| 页面上的一个数值变了，需要重发哪些数据？ | [view_delta.py](architecture/view_delta.py) | 同一页面只返回变化的字段和区块。场景、语言、布局顺序等发生变化时，请求完整页面。 |
| HUD 暂时画不出来，什么时候再试？ | [v5_recovery.py](architecture/v5_recovery.py) | 自动模式逐次延长等待时间。手动固定兼容模式时，保持玩家选择。 |
| 工具窗口弹出后，手柄应该控制哪个按钮？ | [controllerNavigation.ts](architecture/controllerNavigation.ts) | 在收到输入的窗口内，优先操作打开的对话框，其次是侧栏和页面。关闭页面时解除监听。 |

### 页面怎样接收变化

[桌面端的比较函数](architecture/view_delta.py)从 `v5_host.py` 原样抽出。调用它之前，桌面端还会核对窗口和上次确认的版本号。函数返回 `None` 表示需要完整页面，返回空的 `fields` 和 `sections` 表示页面内容没有变化。

下面摘自 React 主界面 `LiveApp.tsx`。如果回复抵达时，页面已经更新，界面会放弃这份过期回复并重新读取。其余情况下，没变的区块沿用原对象。

```tsx
if (next.delta) {
  const old=latest.current
  if(!old||base!==revision.current){revision.current="";rerun.current=true;return}
  const {fields,sections}=next.delta
  next.view={...old,...fields}
  if(Object.keys(sections).length)
    next.view.sections=old.sections?.map(s=>sections[s.id]??s)
}
```

### HUD 和输入如何恢复

HUD 只在绘制时检查重试时间。连续失败时，依次等待 4、8、16、32、60 秒，此后每次最多等 60 秒。成功显示一帧后，由绘制端清零计数。这段策略没有单独的后台定时器。

手柄模块接收桌面端的 `crownwatch-pad` 事件。方向键可以调整已选中的滑块或下拉菜单，确认键触发当前按钮。主窗口和独立工具窗口都使用这个模块。实际手柄读取、窗口归属判断和游戏连接由其他模块处理。

## 在本地复验

以下命令从这个分支的仓库根目录运行，无需安装游戏。测试使用虚构的界面状态和浏览器事件，不读取存档。

**界面状态与 HUD**　使用 Python 3.11 标准库，覆盖 9 项检查。[查看测试](architecture/test_architecture.py)

```powershell
python -B -m unittest discover -s architecture -p "test_*.py" -v
```

**手柄导航**　使用 Node.js 22.17 或更新的兼容版本及 Playwright，在浏览器里检查焦点、取消、控件调节和移除监听。测试不会连接实体手柄。[查看测试](architecture/test_controller.cjs)

```powershell
npm install --no-save --package-lock=false playwright@1.62.1
npx playwright install chromium
node --test architecture/test_controller.cjs
```

如果电脑上已经安装 Microsoft Edge，可跳过下载 Chromium，先在当前 PowerShell 窗口设置 `$env:CW_BROWSER_CHANNEL = "msedge"` 再执行测试。

## 公开范围

本次只提供上面列出的源码、代码片段与测试。完整桌面程序、游戏适配核心、构建产物和新的玩家包均未随本次预览发布。仓库根目录原有的构建说明和版本清单对应既有玩家版。新架构何时发布，请以[官方发布页](https://github.com/Moolmool114/KingdomTwoCrowns-Trainer/releases)为准。

Crownwatch 自有贡献沿用 [PolyForm Noncommercial 1.0.0](LICENSE)。请一并阅读[许可范围](LICENSE-SCOPE.md)和[署名声明](NOTICE.md)。

## English

This branch shares three parts of the upcoming Crownwatch desktop app. The Python modules cover incremental view updates and HUD recovery. The TypeScript module routes controller input within the active WebView. The tests above run without the game. They use synthetic data and controller events.

There is no new player build in this preview. Use [Releases](https://github.com/Moolmool114/KingdomTwoCrowns-Trainer/releases/latest) for the current download or [source/r165](https://github.com/Moolmool114/KingdomTwoCrowns-Trainer/tree/source/r165) for the existing R165 source. [License scope](LICENSE-SCOPE.md) · [Notices](NOTICE.md)
