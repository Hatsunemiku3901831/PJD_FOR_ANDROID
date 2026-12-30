# android

【实，仅电脑】唯一的应用模块是 `app`。在仓库根目录运行 `python -B tools/build.py apk` 生成调试包。正式变体另需[生成工具及签名配置](../docs/SETUP.md)。工作服务由管理器经 Binder 调用，见[内核接口](../docs/formats/kernel.md)。

| 进程 | 内容 | 不许 |
| --- | --- | --- |
| 主进程 | 入口检查、MOD 管理器、设置 | 装载运行层和内核 |
| `:work` | 前台服务，装载 Swift 内核 | 画界面 |
| `:game` | 游戏界面，装载运行层 | 装载内核、改 MOD 库 |

- MOD 规则只在 `modkit/`。这里只传 JSON，不自己判断收不收。
- `DM_*` 开关在装载运行层以前由 Kotlin 设好。
- 清单写 `enableOnBackInvokedCallback="false"`，不然安卓 16 上按返回键会直接结束游戏。
- `:work` 的前台服务按 `dataSync` 运行。收到 `onTimeout` 时取消当前和排队任务，停下服务。系统回调留给安卓 15 及以上的测试机实测。
- 路径只在一处拼。
- 【静】图标经[入口判断](app/src/main/java/dev/pjdfa/game/LaunchRoute.kt)决定切回、启动或提示。长按图标和游戏内「MOD 管理」都进[管理页](app/src/main/java/dev/pjdfa/game/manager/ManagerPage.kt)，分享压缩包到确认页。游戏任务单独保留。
- 【静】`GameActivity` 负责会话生命周期。主进程在游戏停止后检查上次退出和恢复未完成的存档导入。调试包的 `GameProbeActivity` 只接受持有 `android.permission.DUMP` 的调用者，测试存档、成绩和会话都在 `内部/test/`。

进程、入口、存档看[运行层卡](../docs/cards/host.md)，管理器和服务看[管理器卡](../docs/cards/manager.md)。
