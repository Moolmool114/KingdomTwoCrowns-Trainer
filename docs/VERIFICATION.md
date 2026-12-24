# 开发分支验证记录

## 5.0.0 R177 · 2026 年 12 月 24 日

适配 Windows x64 Steam 2.5.5（构建 27502081）。这轮重点测试玩家看到的金色鼠标指针在何时出现、何时让位，以及正式版和源码版能否独立运行。

| 检查 | 结果 |
| --- | --- |
| 从准备发布的 Git 文件取出干净工程 | 按锁文件安装依赖，编译主界面和独立工具页。Edge 的 4 项前端检查通过，样本窗口显示「5.0.0 R177 · 源码版」，可切到 HUD 专区 |
| 未提供本地游戏文件、未编译原生组件 | 开发工程的 Python 测试有 78 项通过、17 项跳过 |
| 编译并指定本机 Steam 2.5.5 目录 | 四个原生组件配套检查通过。84 项通过、11 项因缺少精确匹配的旧游戏文件跳过。2.5.5 专项单独执行时 10 项通过 |
| 临时指针 | [6 组回归](../architecture/tests/test_hud_cursor.py)检查不同地图样式、缩放、折叠、分屏、弹窗、关闭和常驻。地图使用实际绘制代码，事件及角色数据为样本 |
| 作者侧的发行检查 | 隔离桌面通过 1,545 项原有 HUD 检查。解压签名包核对 279 个程序模块和 19 个前端文件。走查 5 个专区的 26 个分组和 10 个工具页 |
| 窗口与点选 | 发行包内的 HUD 组件可创建不激活、点击穿透的指针窗口。隔离桌面无法获取真实前台和鼠标位置，另用相同绘制源码和模拟输入核对 24 个情形，包括边界、点击转存、移出、切换前台和防止双指针 |

上述检查没有操作游戏存档。窗口与模拟输入验证无法覆盖实际战役、全屏切换、不同鼠标驱动和游戏内帧时间。若发现指针行为异常，请附游戏版本、窗口模式、HUD 开关、Ctrl+M 状态，以及鼠标经过的位置。

### 如何复测

按[构建指南](../BUILDING.md)进入开发环境。在 architecture 目录执行以下命令，分别检查临时鼠标、整个开发工程和已安装的游戏文件。

~~~powershell
.\.venv\Scripts\python.exe -m pytest -q tests/test_hud_cursor.py
.\.venv\Scripts\python.exe -m pytest -q -rs test_architecture.py tests
.\.venv\Scripts\python.exe -m pytest -q -rs tests/test_game255_compatibility.py
~~~

把 CROWNWATCH_GAME_DIR 指向自己的 Steam 游戏目录即可运行最后一项的本机文件检查。原有性能对照保留在下方，数据来自当时的版本。

## R174 历史验证

**Crownwatch 5.0.0 R174 源码版** · Windows x64 · Steam 2.5.5（27502081）

本次验证从 [工程提交 2fc2c0d](https://github.com/Moolmool114/KingdomTwoCrowns-Trainer/commit/2fc2c0dd096399063891a49b3639dd25e9409923) 重新克隆，使用独立的 Python 3.11.9 虚拟环境和 Node.js 22.17.1。源码和截图之外的本机产物均留在测试环境。复验命令见[构建指南](../BUILDING.md)。

## 可独立复验的结果

| 阶段 | 实际观察 |
| --- | --- |
| 纯源码安装 | 从依赖文件和 npm 锁文件安装，TypeScript 检查及 Vite 构建通过，生成主窗口和独立工具页 |
| 未编译游戏组件、未指定游戏目录 | Python 66 项通过，17 项因缺少对应游戏文件或本地测试组件而跳过 |
| Edge 浏览器 | 4 项通过，覆盖弹窗焦点、取消关闭、方向键编辑及卸载输入监听。这里使用模拟输入，未连接实体手柄 |
| 本地编译 | 四个组件编译、加载和配套检查通过。主程序按构建号定位到校验一致的核心，17 个预期接口均可找到 |
| 编译后指定 2.5.5 安装目录 | Python 72 项通过，0 项失败。另有 11 项分别需要 2.5.3 或 2.5.4 的原始游戏文件，未运行 |
| 单独复跑 2.5.5 专项 | [10 项通过](../architecture/tests/test_game255_compatibility.py)，已计入上一行。包括安装文件识别、工坊登记、战报适配数据和钱袋档位配置等检查 |

以上 Python 测试是同一套测试在不同环境下的结果，不能相加。2.5.5 专项包含文件核对与模拟对象测试。它没有向正在运行的游戏发送操作。

在隔离目录里运行正常的 `ProcessHooker` 构造函数时，程序从 `runtime_components/webview-game255-20261220-r174/` 加载了本地编译的核心。没有连接游戏进程。以下是组件自检和 Python 测试的输出节选。

~~~text
webview-game255-20261220-r174: core matched, 17 exports available
hud_positions.dll: OK
hud_compositor.dll: OK
ui_wave.dll: OK
72 passed, 11 skipped in 6.85s
~~~

## 桌面窗口实际走过的流程

1. 在没有编译原生组件的干净副本里启动 `--sample`，从欢迎页进入主界面，切换日间、夜间、液态玻璃。液态玻璃进入 WebGL 2 渲染路径，测试使用软件渲染。
2. 打开 HUD 专区，依次查看显示卡片、岛屿情报和[地图预览](screenshots/map.png)。
3. 在工坊读取样本清单，打开[独立工具窗口](screenshots/tool.png)，将一只小魔物加入编组。[主窗口摘要](screenshots/summary.png) 显示同一条记录。收回后[内嵌编辑区](screenshots/workshop.png) 仍显示 1 行、1 个。
4. 完成本机编译后，用独立的空配置运行正常入口，进入首次设置，首屏没有「跳过」。到此结束，保留玩家自行阅读协议和进入游戏的步骤。
5. 应用[练习补丁](examples/sample-version.patch)，重新构建并从桌面窗口确认「样本 2.5.5」，再反向应用补丁，核对无源码差异并重新构建。

## 页面更新的数据量

用同一个中文样本，在「通用与基础辅助」的 8 个区块中展开、收起「人口与远程补给」，重复两轮。每次都用同一份操作后的页面状态，对比发送整页和仅发送变化部分。两轮得到相同的字节数，将变化合并回上一页后，结果逐项等于完整页面。

| 操作 | 整页 JSON | 变化部分 JSON | 减少 |
| --- | ---: | ---: | ---: |
| 展开 | 20,018 字节 | 7,017 字节 | 64.9% |
| 收起 | 13,219 字节 | 218 字节 | 98.4% |

统计的是桌面端给主界面准备的页面内容，按紧凑 UTF-8 JSON 计算，未计入通信外层字段。后台仍要生成状态。这里没有比较旧版软件，也没有测量网络流量、内存或游戏帧率。

<details>
<summary>复测脚本（在 architecture 目录用项目虚拟环境运行）</summary>

~~~python
import json
from native_process import NativeProcess
from view_delta import delta_view
def size(obj):return len(json.dumps(obj,ensure_ascii=False,separators=(',',':')).encode())
e=NativeProcess(sample=True)
try:
 a=e.request('state',wait=15)['view']
 assert a['sample'] and a['active']=='general'
 for flag in [True,False,True,False]:
  assert e.request('fold',dict(id='supply',open=flag))['accepted']
  b=e.request('state')['view']
  d=delta_view(a,b)
  restored={**a,**d['fields'],'sections':[d['sections'].get(s['id'],s) for s in a['sections']]}
  assert restored==b
  print(flag,len(b['sections']),size(b),size(d),list(d['sections']),list(d['fields']))
  a=b
finally:
 e.request('close');e.process.wait(timeout=9)
~~~

</details>

## 仍需实机验证的部分

没有用这份公开构建进入玩家存档。游戏连接后的实际操作、跨岛恢复、分屏、各战役表现以及镜头和 HUD 的帧时间需要另做实机测试。仓库中 [HUD 清单](../architecture/docs/HUD_Game255_27502081.json) 保留的历史资料也应按各自游戏版本理解。

Vite 对超过 500 kB 的前端代码块给出了体积提示。对首次加载速度或流畅度的判断需要实测，本次没有给出性能增幅。一次隔离窗口退出时，pywebview 报告测试临时目录已不存在。重开样本和正常入口均通过。
