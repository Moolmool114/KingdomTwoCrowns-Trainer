# 项目结构

| 改动范围 | 主要入口 | 验证重点 |
| --- | --- | --- |
| 应用启动、游戏连接、主窗口 | `source/KingdomTrainer.pyw`、`source/standalone_runtime.py`、`source/crownwatch_ui/` | 首启确认、界面线程、配置和重连 |
| 游戏 HUD | `source/hud_launcher.py`、`source/hud_motion.py`、`source/hud_viewports.py`、`source/hud_compositor.cpp` | 单人与分屏、镜头跟随、屏幕边缘、开关联动 |
| 小地图和建筑卡 | `source/map_*.py`、`source/building_card_*.py`、`source/garrison_*.py` | 快速定位、分类、拖动、耐久、驻军和施工字段 |
| 游戏版本与规则 | `source/game_*`、`source/official_rules.py`、`source/official_rule_feed.py` | 匹配游戏文件指纹、校验候选规则、保留回退记录 |
| 玩法插件 | `source/gameplay_plugins.py`、`source/crownwatch_plugins.py` | 校验接口、安装与移除、开关和原值恢复 |
| 游戏原生接入 | `source/trainer_core.cpp`、相关 `.h`、`.asm` 与生成文件 | 进程、对象生命周期、原逻辑恢复、数值边界 |
| 首启与诊断 | `source/startup_agreement.py`、`source/diagnostic_*.py`、`source/automatic_diagnostics.py` | 用户选择、诊断脱敏、停用路径 |
| 使用说明与故障图解 | `source/docs/使用说明书.md`、`source/docs/compatibility/`、`source/crownwatch_ui/help_content.py` | 软件内原生窗口与图文内容同步 |

软件界面由 Tk 管理。游戏 HUD 的采集、坐标更新和原生呈现有各自的入口。保持线程职责，界面的点击、键盘、滚动和拖窗应优先于低优先级的预览重画。

规则数据在仓库根目录。应用版本和规则版本独立，已安装客户端可以检查新的签名规则。源码修改会经正常构建和测试，不会在玩家电脑上自动执行。

诊断中继与接收端原型位于 `source/tools/diagnostics_relay/` 和 `source/tools/diagnostics_receiver/`。当前公开版本的客户端自动上报关闭，源码运行无需远端数据库或部署。
