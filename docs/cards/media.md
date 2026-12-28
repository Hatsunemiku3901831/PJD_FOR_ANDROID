# 封面、影片与 3D PV（media）

**范围** 封面、选曲小图、影片换封装、3D 场景素材、公共包、图集编号。播放端在[运行层卡](host.md)，中文补字在[歌词卡](lyrics.md)。

**现状** 【实】安卓内核已用自制输入核对封面、小图和静态背景。导入的影片和 3D PV 在安卓游戏中的播放尚未验证。

出处：`R/` = 本机 `local/research/`，`IOS/` = PJDIOS `ba4bea4`。

## 已定结论

**影片**
- 只换封装，不转码：USM 里的 VP9 装成 WebM，H.264 装成 MP4。这部分是纯 Swift，不靠苹果的库【静】。
- 【实】本机全部包的 887 个 USM：829 个 VP9（都是 8 位）、56 个 H.264、2 个旧 MPEG。旧 MPEG 退回封面。
- 【实】歌表写的扩展名不可靠，402 首写 `.usm`，380 首写 `.mp4`，实际都是 USM。要试同名的别的扩展名。
- 【实】文件头的帧率也不可靠，用每帧的时间戳。
- 有大于 1080p 的（最高 4K）。先问设备能不能解，不行就用封面。
- 【静】PJDIOS 漏了三种 MP4：声音是 MP3 的、MOV 改名的、`ctts` 版本 1 的。第一种 PJDIOS 实测过，进歌就闪退。导入时要拦下。

**封面和小图**
- 封面直接当背景图，不现编影片。PJDIOS 编静态影片的 `StaticMovie`、`MovieChroma` 用苹果的编码器，安卓不用。
- 【静】日版的共用小图集 `spr_sel_pvtmb.farc` 是加密归档。**不做解密**。先试每首歌放自己的小图集，不行再请用户提供 PJDIOS 用过的那份 `spr_sel_pvtmb.bin`，只能自用；公开的 APK 里导入歌就不显示小图。
- 【静】内核写出的精灵表一律是宽格式，要 `wide-sprites` 插件才读得了；插件开着又读不了官方的窄表。所以 K3 在底里放一份加宽的官方表，C7 打开插件并让底常挂。C7 以前插件关着。
- 【实】[斜切小图](../../modkit/Sources/PJDModKit/AndroidThumbnail.swift)在电脑和手机共用同一实现。优先用包里的合规小图。缺失或尺寸不对时，用封面生成 128×64 的 RGBA 小图。
- 【实】[静态背景](../../modkit/Sources/PJDModKit/AndroidStill.swift)用原谱摘要计算成绩身份，IMAGE 精灵和歌表在合表后回读验证。详见[贴图格式](../formats/texture.md)和[背景谱](../formats/dsc.md)。

**3D PV**
- 【实，仅电脑】先用入选谱的指令和歌表、场景表一起[判定画面](../formats/scenes.md)。没有场景指令就选影片，不能放时用静态背景。可用影片与舞台可以同时保留。
- 【实，仅电脑】本机 F 2nd 的场景表带 `mod_` 前缀。无前缀时只补本包自带谱的歌，不能拿整库覆盖日版。
- 【实，仅电脑】缺[舞台](../formats/scene_models.md)、[动作](../formats/scene_motions.md)或背景图就退回。只缺[特效和道具](../formats/scene_effects.md)仍放 3D。机关归档按未压缩 FArc 写出。加密归档只读头。
- 【网】X 包的 809、829 会抛 C++ 异常，接不住就闪退，要放进真机验收。
- 【网】模型、贴图编号太大，索引会多占内存。重新发成紧凑的编号能省内存。（`R/mod-community.md` 第 6 节）

## 未决项

| 问题 | 哪张卡 |
| --- | --- |
| 独立小图集、静态图背景能不能显示 | C4 用自制图先试 |
| 宽精灵表打开以后，三种启动的选曲图都对 | C7 |
| 运行层现在只认 MP4，WebM 一进歌多半闪退【静】 | C9 |
| 封面和小图的安卓实现，真包的静态背景 | K7，封面和小图再由 D2 看 |
| 三种坏 MP4；超过 512 MiB 的影片应退回封面，现在整首不收 | K8 |
| 跨包查找、同名素材改号和内容复用 | K9 乙，Core 归 K15 |
| 影片真的在动、3D 里有人；1080p 影片的负载 | D2、D4 |

## 归属

| 类别 | 路径 |
| --- | --- |
| 内核 | `modkit/Sources/PJDModKit/` 的 `Artwork`、`Atlas`、`Covers`、`DeviceCovers`、`DeviceSprites`、`SpriteDB`、`DeviceMovie`、`Media`、`StaticMovie`、`MovieChroma`、`DeviceScenes`、`DeviceSceneFacts`、`DeviceSceneLayer`、`DeviceSceneTables`（都是 `.swift`） |
| 安卓内核 | `modkit/Sources/PJDModKit/` 的 `AndroidStill.swift`、`AndroidThumbnail.swift`、`AndroidSceneFields.swift`、`AndroidSceneLimits.swift`、`AndroidScenePreview.swift`、`AndroidMotion.swift`、`AndroidSceneTables.swift` |
| 插件 | `features/` 的 `wide-sprites`、`edit-motion-stop` |
