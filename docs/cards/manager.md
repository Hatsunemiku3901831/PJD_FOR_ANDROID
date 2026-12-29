# MOD 管理器（manager）

**范围** 管理器界面、方案、导入流程、`:work` 服务、一键安装。

**现状** 【实】[内核接口](../formats/kernel.md)已从 Mate X3 的调试入口经 Binder 和 JNI 调用。自制单曲包的应答和电脑命令行逐字节相同。【静】管理页先用调试数据。导入、方案和应用更改只影响预览，M2 才接工作服务。

出处：`R/` = 本机 `local/research/`，`旧/` = 旧工程 `96b04b0`。

## 已定结论

**用户定的**
- 单独的界面，参考 DMM 和 DML。它就是应用的首页，没有另外的启动器页面。
- 五个入口见[规格](../SPEC.md)第 4 节。
- 【静】[管理页](../../android/app/src/main/java/dev/pjdfa/game/manager/ManagerPage.kt)顶部可启动或返回游戏。右上角的设置提供自动演奏、存档导出和导入、恢复上一份、应用版本及开源许可。游戏运行时停用换档。连续两局同一原因失败，优先显示「不带 MOD 启动」，只影响本次挂载。
- 首发有方案和一键安装，不做网站浏览和更新检查。

**做成什么样**
- 一列包：开关、拖动排序、方案、详情、导入、删除、筛选、体积。上面的优先。
- 比 DMM 多三样：哪首歌被哪个包盖住；曲号、衣装号和空间还剩多少；每个包收了什么、没收什么、为什么。
- 点“应用更改”才写给游戏，重启游戏生效。失败就留着上次的结果。
- 界面只调内核的接口，不自己存 MOD 的状态，也不写 MOD 规则。收什么见 [MODS](../MODS.md)。

**列表与详情**

- 【静】[列表](../../android/app/src/main/java/dev/pjdfa/game/manager/PackList.kt)最上面的包优先。长按行或直接拖左侧手柄，靠近上下边缘会滚动，松手提交次序。轻点手柄可移到顶部、底部，或确认删除。搜索包名、作者或项目名后，排序仍提交全部包的身份，未拖动的包保持相对顺序。
- 【静】点名称看[详情](../../android/app/src/main/java/dev/pjdfa/game/manager/PackDetail.kt)。说明与来源按纯文字显示，长说明可展开。宽屏左侧放方案和余量，右侧仍是一列包。看详情时，左侧改放作者和说明。返回先关详情、搜索，再沿用原来的游戏去向。
- 【静】[主进程状态](../../android/app/src/main/java/dev/pjdfa/game/manager/LibrarySession.kt)保留当前操作、结果、搜索和滚动位置，换页或转屏不重复开始应用。调试版的[独立入口](../../android/app/src/debug/java/dev/pjdfa/game/ManagerProbeActivity.kt)要求 DUMP 权限，单独持有一套自制数据，不启动游戏、不操作存档。正式源集未接库时保留游戏、存档和演奏入口。
- 【实，仅电脑】[调试用例](../../android/app/src/testDebug/java/dev/pjdfa/game/manager/LibrarySessionTest.kt)在 300 个包里核对 1,500 组拖动位置。开关、同号遮盖、缺号、半数收下、取消和应用失败的预览通过。[正式用例](../../android/app/src/testRelease/java/dev/pjdfa/game/manager/NoSamplesTest.kt)核对正式类路径中没有预览入口和样本。系统触摸及滑动慢帧另上真机验收。

**导入和方案**

- 【静】[系统选择器与分享](../../android/app/src/main/java/dev/pjdfa/game/manager/ImportPicker.kt)都先显示确认页。可多选压缩包或选一个文件夹，按内容地址去重。调试版仅查询名称，用自制内容演示。正式版未接库时不能确认入库。
- 【静】每个来源发一次 `device-import`。调试版把内容地址交给模拟实现，另带 `name` 和 `folder`。M2 在调用真实内核前准备本地路径。横幅显示第几个来源、当前步骤、进度和取消按钮。已完成的来源保留，取消当前来源后不继续导入后面的文件。
- 【静】点[当前方案](../../android/app/src/main/java/dev/pjdfa/game/manager/PlanPicker.kt)切换，或给当前方案改名、删除。按 U10，新建用 `device-plan-copy` 复制当前方案并切换。删除最后一个方案的按钮停用。
- 【实，仅电脑】[导入和方案用例](../../android/app/src/testDebug/java/dev/pjdfa/game/manager/ImportPlanTest.kt)核对导入一半时改开关和次序、取消、空间不足、多个来源、方案切换和删除。真机转屏、重开和屏幕截图另验。

**调试数据字段**

【静】[调试实现](../../android/app/src/debug/java/dev/pjdfa/game/manager/SampleLibrary.kt)沿用[库操作](../formats/kernel.md#3-库)的请求和成功、失败结构。开关、排序、删除或应用成功后再取一次 `device-list`。下列补充显示字段待 M2 在工作服务一侧接齐。

| 位置 | 内容 |
| --- | --- |
| 列表 | `preparing` 和空库分开。`enabledCount` 为启用包数。`remaining` 中 `songs`、`costumes` 是可用编号数，`bytes` 为剩余字节数。`shortage` 非零时 `warning` 点名未入选的歌 |
| 包 | `source` 用 `name` 或 `site`、`type`、`id`。`description` 为配置原文。`labels` 可列 `song`、`scene`、`costume`、`resource`，`summary` 是给列表的简短提示 |
| 逐项 | `songs`、`scenes`、`costumes`、`items`、`resources` 各项用 `title` 和 `status`。`ok` 收下，`rejected` 未收，`covered` 被盖住，`deferred` 待分号，`off` 停用。`winner` 为胜者身份，`reason` 写出包名和原因，`notice` 为附注 |

**进程** 【实】[WorkClient](../../android/app/src/main/java/dev/pjdfa/game/work/WorkClient.kt) 把导入交给 `:work`。只有明确提交任务才启动服务，断开后不自动再拉起。在 Mate X3 上用自制包核对了 344122 字节应答、排队、取消和六次有意退出。主进程与游戏进程均未装载 Swift 内核或工作 JNI。

- 【静】同一来源里的多个包先暂存，成功后一起写入库。取消时内核清掉自己的暂存。工作进程死亡时由客户端核对任务开始前的文件摘要，给出崩溃或中断提示。若在读取初始摘要时中断，只提示上次没有做完。连续两次因同一操作和来源崩溃后只能手动重试。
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
| GameBanana、DivaModArchive 的条款。后者的 `robots.txt` 不让爬 `/api/`【网】 | M3 |
| 代表包全开时，从游戏进入管理器的内存峰值 | D4 |

## 归属

| 类别 | 路径 |
| --- | --- |
| 界面和服务 | `android/app` 里管理器界面和 `:work` 服务的代码。放进名为 `manager`、`work` 的子包，好和游戏那边分开 |
