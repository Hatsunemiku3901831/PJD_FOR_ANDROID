# MOD 管理器（manager）

**范围** 管理器界面、方案、导入流程、`:work` 服务、一键安装。

**现状** 【实】[内核接口](../formats/kernel.md)已从 Mate X3 的调试入口经 Binder 和 JNI 调用。自制单曲包的应答和电脑命令行逐字节相同。【静】两种变体的管理页都经[工作服务](../../android/app/src/main/java/dev/pjdfa/game/manager/DeviceLibrary.kt)读写真库。调试专用的预览页保留自制数据。

出处：`R/` = 本机 `local/research/`，`旧/` = 旧工程 `96b04b0`。

## 已定结论

**准备游戏**

- 【静】[工作进程](../../android/app/src/main/java/dev/pjdfa/game/manager/GameSetup.kt)通过系统选择器的临时授权打开描述符。内核依次保存所需的密钥、扫描来源、按清单写镜像。游戏运行时不能导入。导入前按待写镜像的大小另留 2 GiB，已有本体和模块的升级只需这份余量。
- 【静】[生成步骤](../../android/app/src/main/java/dev/pjdfa/game/Recipe.kt)先核五个模块，再按配方写 15 件产物。着色器程序直接读本体镜像。全部 SHA-256 与 APK 清单相符后，最后写清单，将外部 `generated.tmp/` 整套换到 `generated/`，再调用 `device-base`。中途失败时保留已完成的镜像，重开时重新选择来源。已有本体和模块时可直接继续生成。补 DLC 可复用当前清单对应的生成物。

**用户定的**
- 单独的界面，参考 DMM 和 DML。它就是应用的首页，没有另外的启动器页面。
- 五个入口见[规格](../SPEC.md)第 4 节。
- 【静】[管理页](../../android/app/src/main/java/dev/pjdfa/game/manager/ManagerPage.kt)顶部可启动或返回游戏。右上角的设置提供自动演奏、存档导出和导入、恢复上一份、应用版本、游戏版本及开源许可。游戏运行时停用换档。连续两局同一原因失败，优先显示「不带 MOD 启动」，只影响本次挂载。
- 首发有方案和一键安装，不做网站浏览和更新检查。

**做成什么样**
- 一列包：开关、拖动排序、方案、详情、导入、删除、筛选、体积。上面的优先。
- 概览显示封面图集还能放多少首、衣装剩余名额和存储空间。详情列出每个包收下的项目、被盖住的歌和未收下的原因。
- 点“应用更改”才写给游戏，重启游戏生效。失败就留着上次的结果。
- 界面只调内核的接口，不自己存 MOD 的状态，也不写 MOD 规则。收什么见 [MODS](../MODS.md)。

**列表与详情**

- 【静】[列表](../../android/app/src/main/java/dev/pjdfa/game/manager/PackList.kt)最上面的包优先。长按行或直接拖左侧手柄，靠近上下边缘会滚动，松手提交次序。轻点手柄可移到顶部、底部，或确认删除。搜索包名、作者或项目名后，排序仍提交全部包的身份，未拖动的包保持相对顺序。
- 【静】首屏布局后，按列表高度、行的最小高度和分隔线计算页头滚出后最多会多出几行。先备好这些空行，滑动时优先用系统回收行。每次显示仍按当前位置和包重新绑定文字、开关和操作。行内横排按垂直居中测量，省去基线对齐的预量。
- 【静】点名称看[详情](../../android/app/src/main/java/dev/pjdfa/game/manager/PackDetail.kt)。说明与来源按纯文字显示，长说明可展开。宽屏左侧放方案和余量，右侧仍是一列包。看详情时，左侧改放作者和说明。返回先关详情、搜索，再沿用原来的游戏去向。
- 【静】歌曲沿用原号时只显示「曲号」。另发时列出「原曲号」「现曲号」和原因，规则见[原号分配](../formats/pv-range.md)。首次使用新底应用后提示检查播放列表。上次选曲沿用原存档中的号，不换算歌曲身份。
- 【静】[主进程状态](../../android/app/src/main/java/dev/pjdfa/game/manager/LibrarySession.kt)保留当前操作、结果、搜索和滚动位置，换页或转屏不重复开始应用。调试版的[独立入口](../../android/app/src/debug/java/dev/pjdfa/game/ManagerProbeActivity.kt)要求 DUMP 权限，单独持有一套自制数据，不启动游戏、不操作存档。另有[自制库对照入口](../formats/manager-test.md)走与真实页面相同的服务，正式包没有这两个入口。
- 【实，仅电脑】[调试用例](../../android/app/src/testDebug/java/dev/pjdfa/game/manager/LibrarySessionTest.kt)在 300 个包里核对 1,500 组拖动位置。开关、同号遮盖、缺号、半数收下、取消和应用失败的预览通过。[正式用例](../../android/app/src/testRelease/java/dev/pjdfa/game/manager/NoSamplesTest.kt)核对正式类路径中没有预览入口和样本。系统触摸及滑动慢帧另上真机验收。

**导入和方案**

- 【静】[系统选择器与分享](../../android/app/src/main/java/dev/pjdfa/game/manager/ImportPicker.kt)都先显示确认页。可多选压缩包或选一个文件夹，按内容地址去重。确认前只查名称、类型和已知大小。
- 【静】每个来源发一次 `device-import`。工作进程按授权把所选内容[暂存](../../android/app/src/main/java/dev/pjdfa/game/manager/ImportFiles.kt)到缓存，确认空间后将本地路径交给内核，结束清理。横幅显示第几个来源、当前步骤、进度和取消按钮。已完成的来源保留，取消当前来源后不继续导入后面的文件。
- 【静】点[当前方案](../../android/app/src/main/java/dev/pjdfa/game/manager/PlanPicker.kt)切换，或给当前方案改名、删除。按 U10，新建用 `device-plan-copy` 复制当前方案并切换。删除最后一个方案的按钮停用。
- 【实，仅电脑】[导入和方案用例](../../android/app/src/testDebug/java/dev/pjdfa/game/manager/ImportPlanTest.kt)核对导入一半时改开关和次序、取消、空间不足、多个来源、方案切换和删除。真机转屏、重开和屏幕截图另验。

**一键安装**

- 【静】浏览器的 `divamodmanager:` 和「导入 → 粘贴链接」用同一个[解析器](../../android/app/src/main/java/dev/pjdfa/game/manager/InstallLink.kt)。前者沿用分享入口，不开关游戏。仅认 `https://gamebanana.com/mmdl/文件号,类型,帖子号`（Mod、Sound、Wip）和 `dma/帖子号`。号为正的 32 位有符号整数。原文超过 2048 字节、含转义分隔符或其他成分均不发请求。
- 【静】打开时只请求这个公开帖子一次，帖子接口跳转时停止。[确认页](../../android/app/src/main/java/dev/pjdfa/game/manager/InstallPrompt.kt)显示网站、作者、文件和大小，按名称提示未启用的前置包，名称有差异时请自行核对。GameBanana 只取帖子中同号的文件，DivaModArchive 有多份时必须选一份。确认前不下载文件，不发送玩家资料。
- 【静】点「下载并导入」才交给 `:work` 的导入队列。[联网](../../android/app/src/main/java/dev/pjdfa/game/manager/InstallHttp.kt)只用 HTTPS，逐跳限制在两站及 `files.gamebanana.com`、`pixeldrain.com`。只有从 GameBanana 发起的下载还允许跳转到 `filecache<数字>.gamebanana.com`。[下载前](../../android/app/src/main/java/dev/pjdfa/game/manager/DownloadStore.kt)要留出文件大小两倍加 512 MiB。断网或重开后点「继续下载并导入」，不支持续传或版本变了就从头取。取消清理半份。大小不符、GameBanana 的 MD5 不符都不进库。导完删除压缩包。约百字节的占位文件被拒时，请到帖子里的外链手动下载。
- 【静】未完成时保留应用内部 `one-click/`，同一时间只允许一份。续传用强 ETag 或 Last-Modified 核对版本。两者都没有时，GameBanana 仍可用整包 MD5 验证，DivaModArchive 只能从头取。游戏没运行时，冷启会先展示未完成的下载。点「稍后」仍可手动启动游戏。没有设置 `DM_LAN`，运行层的联机页保持关闭。
- 【实，仅电脑】[链接和接口用例](../../android/app/src/test/java/dev/pjdfa/game/manager/InstallLinkTest.kt)、[回环假服务器](../../android/app/src/test/java/dev/pjdfa/game/manager/DownloadTest.kt)用自制数据检查选文件、跳转、续传、空间、校验和清理。浏览器跳转、后台行为及真机游戏菜单另验。

**列表应答**

【静】[调试实现](../../android/app/src/debug/java/dev/pjdfa/game/manager/SampleLibrary.kt)沿用[库操作](../formats/kernel.md#3-库)的请求和成功、失败结构。开关、排序、删除或应用成功后再取一次 `device-list`。工作服务传入 `available` 时，内核返回下列显示字段。

| 位置 | 内容 |
| --- | --- |
| 列表 | `preparing` 和空库分开。`enabledCount` 为启用包数。`remaining` 中 `songs` 是剩余封面容量，`costumes` 是可用衣装号数，`bytes` 为剩余字节数。`shortage` 非零时 `warning` 点名未入选的歌 |
| 包 | `source` 用 `name` 或 `site`、`type`、`id`。`description` 为配置原文。`labels` 可列 `song`、`scene`、`costume`、`resource`，`summary` 是给列表的简短提示 |
| 逐项 | `songs`、`scenes`、`costumes`、`items`、`resources` 各项用 `title` 和 `status`。`ok` 收下，`rejected` 未收，`covered` 被盖住，`deferred` 待用，`off` 停用。`winner` 为胜者身份，`reason` 写出换号、被盖住或未收下的原因，`notice` 为附注 |

**进程** 【实】[WorkClient](../../android/app/src/main/java/dev/pjdfa/game/work/WorkClient.kt) 把导入交给 `:work`。原独立入口只在提交任务时启动服务。在 Mate X3 上用自制包核对了 344122 字节应答、排队、取消和六次有意退出。主进程与游戏进程均未装载 Swift 内核或工作 JNI。

- 【实，仅电脑】列表、编辑和长任务用递增序号分别识别当前请求。替身核过迟到列表、取消后进度、进程中断、导入期间切方案和排序。工作进程断开后清掉本次暂存并提示，先由 `device-open` 完成中断的发布，再重读列表，导入由用户决定何时重试。损坏的应用结果即使方案未改，也能点“应用更改”重新生成。存档操作和长任务互斥。
- 【静】同一来源里的多个包先暂存，成功后一起写入库。取消时内核清掉自己的暂存。导入和应用期间管理页保持常亮。进程中断后只提示「上次的操作没有做完，请再试一次」，由玩家决定是否重试。
- 【静】[服务](../../android/app/src/main/java/dev/pjdfa/game/WorkService.kt)把通知上的取消按钮绑定到当前任务。划掉管理任务时取消，划掉游戏任务不取消。界面读应答时，超过 256 KiB 的内容从内部临时文件取，用完清掉。

【实】Mate X3 外屏演奏中长按图标打开管理器，游戏已在后台暂停，该时点游戏进程占用 1866.13 MiB。主菜单中打开分享确认页时为 1445.34 MiB。两次都按[游戏进程内存](workspace.md#量内存)取单点，未测代表包全开的峰值。

**安卓的限制**
- 【网】系统选择器不让选整个 `Download` 文件夹，单个文件可以。所以“选文件”和“选文件夹”都要有。
- 不申请“所有文件”权限。上游打包脚本带的那些权限不要抄。
- 【网】前台服务用 `dataSync` 类型。安卓 15 起后台累计 6 小时会收到 `onTimeout`，按取消收尾。界面建议停在这一页、插着电。【实，仅电脑】超时处理已用 JVM 测试，系统回调待新机验证。
- 【网】安装链接是 `divamodmanager:` 开头，后面没有 `//`，只能按协议名认，内容自己解析。先确认再下载，只用 https。（`R/android-platform.md` 9.5）

**许可** DMM 是 GPL-3.0，只参考怎么用，不看着它的代码写。

## 未决项

| 问题 | 哪张卡 |
| --- | --- |
| 拖动、转屏、300 个包的列表在外屏上好不好用 | M1，手感等用户 |
| 【实】Mate X3 熄屏约 5 秒，导入线程被冻结，进程仍在。亮屏后继续。其他设备和系统另验 | K16 |
| 导入中途取消、杀进程、空间不足 | K13 内核，M2、D4 真机 |
| 更新包、整包更新在界面上怎么说 | K12，D2 真机 |
| 从系统选择器读十几 GB 的文件，锁屏会不会断 | C5 |
| 浏览器点按、断网、杀进程续传、游戏中下载和联机页 | M3 真机 |
| 代表包全开时，从游戏进入管理器的内存峰值 | D4 |

## 归属

| 类别 | 路径 |
| --- | --- |
| 界面和服务 | `android/app` 里管理器界面和 `:work` 服务的代码。放进名为 `manager`、`work` 的子包，好和游戏那边分开 |
