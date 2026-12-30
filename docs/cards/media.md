# 封面、影片与 3D PV（media）

**范围** 封面、选曲小图、影片换封装、3D 场景素材、公共包、图集编号。播放端在[运行层卡](host.md)，中文补字在[歌词卡](lyrics.md)。

**现状** 【实】安卓内核已用自制输入核对封面、小图和静态背景。Mate X3 上已用静态背景和 VP9 影片标定画面变化。3D PV 的游戏内播放另验。

出处：`R/` = 本机 `local/research/`，`IOS/` = PJDIOS `ba4bea4`。

## 已定结论

**影片**
- 【静】[换封装](../../modkit/Sources/PJDModKit/DeviceMovie.swift)保留原帧。USM 里的 VP9 装成带 SeekHead 和 Cues 的 WebM，H.264 装成 MP4。游戏看到的文件名都以 `.mp4` 结尾，已有的合格 MP4 原样使用。
- 【实】本机全部包的 887 个 USM：829 个 VP9（都是 8 位）、56 个 H.264、2 个旧 MPEG。旧 MPEG 退回封面。
- 【实】歌表写的扩展名不可靠，402 首写 `.usm`，380 首写 `.mp4`，实际都是 USM。要试同名的别的扩展名。
- 【实，仅电脑】VP9 用 IVF 每帧时间。H.264 以首个视频块 `+20` 定时间基、以 POC 定显示次序。`+16` 的块时标和 SPS 的 VUI 都不参与换算。短于歌曲超过半秒才提示黑尾，宽高比与 16∶9 相差超过 0.02 才提示拉伸。
- 【实，仅电脑】拒绝奇数宽的 VP9、旧 MPEG 和三种危险 MP4。MP4 的主品牌不能是 `qt  `，每轨的 `ctts` 只收版本 0，`mp4a` 必须有完整 `esds` 且对象类型是 `0x40`。MPEG-2 AAC 也不在可用范围内。坏片不生成播放文件，歌曲可以保留。
- 【实，仅电脑】VP9 逐帧核 profile。MP4 同轨的每份样本描述都须合格，画面尺寸必须相同。即使 `stsc` 缺失、不全或只引用第一项，也检查全部描述。每个 `avcC` 只核第一份 SPS。
- 【实，仅电脑】[选片](../../modkit/Sources/PJDModKit/AndroidMovies.swift)按生效歌表先找本包，再随方案查其他启用包，最后找官方。每包先查原路径，再试同名 USM、MP4。没写路径才试原曲号。选中的影片直接引用包内成品，官方命中沿用原路径。不能播放时按 [B02 至 B06](../MODS.md#8-背景)选择其他背景。
- 【实，仅电脑】设备传入[影片上限](../formats/kernel.md#34-影片选择和限额)，列包、应用和开库恢复共用。宽高或每秒像素超限不拒歌。只调上限不必重导，已有自校验摘要的旧记录也可按新上限重算。要补做新版格式检查则要重导完整包。

【静】播放端识别 WebM 容器，视频结束的空帧沿用末帧时间，CPU 视频解码使用四个输出槽。

【实】C9 在 Mate X3 以自制静图和 VP9 影片各取一组 7 张截图，从首判起每 5 秒一张。按时间顺序将每张截图用 Lanczos 缩到 64×36，再转灰度。合并所有相邻两张图逐像素的绝对差，静图组的中位数为 0，影片中途退回组为 27。两组中点为 13.5，在正式整曲测试前固定。标定场不计入三次整曲。

【静】C9 和 D2 用 `python -B -m pjd.movie_motion` 后接按时间排序的截图路径。[脚本](../../pjd/movie_motion.py)只把中位数大于 13.5 的组判为「动」。还要另核影片文件命中、解码器、结算和退出日志。

**影片核对**
- 需要本机的代表包与两部旧 MPEG 样本。首次运行 `python -B -m pjd.movies --record-k1`，从 `04df4fb` 的源码独立编译并记录 K1 的 120 组输入与输出摘要。已有基准时不覆盖。
- `python -B tools/gate.py check movies` 分六片核对。可用 `python -B -m pjd.movies --shard 1/6` 单跑第一片。输入、内核、门和[逐帧检查程序](../../tools/movie_frames.py)都未变的已核项目可复用。
- 【静】在 WSL 临时工作区的 `private/lab/K8/` 换封装，逐文件比对 K1 摘要，再独立核对视频帧数、载荷、解码与显示时间和索引，用完清理成品。工作副本的 `private/lab/K8/` 只存基准和核对记录，逐次耗时、每秒帧数和峰值内存在 `private/logs/movies/`。

**封面和小图**
- 封面直接当背景图，不现编影片。PJDIOS 编静态影片的 `StaticMovie`、`MovieChroma` 用苹果的编码器，安卓不用。
- 【静】镜像中的日版共用小图集 `spr_sel_pvtmb.farc` 保持原样，**不做解密**。有[自备明文](../formats/texture.md#4-小图)时在私有结果中追加小图。缺少明文时[启动加载独立组](../formats/spr_db.md#独立小图组)。【实】Mate X3 用 843 首精简包进入选曲，首屏与另三页均能看到未选中的导入歌小图。
- 【静】内核写出的精灵表一律是宽格式，要 `wide-sprites` 插件才读得了；插件开着又读不了官方的窄表。所以 K3 在底里放一份加宽的官方表，C7 打开插件并让底常挂。C7 以前插件关着。
- 【实】[斜切小图](../../modkit/Sources/PJDModKit/AndroidThumbnail.swift)在电脑和手机共用同一实现。优先用包里的合规小图。登记错位时先按同一份图集内的曲号查找。缺失或尺寸不对时，用封面生成 128×64 的 RGBA 小图。
- 【实】[静态背景](../../modkit/Sources/PJDModKit/AndroidStill.swift)用原谱摘要计算成绩身份，IMAGE 精灵和歌表在合表后回读验证。详见[贴图格式](../formats/texture.md)和[背景谱](../formats/dsc.md)。

**3D PV**
- 【实，仅电脑】先用入选谱的指令和歌表、场景表一起[判定画面](../formats/scenes.md)。没有场景指令就选影片，不能放时用静态背景。可用影片与舞台可以同时保留。
- 【实，仅电脑】本机 F 2nd 的场景表带 `mod_` 前缀。无前缀时只补本包自带谱的歌，不能拿整库覆盖日版。
- 【实，仅电脑】缺[舞台](../formats/scene_models.md)、[动作](../formats/scene_motions.md)或背景图就退回。只缺[特效和道具](../formats/scene_effects.md)仍放 3D。机关归档按未压缩 FArc 写出。加密归档只读头。
- 【静】场景可从有歌和无歌的包借用实物。按[供给和复用](../formats/scenes.md#供给和复用)识别自有名、选择其他包、处理重名并复用相同的转换结果。
- 【静】配置的 `name` 精确等于 `Eden Project - Core` 时，按素材库处理。只用有登记和实物的公共素材，不从 PC 整库表、`pv_field.txt`、字库或语言目录取件。无登记的裸件仍按普通同名替换规则判断。
- 【实，仅电脑】本机 Core 的 254 首登记中有 9 首自带 18 张谱。导入不把它们列入歌单。111 个加密归档只读头，其中二维图 12 个、模型 92 个、语言目录 7 个。
- 【实，仅电脑】对照[歌表行号](../../tests/CoreSamples.tsv)与实装底，两个 Edit 包缺四个可用的公共舞台和一组背景。Core 有同名裸件但没有相应的 `mod_*` 登记，`STGNS096`、`STGD2NS047` 和 `STGD2NS081` 的归档还带加密标志。舞台和背景的可见性以[场景规则](../formats/scenes.md)为准。
- 【实，仅电脑】两个 Edit 包同开，启用 Core 后 15 首使用 3D，1158、1228、1250、1556、1202、1204 六首仍用静态背景。停用 Core 后 1213 用影片，其余 20 首用静态背景。应用前后逐曲核对[场景](../../pjd/core_verify.py)和成绩，无须重新导入歌曲。
- 【网】X 包的 809、829 会抛 C++ 异常，接不住就闪退，要放进真机验收。
- 【网】模型、贴图编号太大，索引会多占内存。重新发成紧凑的编号能省内存。（`R/mod-community.md` 第 6 节）

## 未决项

| 问题 | 哪张卡 |
| --- | --- |
| 首次进入选曲时邻行有图、静图换歌无残影 | C4 用自制图先试 |
| 宽精灵表打开以后，三种启动的选曲图都对 | C7 |
| WebM 三次整曲、撤除容器识别的反例和官方曲回归 | C9 |
| 封面和小图的安卓实现，真包的静态背景 | K7，封面和小图再由 D2 看 |
| 两个 Edit 包同开时的 Core 舞台、动作和另唱效果 | D3 真机 |
| 影片真的在动、3D 里有人；1080p 影片的负载 | D2、D4 |

【实，仅电脑】[画面验收](../formats/showcase.md)用自制的三种坏影片验证回退。设备上的动静、人物、衣装、邻行小图和帧率仍须分场取证。

## 归属

| 类别 | 路径 |
| --- | --- |
| 内核 | `modkit/Sources/PJDModKit/` 的 `Artwork`、`Atlas`、`Covers`、`DeviceCovers`、`DeviceSprites`、`SpriteDB`、`DeviceMovie`、`Media`、`StaticMovie`、`MovieChroma`、`DeviceScenes`、`DeviceSceneFacts`、`DeviceSceneLayer`、`DeviceSceneTables`（都是 `.swift`） |
| 安卓内核 | `modkit/Sources/PJDModKit/` 的 `AndroidStill.swift`、`AndroidThumbnail.swift`、`AndroidSceneFields.swift`、`AndroidSceneBatch.swift`、`AndroidSceneHistory.swift`、`AndroidSceneLimits.swift`、`AndroidScenePreview.swift`、`AndroidMotion.swift`、`AndroidSceneTables.swift`、`AndroidMovieLimits.swift`、`AndroidMovies.swift` |
| 影片用例 | [门](../../pjd/movies.py)、[逐帧检查](../../tools/movie_frames.py)、[自制期望](../../tests/MovieCases.tsv)、[内核测试](../../modkit/Tests/PJDModKitTests/AndroidMovieTests.swift)、[多份描述和旧包](../../modkit/Tests/PJDModKitTests/AndroidMovieDescriptionTests.swift) |
| 插件 | `features/` 的 `wide-sprites`、[dlc-patch](../../features/dlc-patch)、[thumb-sets](../../features/thumb-sets)、`edit-motion-stop` |
