# 本分支发布与更新检查（ofeng486）

本仓库的软件更新检查读取 **`adapt/new-game-version`** 分支根目录的 `version.json`：

- `https://raw.githubusercontent.com/ofeng486/KingdomTwoCrowns-Trainer/adapt/new-game-version/version.json`
- 同一文件的 ghfast、jsDelivr、gcore.jsDelivr、testingcf.jsDelivr 镜像（见 `source/KingdomTrainer.pyw` 的 `CLOUD_UPDATE_URLS` 和 `source/update_config.json`）
- `source/cloud_updates.py` 的允许列表只放行这些更新源，以及 `github.com/ofeng486/KingdomTwoCrowns-Trainer/releases` 下的标签/下载页和 ZIP 资源。

当前源码版本 **`4.0.2 R180`**（Steam 2.5.5 / 27502081 本地适配；R176固定全岛/R177缩放/R178说明/R179置顶精简提示；R180把数字版本从4.0.1升为4.0.2、署名原作者并明确非原作者发布、撤销实验性金币进度牌只保留原版缺币红框与缺少数；保留R173闪退修复和旧绑定）已发布于 [GitHub Releases `v4.0.2-R180-ofeng486`](https://github.com/ofeng486/KingdomTwoCrowns-Trainer/releases/tag/v4.0.2-R180-ofeng486)（源码提交 `a2a81d390bbe1b4923f9eb9a134cc72b22306887`）。当前公开 `version.json` 指向该 Release 的 ZIP 附件、大小与 SHA-256。旧版 [GitHub Releases `v4.0.1-R166-ofeng486`](https://github.com/ofeng486/KingdomTwoCrowns-Trainer/releases/tag/v4.0.1-R166-ofeng486) 保留给仍使用 Steam 2.5.4 的玩家。原作者未来的发布不再作为本分支的更新来源。

## 发布一个新版本

1. **提高程序内的版本号**：修改 `source/KingdomTrainer.pyw` 顶部的 `APP_VERSION`（例如从当前的 `4.0.1` 提高到下一次发布的 `4.0.2`）。`APP_DISPLAY_VERSION` 会与 `BUILD_ID` 一起生成，必须高于旧版，否则更新的程序会一直提示同一个版本。按需同步 `source/assets/crownwatch_version.txt` 的文件版本资源。
2. **先发布，再更新根目录 `version.json`**：至少填 `version`、`revision`、`release_url`、`download_url`、`changelog`；有直接 ZIP 资源时填 `size`、`sha256`。`version` 必须高于旧版；当前已发布版本为 `4.0.2 R180`，tag 为 `v4.0.2-R180-ofeng486`。上一版 `4.0.1 R166` 的 tag 为 `v4.0.1-R166-ofeng486`。在 GitHub Release 与附件可下载后再推送版本声明，避免旧版提示指向不存在的包。
3. **在 GitHub Releases 上传新包**：在本 fork 创建 tag/Release 并上传 ZIP；`download_url` 填本 fork 的 **直接资产地址**（`.../releases/download/<tag>/<文件名>`）或 Releases 页面（`.../releases`）。弹窗的「前往下载新版」会先校验地址，必须属于本 fork 的 Releases。
4. **不要复用作者签名**：本分支的 `version.json` 不带 `signature`（无签名更新源）。更新检查接受无签名元数据；带 `alert_enabled` 的安全公告仍只接受原作者签名的数据。不要把旧签名留在改写过的文件里——会验签失败，整个更新信息被拒绝。
5. **推送 `adapt/new-game-version`**：raw 更新源会立即读到新的 `version.json`。如果以后改了分支名，要同步修改 `source/cloud_updates.py` 的 `FORK_UPDATE_REF` 和允许列表、`source/KingdomTrainer.pyw` 的 `CLOUD_UPDATE_URLS`、`source/update_config.json` 及相关测试。
6. 重新运行测试并打包（`source/tools/build_local.py` 或 PyInstaller 单文件构建），把本地包更新到新版本号。

本分支的本地包是**未签名本地修改版**：软件内标题会显示「本地修改版 · 原作者：如言陌雨（Moolmool114） · 非原作者发布」，`crownwatch-local-build.json` 提供本地构建标识；原作者对其签名发布包的 ECDSA 验签保持不变。
