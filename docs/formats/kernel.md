# 内核调用接口

【静】[公开头文件](../../modkit/include/pjd_kit.h)只在调用方和内核之间传 UTF-8、整数、回调和上下文指针。动态库名为 `libPJDKit.so`。游戏进程不调用内核。

## 1. 调用和所有权

| 函数 | 约定 |
| --- | --- |
| `pjd_call(operation, json, progress, cancelled, context)` | 同步调用，前两项是以零字节结尾的 UTF-8 操作名和请求对象。后面三项均可传空指针。返回以零字节结尾的 UTF-8 JSON |
| `pjd_free(response)` | 调用方读完每一份应答后释放一次。可以先发起下一次调用再释放上一份 |
| `pjd_kit_version()` | 返回构建时的内核 SHA-256，小写十六进制。字符串随库有效，调用方不释放。做[原版底](dmromfs1.md)时传给 `kit` |

- `progress(context, stage, done, total, written)` 的阶段名只在回调内有效。后三项是有符号 64 位数，表示当前进度、阶段总量和累计写入字节。解包进度按压缩包字节，处理各项时按件数。两次通知至少相隔 100 毫秒。短操作可能没有进度通知，结束以应答为准。
- `cancelled(context)` 返回有符号 32 位整数，非零请求取消。两个回调都在发起操作的线程同步执行。回调里再次调用返回 `busy`。函数返回之后内核不再访问回调和上下文。
- 【实，仅电脑】`pjdmod call <操作>` 从标准输入读同一请求，输出同一应答。原来的 `pjdmod <操作>` 保留命令行的成功结果和退出码。两者都经[共用操作表](../../modkit/Sources/pjdmod/AndroidKit.swift)分派。原跨端试验用的 `device-check` 只在原命令行里。

## 2. 应答

成功只有 `{"ok":结果}`。下表“空对象”是 `{}`。失败只有 `{"error":{"code":"invalid","message":"不支持这项操作"}}` 这一种结构。界面用中文 `message`，分支用 `code`。接口不打印错误，不退出进程。

| code | 含义 |
| --- | --- |
| `invalid` | 未知操作、请求字段类型不对、文件格式或规则不符 |
| `io` | 文件打不开、读写失败 |
| `space` | 空间预估不足或写入时空间用尽。预估按 MB 报需要量与可用量。解包和影片写满时按字节报当前文件从失败块起需要写入的量与当时的可用量。其他系统写入错误若只知道空间不足，就报最小分配单位和可用量 |
| `cancelled` | 调用方取消，暂存清掉，保留原库 |
| `busy` | 在同一线程的回调里重入 |

所有操作的请求和路径错误都按上表处理，检查到取消时返回 `cancelled`。有写入的操作可能返回 `space`。包内容被拒收的理由还会出现在成功应答内，不能把 `ok` 当成每一项都已导入。

## 3. 库

【静】本节每个请求都带两个路径字符串。`base` 指向含 `base.json` 的底目录，`mods` 指向设备内的库目录。路径由宿主提供，目录的组成见[规格](../SPEC.md)。表内列的是其他必填字段。

| 操作 | 另传什么 | 成功结果 |
| --- | --- | --- |
| `device-list` | 无 | `current` 为当前方案名，`plans` 为方案数组，`packs` 按当前次序列出包，含 `id` 和 `enabled`。`pending` 表示有变更待应用。`pv` 是歌曲身份到背景状态的表，`bootError` 是启动错误文字或 null。`shortage` 为差的普通曲号数，`deferred` 列出待用歌曲身份 |
| `device-import` | `source` 文件夹或包路径，`available` 可用字节数，`media` 媒体目录，`imported` 导入时间字符串 | `source` 是来源名，整份拒收时 `rejected` 为原因，其余为 null。`packs` 逐包列出 `result` 及各项报告。待分号的歌 `status` 为 `deferred`，`slot` 为空，原因见 `reason`。重新分配曲号时有 `notice` |
| `device-enable` | `id` 包身份 | 空对象 |
| `device-disable` | `id` 包身份 | 空对象 |
| `device-delete` | `id` 包身份 | 空对象 |
| `device-order` | `order` 必须把现有所有包各列一次，含停用的包 | 空对象 |
| `device-plan-copy` | `name` 新方案名，从当前复制并切换到新方案 | 空对象 |
| `device-plan-rename` | `name` 现有名称，`to` 新名称 | 空对象 |
| `device-plan-switch` | `name` 要切到的方案 | 空对象 |
| `device-plan-delete` | `name` 要删除的方案 | 空对象 |
| `device-apply` | `mounted` 游戏正在用的结果编号字符串数组，无挂载时传空数组 | `result` 是相对库根的路径，如 `applied/1/result.json` |

一次导入可以有多个包。结果 `imported` 为新收，`updated` 为更新，`rejected` 的原因在 `reason` 里。每首歌再看 `songs` 中的 `status`。同一来源的结果先暂存，最后一道取消检查通过后一起入库。多包应答按来源顺序返回，各歌只报整批最终的状态和曲号。若中间曾收回曲号分给另一首歌，保有该号的新歌带换号提示。

【实，仅电脑】MP4 复制和两种 USM 封装在解析及分块写出时检查取消。文件先写在目标同目录，成功后才改名。取消或空间用尽会中止整次导入，清掉临时文件。片源本身不支持时仍按媒体规则退回封面。

## 3.1 原件和报告

【实，仅电脑】`device-import` 只认有 `config.toml` 的 DML 包。压缩包可以含多个包。缺少 `include` 或它不是数组时没有内容目录。配置名按包内路径的大小写规则查找。合法的空包保留导入说明，外层空壳已有内层包时只列内层。被略过的归档成员归最近的配置目录，不重复计入外层。影片在导入时换封装，其他项目到应用时才转换。

| 库内路径 | 内容 |
| --- | --- |
| `Packs/<包身份>/pack.json` | `pjdfa-pack/1`，保留配置和各项检查结果。整包替换只换当前内容，位置和开关保持原值 |
| `files/<input>/index.json` | 包内原路径到文件记录的对象，按规范化 JSON 计算 SHA-256 得到 `input`。每项有实际存放的 `bytes` 和 `sha256` |
| `files/<input>/data/` | 与记录同路径的文件。影片成功只存成品，记录有 `movie`。失败存原件，原因在 `movieError`。两种都另记 `originalBytes` 和 `originalSha256`，按单件较大值预留空间 |
| `mods.json`、`ledger.json` | 当前启用情况和顺序、跨停用与删除保留的[发号登记](identity.md) |
| `cache/<摘要>/` | 转换结果。摘要包括底的清单、内核版本、生效包身份和原件摘要的有序列表、选中的歌曲身份及实际运行号。取消或失败不发布刚生成的缓存 |

`device-import` 可另传 `origin` 作为来源。手动导入按 [P11](../MODS.md) 读根下的网页资料。每份报告中的 `folder` 是配置所在的相对目录，`id`、`name`、`author`、`version` 是包资料，`input` 指原件清单，`bytes` 是该包的预留量，`source` 是来源，`preview` 指预览文件。来源和版本均不改变包身份。

- `songs` 逐首列 `original`、`status`、`charts`、`revision` 和背景检查 `pv`。不合格时有 `reason`。运行号 `slot` 按当前状态计算。同一批里由后一个同身份包替换的歌标为 `replaced`，保留该版曲目，运行号为空。
- `costumes`、`items`、`resources` 和 `scene` 记录衣装、配饰、普通替换与公共场景。`skipped` 说明未采用的文件和原因，`omitted` 列出不留库的文件，`notes` 写提示。整包无可用内容时另有 `reason`。同一来源内有坏配置时，合格包仍可入库。
- 导入的“转制”进度点表示检查各首歌曲，沿用已有的取消回调名。最终绑定、转制产物和 `lock` 由应用时的生效顺序决定。失败会点名包和原号，上次成功的结果继续保留。

## 3.2 方案和生效次序

【实，仅电脑】`mods.json` 的 `format` 为 `pjdfa-plans/1`。初次只有“默认”。每项包含 `name`、`order` 和 `disabled`。名称不能空白或重名。删除当前方案会切到剩余的第一项，最后一个方案不能删。新包在当前方案按自身开关排到最后，在别的方案末尾停用。重导整包保留各方案的位置和开关。删除包时从所有方案移去，不移除发号登记。所有包都停用即为空方案。

【实，仅电脑】同包多个内容目录按根序读取登记表。同原号先取第一首合格的整歌，全不合格保留首条原因。普通文件仍取第一个存在的路径。场景各表在自己的组内解引用，再按登记键合并。

【实，仅电脑】依 [R06](../MODS.md#2-从包到目录)，机关和镜头在登记时查所选归档的成员名。缺少对应的 `.a3da` 时让出编号和名字。合并动作保留每组的行序，按名查找只用胜出的行及其原下标。后表同组只补末尾，单项按原位置取正文，整组按下标连续分号。

【实，仅电脑】每次列包和应用都重算同一份预览。按启用顺序选第一首有效的同原号歌曲，另外的有效歌标 `covered`，`winner` 是胜者包身份。被盖住、未启用、无效或待分配的歌曲没有在用号。普通文件的 `winner` 同样标明采用哪个包。歌曲 `recommended` 中写明推荐衣装来源，找不到时使用默认号 1。换底后只为启用的包从原件重查可替换文件。停用包的损坏原件不妨碍空方案应用，再启用时才检查。

【实，仅电脑】开关、次序和方案变动不覆盖库根的 `current`。应用完成后，`current.result` 指向[本次结果](tables.md)，`cache` 记对应的转换摘要，另有 `messages` 和 `pv`。仍在 `mounted` 中的编号保留。当前应用的结果只在点“应用更改”成功后更换，失败、取消时撤回本次写入。

## 4. 文件和合表

【静】以下操作供做底、格式对照和设备合表。路径均为字符串，`out` 表示输出路径。数组和对象沿用内核产出的内容，不转换成另一套键名。

| 操作 | 请求 | 成功结果 |
| --- | --- | --- |
| `device-inspect` | `files` 文件路径数组 | `files` 同次序列出每份的 `kind`、表行或归档成员和校验记录 |
| `device-chart` | `source` 谱面路径，`movie` 是否影片，`out` 输出文件 | 空对象 |
| `device-base` | `images` 镜像目录，`profile` 版本目录，`selected` DLC 编号字符串数组，`kit` 内核版本，`out` 根目录 | `key` 成品子目录名 |
| `device-allocate` | `base`、`ledger` 已发号数组，`songs` 含已识别的 `id`、`original`、可选的包身份 `pack`。省略时按 [DML 歌曲身份](identity.md)还原所属包并核对原号 | `songs` 含分配的 `slot`，`ledger` 按发号先后返回两列，`shortage`、`deferred` 同列表，`invalid`、`notices` 按歌曲身份给原因和提示 |
| `device-convert` | `pending` 待转制条目，`songs` 已发号条目，`scratch`、`media`、`movies` 目录 | `choices`、`bindings`、`labels`，交给合并 |
| `device-compose` | `base`、`scratch`、`out` 和上行三个结果字段 | `sha256` 合并结果摘要 |
| `device-movie` | `source`、`out` 影片文件 | `codec`、`width`、`height`、`frames`、`milliseconds` |
| `device-costumes` | `base`、`folder` 包目录、`out`、`ledger` 账本、`live` 身份数组、`taken` 占号、`others` 归属 | `costumes`、`items`、`ledger` |
| `device-resources` | `base`、`folder`、`out`、`taken`、`costumes` 是否含衣装 | `resources`、`notes`、`skipped`，跳过项含 `reason` 和 `paths` |
| `device-costume-layer` | `parts` 部件目录数组，`mod` 含清单的目录，`out` | `sha256` 层摘要 |
| `device-resource-layer` | 同上 | `sha256` 层摘要 |

【实，仅电脑】`python -B tools/gate.py check kit` 构建 Linux 和安卓优化库，核对导出符号和版本，编译[独立 C 调用方](../../tests/kit/call.c)，用自制表对照命令行应答。

## 5. 工作进程

【静】[WorkClient](../../android/app/src/main/java/dev/pjdfa/game/work/WorkClient.kt) 经 Binder 向 [WorkService](../../android/app/src/main/java/dev/pjdfa/game/WorkService.kt) 传操作名、请求字节和任务编号。请求和应答都使用 UTF-8。进度、取消和结束通知都带同一个任务编号。只有工作进程加载 [JNI 桥](../../android/app/src/main/cpp/kit_jni.c)。

- 长任务一次执行一个。列表、启用、停用和调整次序在单独的线程上执行。前台通知提供取消操作。没有新任务时，30 秒后停止服务。
- 应答不超过 262144 字节时直接回复，超过时只传应用内部临时文件路径，调用方读完清理。
- 工作服务出错时沿用第 2 节的错误结构。`timeout` 表示后台时间用尽，`interrupted` 表示上次没有做完，`crash` 表示内核异常终止，`blocked` 表示同一操作和来源连续崩溃两次，必须手动重试。服务检测到库有意外变化时返回 `changed`。
- 长任务先登记来源、操作、进程号和时间。读完原库后，补记排除 `tmp/` 的文件摘要和已有暂存目录，再调用内核。读摘要期间滑掉任务或进程被结束，下次打开只提示一次中断，保留原有暂存。内核异常退出后重新核对摘要，相同时才提示原内容没变。正常完成或主动取消时免去第二次全库读取，测试工具另在电脑上独立比较。
- 【实】调试版多两个操作，参数与 `device-import` 相同，另加 `stage`（解包、转制或入库）。`debug-wait` 再给 `seconds`（1 至 360），到该阶段就等待，可以取消。`debug-trap` 在该阶段终止工作进程。测试点位于进度限频之前，调试版只额外识别固定摘要的自制底。优化版没有这两个操作。
- 【实】Mate X3 上的自制包在三个阶段取消，均在 2 秒内收到应答。三个阶段分别结束进程及触发崩溃，原库的 12 个文件摘要均保持不变。熄屏会冻结工作线程，进程未退出，亮屏后能完成，尚未通过锁屏连续导入验收。
