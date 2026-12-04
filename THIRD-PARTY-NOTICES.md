# 第三方素材和依赖

项目许可只适用于 [许可范围](LICENSE-SCOPE.md) 中可由项目作者授权的内容。保留下列第三方原许可、版权和出处。

| 随源码附带的材料 | 许可与出处 |
| --- | --- |
| 界面短音效 | UI SFX，CC0 1.0。源文件和转换后音频的摘要见 [`sources.json`](source/assets/ui_sounds/sources.json)，[许可原文](source/assets/licenses/ui-sfx-audio-CC0.txt)。 |
| 部分功能提示音 | `source/assets/cue_inputs/` 的 CC0 输入按 [这份清单](source/assets/cue_inputs/sources.json) 记录来源。项目用 `source/tools/generate_function_cues.py` 生成使用的短音效。 |
| 建筑信息卡字体 | Noto Sans SC、Noto Serif SC、ZCOOL QingKe HuangYou、ZCOOL KuaiLe、JetBrains Mono 和 TakWolf 的 Fusion Pixel，均附 [SIL Open Font License 1.1 文本及来源](source/assets/building_cards/fonts/)。 |
| 拼音数据 | pypinyin 上游 MIT 声明见 [保留的许可](source/assets/licenses/pypinyin.txt)。 |
| Markdown 解析器许可 | markdown-it-py 和 mdurl，通过 PyPI 安装，仓库保留 [markdown-it-py MIT](source/assets/licenses/markdown-it-py.txt)、[markdown-it MIT](source/assets/licenses/markdown-it.txt) 和 [mdurl MIT](source/assets/licenses/mdurl.txt) 通知。 |
| 游戏画面 | 操作图解使用实机截图。游戏内容、名称及相应权利归其权利方。 |

运行时依赖的版本见 [requirements-runtime.txt](source/requirements-runtime.txt)。其中 Pillow、psutil 和 pywin32 通过 Python 包索引安装，使用各自附带的许可。开发工具在 [requirements-development.txt](source/requirements-development.txt) 中另列。Visual Studio 和 Windows SDK 由微软分发。

界面区块波纹的视觉参考来自 [Waves at Home](https://www.jamescamarota.com/skills/waves-at-home/)。本项目用自己的 DirectComposition 播放器和 HLSL 着色器实现。地点分类的历史参考包括 Kingdom Advisor，相关参考在 `source/map_site_catalog.py` 中标明。

公开源码里的像素字体按所附许可提供。另可使用自己按 [Zpix 上游条件](https://github.com/SolidZORO/zpix-pixel-font) 取得的字体，将 `zpix.ttf` 放入 `source/`。源程序会按原有的字体选择逻辑加载它。
