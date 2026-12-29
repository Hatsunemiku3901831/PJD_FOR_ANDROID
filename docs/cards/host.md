# 运行层与启动（host）

**范围** 进程、入口、模块装载、观察门、读游戏镜像、输入、存档、前后台、影片播放端、自动演奏。

**现状** 【实】日版调试包在 Mate X3 上以 1280×720 连续冷启动三次到选曲。《Yellow》能进入演奏，声卡回调有对应曲目的信号，未现场听音。新观察门和菜单接口用独立程序验证。旧工程数据单独标注。

出处：`R/` = 本机 `local/research/`，`旧/` = 旧工程 `96b04b0`。

## 已定结论

**装载**
- 【实，旧工程】日版 1.0.9 的 `main` 和美版 1.0.6 的 build ID 相同。subsdk2 和 sdk 的 ID 也相同，要分开装。（`旧/docs/cards/host.md`）
- 【静】上游的改写器遇到两份登记了同一 build ID 的配置就停。所以美版配置不导入，只把它修影片卡死的 4 处抄进日版配置，强制 1440p 的那处不抄。
- 【静】日版配置放在运行层外面，用 `DM_GAMES_DIR` 指过去。外部改写用 `DM_PATCHES_EXTRA` 传，仅允许 CUTS。新观察门另经 `EXT_HOOKS` 传入。（`patch_nso.py` 的 `load_patches`）
- 【静】`DM_*` 开关由 Kotlin 在装载 `.so` 以前用 `Os.setenv` 设，不改上游的 `settings.tsv`。外部目录里遗留的 `env.txt` 会盖掉同名开关，正式版不许读它。（`R/nx2android.md` 第 3 节）

**观察门**
- 【实】上游 `obs` 仍由 `gate_obs_set` 分派，只读。`hook` 独立占用 0 到 255 号门，同号可以并存。由 [hooks.py](../../pjd/hooks.py) 将登记表、来源行号及目标 build ID 写入私有 JSON，改写器核对原字、位置、冲突和编号后复用上游改写块。
- 【实】编号的低 8 位是门，往上是事件，各 0 到 255。`hooks.tsv` 里的 274、3858 是同一个门 18 的事件 1 和 15。回调按门登记，收到的是事件。
- 【实】[新门](../../native/ext/hooks.c) 在切栈前把上游帧首地址加 800 写入 `+792`，即压入 x29 和 x30 之后的 sp。[pjd_guest_sp](../../native/session/pjd_host.c) 再加 16 得到客体原 sp。回调可修改 x0–x17、x19–x28、SIMD 和标志位。
- 【实】无回调时直接返回改写块，执行原指令。首次回调按线程分配 512 KiB 栈，线程退出时释放。嵌套回调留在当前大栈。用 `python -B tools/gate.py B1 native` 验证。该命令自动先编译，编译失败不向手机推送旧文件。

**功能插件**

【静】[安卓名单](../../profiles/v589824/0100F3100DA46000/features.json)里的 `enabled` 只管模块生成，独立于苹果和内核的同名文件。设备条件按真处理，内容类插件也须明确列名。原有 `play-events` 保留三个观察点，`autoplay` 的开关仍由测试会话控制。下表列出 PJDIOS 的 14 个插件及安卓侧的 `dlc-patch`。

| 名字 | 安卓安排 | 理由 |
| --- | --- | --- |
| `achievement-display` | C1 已启用 | 选曲页达成率显示改两处 |
| `edit-motion-stop` | C1 已启用 | 设备上停止强制循环编辑动作，改一处 |
| `song-limit`、`long-lyrics`、`chart-unlock`、`device-names` | C2 已启用 | 分别处理扩展成绩、长歌词、难度和衣装名 |
| `high-frame-rate`、`motion-step` | C3 一起启用 | 60 帧时两者均不改写。参数在 `params` 下按插件名登记 |
| `wide-sprites` | C7 已启用 | 改 13 处，读取底或应用层的[宽表](../formats/spr_db.md) |
| `dlc-patch` | C7 已启用 | 改一处，未装 DLC 11 和 15 时也搜索补丁目录 |
| `zh-hans` | C8 仅电脑 | 没有模块改写，安卓走[贴图扩展](../../native/ext/texture.h)和[补字](lyrics.md)，不编译苹果宿主 |
| `song-id`、`module-id` | 不启用 | 数据由内核使用 |
| `keyboard` | 不启用 | 苹果头文件，安卓已共用键位表 |
| `touch-pad` | 不启用 | 苹果界面，安卓用运行层触控 |

- 【静】[装载器](../../pjd/features.py)先合读[共用表](../../profiles/v589824/0100F3100DA46000/hooks.tsv)和[安卓表](../../profiles/v589824/0100F3100DA46000/hooks-android.tsv)，保留原表行号。只从仓库的 `features/` 读取插件。临时导入[兼容层](../../pjd/shim/pjdios/)，只调用 `cuts` 和 `observers`。识别 `content`、`check` 和 `host_sources`，均不执行。未知接口、漏行、编号和范围冲突都停止生成。
- 【静】`cut` 按字节读，`observe` 的原字按小端 32 位数核对。观察点先按插件名、表内原次序收集，再按 `order` 稳定排序，未写时为 100。门可以声明低 8 位或完整编号。两张表和显示档、基础补丁共用地址检查。`data` 留给会话，不写进模块。安卓不生成 `pjd_eden_catalog.h`，C2 从版本资料取 build ID 和成绩表地址，另备官方难度表，歌单在启动时读。
- 【静】`copies` 只登记从原模块搬来的片段。`cut` 和 `source` 是模块内地址，`start` 是相对改写起点的字节数，`size` 按字节计。高刷三行的原字节由插件从核过 SHA-256 和 build ID 的代码段取。首行从偏移 16 开始的 20 字节另核原址，标为[照抄](../formats/recipe.md)。其余字面内容先按行检查，最终五个模块再独立检查一次。
- 【实，仅电脑】[自制用例](../../tests/test_features.py)按设备版方式启用 14 件，得到 22 处改写、26 个观察点和一条数据。含恢复选曲的 280 号门，合入演奏事件后共 29 个观察点。C7 的安卓名单共 17 处改写、29 个观察点和一条数据。生成清单的 `features` 列明名单，生成器摘要覆盖所有带 `feature.json` 的插件、兼容层及两张表，孤立的未登记目录不参与。

**构建和入口**
- 【实】主进程按 [GameFiles.kt](../../android/app/src/main/java/dev/pjdfa/game/GameFiles.kt) 核对格式 1 清单、生成物名单和大小、镜像大小及头与索引的摘要。点图标时不算整份生成物的 SHA-256，等长内容变化留给部署和完整检查识别。生成器摘要只由电脑端比对。内核和工作 JNI 只在 [`:work`](manager.md) 装载。
- 【静】[GameActivity.kt](../../android/app/src/main/java/dev/pjdfa/game/GameActivity.kt) 在装载运行层前设置主机模式、60 帧、简体中文和让出阈值。`EXT_APP_MODULES` 指向 `generated/mods`。`DM_RELEASE` 排除外部 `env.txt` 入口和控制文件 `DM_CTL`。调试包可读两者，测试会话用 `EXT_APP_ENV_ONLY` 阻止环境文件改写玩家存档和成绩路径。
- 【实，仅电脑】日版[影片修复](../../profiles/v589824/0100F3100DA46000/patches.py)从 `main` 的 `0x6f9140` 开始核对返回指令和 12 字节空隙，给 `0x6f8fd8` 和 `0x6f9340` 两处重复通知增加检查。`0x6fb564` 把复制重试上限调为 31 帧。未改原生分辨率。
- 【实】[build_host](../../pjd/runtime.py) 在编译前写 `gen/<标题>/ext_sources.h`，为重名的文件级静态函数和变量分配独立名字。清单改变才移除对应的中间目标。没有清单也能编上游宿主。
- 【静】`load_modules` 返回后先调用可选的 `dm_session_start`。[菜单扩展](../../native/ext/menu_action.h)在游戏页最后一行提供「MOD 管理」。触屏和手柄共用同一动作，先转后台暂停，再收起菜单并打开主进程的管理页。

**触控、键盘和手柄**
- 【静】[前端](../../native/runtime/nxnative/dm/android/front_android.c)读到 `ext_overlay_table.h` 才启用 `EXT_PAD`。触控和键盘的八处调用随它编入。按键从 `on_input` 经 `handle_event`、`ext_keyboard`、`dm_session_key` 到 `pad_publish`。[菜单](../../native/ext/menu.h)读到 `ext_sources.h` 才隐藏存档导出、导入两行。缺少相应的生成头时保留上游行为。
- 【实，仅电脑】有两份生成头时，调试和正式参数下的预处理结果都只给 `ext_keyboard` 多加了 `inline`，绘制文件没有变化。上游测试不带这两份头，带扩展的输入和菜单另跑真机 `native` 门的 `input`、`menu`、`menu-action`。
- 【静】[生成器](../../pjd/generate.py)在编译宿主前读取[两套触控布局](../../profiles/v589824/0100F3100DA46000/overlay.tsv)和[共用键位](../../profiles/0100F3100DA46000/keyboard.tsv)，生成 `ext_overlay_table.h` 和 `PJDKeyMap.h`。两张表只放在宿主构建目录。每套布局 19 项，按窗口宽高比选择，外屏用手机布局。位置、尺寸和标签取自布局表，运行层自己的编辑器和 `settings.txt` 保留调整。
- 【实，仅电脑】手指按下即确定控件，滑出按键仍只按它。默认 `stick_zone=1`，空白处由运行层的 `zone_stick` 按左右半屏认领，落点为原点。摇杆有效但不绘制，也不抢编辑器的按键命中。切换到圆圈模式再显示。
- 【实，仅电脑】[会话键盘](../../native/session/keyboard.c)通过弱函数 `dm_session_key` 复用 PJDIOS 的方向分配和同键合并。手柄默认按位置映射，下、右、左、上分别是 B、A、Y、X。键盘、手柄和触控可以同时用，按键合并，每根轴取偏转较大的值。手柄操作后，触摸第一下就能重新按键，仍遵从玩家的显示和触摸设置。
- 【静】失焦、切后台、设备移除经 [GameActivity](../../android/app/src/main/java/dev/pjdfa/game/GameActivity.kt) 唤醒输入线程。[输入扩展](../../native/ext/input.h)释放对应来源和未读的按下沿。触摸取消只清触摸。调试包开启 `DM_CTL` 时记录玩家一实际读到的按键掩码和轴变化，记录释放耗时与清空结果。
- 【实，仅电脑】[自制事件](../../tests/session/input.c)经过安卓前端和[手柄读取](../../tests/session/input_hid.c)。十指得到 `0x3cf` 加左右轴，四键双滑得到 `0xf` 加左右轴，键盘 Q、E、W、A 得到 `0x3000` 加左右轴。三组轴均为 `-32767,0,32767,0`。脚本不能代替真人手感和实体插拔。
- 【实】Mate X3 外屏 2504×1080，挖孔侧留 117 像素，游戏窗口 2387×1080。重启后菜单按钮保持拖动位置。演奏中十指、双滑、从 A 滑到 B、键盘、手柄与混合输入的实读结果与自制事件一致。动作键轮按 12 次，按下与抬起全部成对。
- 【实】触摸取消、切后台、模拟设备移除，输入发布值与待消费按下沿最迟 3.76 毫秒归零。系统把两种注入设备的号都映为 -1，应用验证的是统一释放。独立程序用不同号验证拔掉一路仍保留另一路。实体设备插拔和手感待试玩。

**读文件**
- 【实】[镜像](../formats/dmromfs1.md)和[路径表](../formats/tables.md)共用查找和列目录逻辑。自制 3000 项镜像与 3000 项覆盖合并后列出 4500 个不同名字。【实，仅电脑】纯散目录的 2051 项各读到一次。只用散目录时，超出 64 根或 4095 字节会记录丢弃的根数。新挂载槽同步清零附表，模拟重挂时存档读不到上一挂载的覆盖文件。
- 【静】[启动检查](../../android/app/src/main/java/dev/pjdfa/game/GameFiles.kt)按实际安装的镜像和内核版本选择[底](../../android/app/src/main/java/dev/pjdfa/game/GameMount.kt)。宽表启用时，缺底或挂载表不全会停在管理器。依次查应用结果的路径表、底、原版镜像。没有 MOD、空方案和不带 MOD 启动仍挂底，均不传歌单、衣装名或补字表。
- 【静】调试入口 `GameProbeActivity` 和 `ManagerProbeActivity` 的 `--ez testBase true` 只让本次检查改用 `内部/test/base/`。管理器预览经同一快速检查和图标路由显示实际失败原因，按钮不启动游戏。宽窄表反例和缺底检查只动测试副本，正式变体没有这两个入口。
- 【实】Mate X3 上本体和 DLC 7 同时装目录与镜像时，实际只登记一份，优先用镜像。困难《ロキ》从确认到首个影片输出帧各测五次，镜像中位 1.670 秒，散文件 1.704 秒。
- 【实】全装 28 份镜像，登记 27 份 DLC，其中 20 份加载内容，7 份只带标记。选曲页简单 176 首、普通 244 首、困难 251 首。随机抽取 20 首均进入演奏，14 首 3D、6 首影片。
- 【实】同一测试包用 `files.map` 将《Yellow》的封面换成自制棋盘图，撤表重启后恢复原图。只在测试包指定这张表。

**进程和入口**，设计见[规格](../SPEC.md)第 4 节
- 【静】[入口判断](../../android/app/src/main/java/dev/pjdfa/game/LaunchRoute.kt)把快捷方式和游戏内菜单送到管理页，分享送到确认页。图标优先切回正在运行的游戏。冷启动由[启动检查](../../android/app/src/main/java/dev/pjdfa/game/LaunchFlow.kt)恢复换档、读退出原因并验文件。`GameLaunch` 记录检查分项耗时和装载后实际生效的开关。
- 【静】静态快捷方式会清掉所在任务，游戏界面销毁会结束进程。游戏在独立的 `:game` 任务里，返回只把任务提到前台。系统从最近任务重建它时，先转回入口、移除旧任务、以 0 退出，不重用环境也不写会话。主进程交接后等未完成的工作核对结束再退出。
- 【实，仅电脑】[构建脚本](../../android/app/build.gradle.kts)按变体的 `applicationId` 写入快捷方式的目标包名。调试和正式变体都核对了资源表中实际的 XML、标签和目标。另加包名后缀构建时也能指向本包。
- 【实，旧工程】快捷方式的目标包名要在构建时写成真名，写字符串资源在华为上会失效。冷启动到首帧约 2.4 秒，其中检查 0.18 秒。
- 【实】Mate X3 外屏从桌面图标冷启五次，快速检查用时 77 至 82 毫秒，点击至第一帧提交记录中位 1.59 秒。演奏中从菜单来回十次，长按图标进管理器后用图标、返回键各切回一次。两轮各自的进程号和会话起点未变，音频和画面均恢复。
- 【实】缺损生成物、未完成启动、前台崩溃都停在管理器。崩溃后选「不带 MOD 启动」，下一局恢复普通启动。ZIP、7z、RAR 分享会显示文件名，等待确认。
- 【实】在 Mate X3 的外部 `env.txt` 指定 `DM_VK_ZEROCOPY_LAZY=0` 和 `DM_PRESENT_HZ=30`，普通调试会话读到了两项，正式变体仍为 2 和 60。两个验证包均为本机调试签名。
- 【静】运行层自己接住崩溃，再以 `128+信号` 退出，系统记成“自己退出”。只看系统记录会漏，要配合会话记录。（`R/android-platform.md` 第 4 节）
- 【实，旧工程】进主菜单时，没有改动也会提交一次存档，可以当作启动成功的信号。

**会话和退出**
- 【实】Mate X3 的测试会话第一次写存档时中断，退出码为 9，已提交目录逐文件摘要不变，重启可进菜单。演奏中同一进程连续切后台十次，声音和画面的挂起、恢复各成十对，回到演奏栏。后台回收和菜单主动退出均判为正常。声音依据日志，未现场听音。
- 【实】调试包的 [GameProbeActivity](../../android/app/src/debug/java/dev/pjdfa/game/GameProbeActivity.kt) 只启动和检查测试会话。Mate X3 不允许 `run-as` 发送信号 9。动态接收器只接受有 DUMP 权限的调用者对指定启动时间的测试菜单发送 9 或 19，目标由本应用按 UID、进程名和会话号核对。正式构建不含测试入口。
- 【实】Mate X3 的信号 11、6 分别记为主动退出 139、134，信号 9 记为 SIGNALED，信号 19 后触摸触发无响应，系统对话框关闭应用后记为 ANR。启动约两秒时强停记为启动失败。
- 【静】[`GameRun`](../../android/app/src/main/java/dev/pjdfa/game/GameRun.kt) 在装载原生库前写「启动中」，监听父目录移入 `save` 的事件。第一次提交成功后记「菜单」。界面停下时记「后台」，回来时恢复原阶段。启动中不改成后台。主动关闭时在运行层结束进程前记「正常退出」。首次判定经 `session.play` 通知主线程记「演奏」，回选曲再记「菜单」。
- 【实，仅电脑】[`SessionJournal`](../../android/app/src/main/java/dev/pjdfa/game/GameSession.kt) 是唯一写入处。先写 `session.new` 再原子改名为 `session`。一行用制表符隔开状态、进程号、启动时的 Unix 毫秒和模式。正常和不带 MOD 共用内部目录。测试模式把会话、存档、成绩一同切到 `内部/test/`。图标启动只看玩家会话。
- 【实，仅电脑】[`GameExit`](../../android/app/src/main/java/dev/pjdfa/game/GameExit.kt) 只认进程名和进程号均匹配、本次启动以后的系统记录。前台退出码 134、139 属于崩溃，142 或无响应属于卡死，被杀、低内存和无记录均报异常。后台只有非零主动退出码、崩溃或无响应报异常。读取旧日志须在启动前，只取最后一条 `FATAL`、`[RED] watchdog:` 或 `CRASH sig=`。
- 【实，仅电脑】玩家和测试共用 `log.txt`。首次切到测试区起，`:game` 每次换区都原子更新 `内部/log-owner`，记所在区与切换时刻。连续多局不推迟界限，正常和不带 MOD 属于同一区。查上一局时只认换区前的退出记录，换过区就不附当前日志。调试包的返回及发信号操作也核对当前日志归属，旧测试记录不能操控同号玩家进程。

**存档**
- 【静】游戏写到 `save.work`，提交时整个目录与 `save` 交换。只认日志写着 `swapped atomically` 的提交。遇到 `three plain renames` 必须停下。菜单不提供只搬存档的导入、导出操作。
- 【实，仅电脑】[`SaveArchive`](../../android/app/src/main/java/dev/pjdfa/game/SaveArchive.kt) 只在游戏停止后导入、导出或恢复。ZIP 收 `save/`、成绩库及其 WAL 和回滚日志，排除共享内存、工作目录和测试区。ZIP 注释 `PJD-SAVE-1 records=present` 或 `absent` 表示有库或无库，恢复无库快照时也移走当前库。旧式仅含存档、没写声明的 ZIP 保留本机成绩库。
- 【实，仅电脑】导入前在 `save-staging` 留本机快照，改名到 `save-restore` 才开始换档。主进程下次启动前先恢复。看到 `save-restore` 就撤回已装项、归还原档，改名为 `save-committed` 后保留整份新档并把换档前的快照放到 `save-backups`。恢复上一份也先留当前快照。

**影片** 【静】VP8、VP9 用 libvpx 软解，占游戏进程的 CPU 和内存。H.264 走系统解码器。[容器识别](../../native/ext/movie.h)在 SDK 成功读出 `video/webm` 时指定 WebM，其他格式沿用原结果。画面判据见[影片卡](media.md)。

**自动演奏**
- 【实，仅电脑】[演奏事件](../../features/play-events/native/events.c) 独占 23 号门。关掉自动演奏仍报告选曲、开始、结算和回到选曲。判定模式只改返回值，调试输入模式经 `dm_pad_set`。键位、隔离和时限见[演奏测试](../formats/play.md)。
- 【实，旧工程】判定模式挂三个地方：判定返回、选曲、结算。10 场整曲 5622 个音符全是 COOL。它不按键，验不到输入、判定窗口、音画对齐。
- 【实，旧工程】本游戏每秒让出最多 29150 次，默认 12000 就告警并打印堆栈，造成长帧。`DM_YIELD_WATCH` 设 58300。

## 未决项

| 问题 | 哪张卡 |
| --- | --- |
| 真机四张 BC3 图集是否都走上传回调，摘要是否仍相同 | C8 |
| 【实，仅电脑】调试包已核对返回键属性和 16 KiB 对齐。新系统上的实际行为 | E7 |
| 触控手感、实体手柄、键盘拔插 | B5，手感等用户 |
| 四种异常退出都能认出来 | B6、B7 |
| 输入模式的自动演奏能不能按住长条、给对滑键方向 | B8 |
| 非调试签名的包能不能正常进游戏 | C5 |
| 代表包的影片和 3D PV 回归 | D2 真机 |

## 归属

| 类别 | 路径 |
| --- | --- |
| 运行层和接入 | `native/runtime`、`native/ext`、`native/session` |
| 插件 | `features/` 的 `play-events`、`autoplay`、`keyboard`、`touch-pad` |
| 应用 | `android/`，[管理器卡](manager.md)点名的除外 |
| 版本资料 | `profiles/v589824/`，[画面卡](graphics.md)点名的除外；`profiles/0100F3100DA46000/` 的 `keyboard.tsv`、`features.json` |
