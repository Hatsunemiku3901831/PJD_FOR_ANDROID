# android

【实】唯一的应用模块是 `app`。在仓库根目录运行 `python -B tools/build.py apk`。主进程显示检查结果，通过后才打开独立横屏游戏任务。工作服务目前为空。下表给出各进程最终的分工。

| 进程 | 内容 | 不许 |
| --- | --- | --- |
| 主进程 | 入口检查、MOD 管理器、设置 | 装载运行层和内核 |
| `:work` | 前台服务，装载 Swift 内核 | 画界面 |
| `:game` | 游戏界面，装载运行层 | 装载内核、改 MOD 库 |

- MOD 规则只在 `modkit/`。这里只传 JSON，不自己判断收不收。
- `DM_*` 开关在装载运行层以前由 Kotlin 设好。
- 清单写 `enableOnBackInvokedCallback="false"`，不然安卓 16 上按返回键会直接结束游戏。
- `:work` 的前台服务要处理 `onTimeout`，按取消收尾。
- 路径只在一处拼。

进程、入口、存档看[运行层卡](../docs/cards/host.md)，管理器和服务看[管理器卡](../docs/cards/manager.md)。
