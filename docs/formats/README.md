# 文件格式索引

要读写一种文件，先在这里查它归谁、怎么判同号、哪段代码处理、容易错在哪。收不收、听谁的在 [MOD 规则](../MODS.md)。

| 已经写好的单页 | 内容 |
| --- | --- |
| [成绩身份](identity.md) | 包身份、歌的 id、成绩键、整曲修订，和固定用例 |
| [普通模式曲号与 iOS 移植](pv-range.md) | 原号分配、Eden 预设、可共用的文件和真机验收 |
| [交给游戏的表](tables.md) | 歌单、衣装名、补字三张表，路径表 |
| [内核调用接口](kernel.md) | C 函数、进度和取消、设备操作的请求和应答 |
| [歌曲表](pv_db.md) | `mod_pv_db.txt`、日版歌表、选曲列表、主音轨 |
| [谱面](dsc.md) | DSC 的字流、参数个数、去场景 |
| [场景表与画面](scenes.md) | 预览与应用、限额、三维歌表和参数文件 |
| [舞台与模型](scene_models.md) | 舞台、模型组、网格、贴图编号 |
| [机关与动画](scene_effects.md) | 三维特效、二维动画和手持物 |
| [动作](scene_motions.md) | 登记、正文偏移、动作头和截段 |
| [衣装与配饰](costumes.md) | 菜单号、COS、角色部件、预览、名称、拥有清单和物理文件 |
| [精灵登记表](spr_db.md) | `spr_db.bin` 原表和宽表 |
| [贴图和图集](texture.md) | 图集成员、TXP、BC3、小图格 |
| [FArc 归档](farc.md) | 三种归档的目录和压缩 |
| [DMROMFS1](dmromfs1.md) | 单文件镜像 |
| [模块改写配方](recipe.md) | 三类记录、来源偏移和完整性核对 |
| [演奏测试](play.md) | 演奏事件、音符键位、测试命令、计时与结果 |

表里“补单页”的意思是还没有单页，做那张卡时要补一页，并从上面这张表链接。

**代码** 默认在 `modkit/Sources/PJDModKit/`，省去 `.swift`。它从 PJDIOS `ba4bea4` 导入（A1），来源见[第三方清单](../../THIRD-PARTY.md)。只写文件和函数名，不写行号，因为改过以后行号会变。代码和规则不一致的地方见 [MODS 第 14 节](../MODS.md#14-规则和现有代码的差别)。

**出处** 【静】没有另写的，都是读 PJDIOS 代码得来，PJDIOS 在 iPad 上用过，安卓上还没跑。DML 的登记表机制见 [DatabaseLoader](https://github.com/blueskythlikesclouds/DivaModLoader/tree/0abc2c89229c4b307bfa1555656c54c2e5cff480/Source/DivaModLoader)。做法可参考社区教程：[歌曲](https://gamebanana.com/tuts/15681)、[小图](https://gamebanana.com/tuts/19037)、[静图](https://gist.github.com/ggab3/5f88287cbdc8dc2a20040db4f9ceb08d)、[歌词](https://gamebanana.com/tuts/16391)、[独立歌词](https://gamebanana.com/mods/414986)、[Edit](https://gamebanana.com/tuts/19886)、[界面](https://gamebanana.com/tuts/15615)、[衣装](https://gamebanana.com/tuts/15928)、[布料](https://gamebanana.com/tuts/16048)、[材质](https://gamebanana.com/tuts/16887)。教程讲的是 PC 版，不能证明日版的字节布局。

## 1. 写给游戏的位置

现在的代码写四份输出，前三份是整层，最后一份是资源文件。

| 输出 | 写什么 |
| --- | --- |
| 歌曲 | 在原版 `rom_switch/rom/pv_db.txt` 的完整副本里插入新行，原有的行不动；整份 `gm_pv_list_tbl.farc`、宽格式 `spr_db.bin`、共用小图集、`fontmap.farc` |
| 场景 | `rom_switch_dlc/dlc_patch/rom/` 下，`mod_` 换成 `dlc_patch_` 的增量表。放 3D 的歌在这里另写一整行，`date` 加 1，谱面名改成 `_3d.dsc` |
| 衣装 | 同一目录，前缀 `end_`，另写两张“已拥有”清单 |
| 资源 | 同一目录，按日版的文件名整份放 |

- 游戏按前缀找增量表。`end_` 和 `dlc_patch_` 游戏会找，`end_` 官方没用过。`dlc19_` 已归官方 DLC 47025，用了会盖住它的表。
- 【静】歌曲层按发号结果写完整的运行号。歌表键、谱、音轨、影片、封面组和归档文件名的数字至少三位，超过三位保留全部数字。选曲列表按原行数追加，行内的 `id` 写运行号。撞号另发时，资源路径随运行号改，原件不改。
- 没有新行就不写空表。
- 日版对同号的两行取 `date` 大的那行，不看先后。
- 所有启用的包最后合成**一张路径表**，不能一个包挂一个根。原因和格式见[交给游戏的表](tables.md)。
- **底一直挂着**，没有 MOD、不带 MOD 启动时也挂。里面有一份加宽的官方 `spr_db.bin`，因为宽精灵表插件从 C7 起常开，读不了官方的窄表。
- 【静】没装 DLC 11、15 时，日版不去找 `dlc_patch` 目录，上表后三行全都不生效。C7 改 `main` 的 `0x1f18b8` 一处（`e0030036` 改成 `1f2003d5`），让它总是去找。

## 2. 22 种登记表

路径从每个生效的 `rom/` 算起。日版给每件新素材重新发内部号，并同时改掉所有引用。没核过的键不猜：认得出文件就留着并写明。

| # | 输入 | 判同号靠什么 | 写出 | 代码 | 卡 | 容易错在哪 |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | `mod_pv_db.txt` 歌曲 | 原曲号，整首比 | 见第 1 节 | `Catalog`、`DeviceSongFields`、`CatalogMerge` | K6，[单页](pv_db.md) | 五个必需键缺一个，游戏就当没有这首歌 |
| 2 | `mod_pv_field.txt` 各档的场景段 | 曲号、难度、槽、完整字段名 | `dlc_patch_pv_field.txt` | `AndroidInput` 的 `sceneFields`、`DeviceSceneLayer` 的 `scenePV` | K9，[场景](scenes.md) | 它是补充，不查五个歌曲键。没有前缀的 `pv_field.txt` 只取本包歌曲的行 |
| 3 | `2d/mod_spr_db.bin` 图集、图、纹理 | 集和图各有 ID 和名字，小图按图名 | 场景、衣装各一份 | `SpriteDB`、`DeviceSceneTables`、`DeviceOverlays` | K7、K9、K10，[单页](spr_db.md) | 组内序号和组号的位数随宽窄表变。源号可能大于有符号 32 位 |
| 4 | `2d/mod_aet_db.bin` 二维动画 | 集 ID 和名、场景 ID 和名，指向图集 ID | `dlc_patch_` | `DeviceSceneTables` 的 `AetDB` | K9，[场景](scene_effects.md) | 游戏按最大号开数组，不能照抄大号。效果号大于 83 时，集、场景、表内引用要一起改 |
| 5 | `objset/mod_obj_db.bin` 模型集、网格 | 集 ID 和名；网格按集号加组内 ID，也按名字找 | 场景、衣装各一份 | `DeviceTables` 的 `ObjectDB` | K9、K10，[场景](scene_models.md) | 网格里的组号只有 16 位。漏改名字会改到官方同名舞台 |
| 6 | `objset/mod_tex_db.bin` 贴图 | 贴图 ID 和名 | 场景、衣装各一份 | `DeviceTables` 的 `textureDB` | K9、K10，[场景](scene_models.md) | 只换表不换模型里的号会串图。号太散会多占内存 |
| 7 | `auth_3d/mod_auth_3d_db.bin` 镜头、机关、特效 | `uid.N.org_uid`，没有时才用行号 | `dlc_patch_` | `DeviceSceneTables` 的 `sceneUIDs` | K9，[场景](scene_effects.md) | 扩展名是 bin，内容是文本。只登记真有的成员，缺成员会崩 |
| 8 | `mod_stage_data.bin` 舞台 | 舞台名 | `dlc_patch_` | `DeviceSceneTables` 的 `stageRows` | K9，[场景](scene_models.md) | 关联的模型组、机关、碰撞一个都不能漏。UID 列表以 `0xffffffff` 结束 |
| 9 | `rob/mod_mot_db.farc` 动作 | 组 ID 和名、动作 ID 和名 | `dlc_patch_` | `DeviceSceneTables` 的 `MotionDB` | K9，[场景](scene_motions.md) | 骨名表的 255 项必须和日版完全一样，错了影响全游戏 |
| 10 | `mod_gm_module_tbl.farc` 衣装菜单 | `module.*.id` | `end_`，加拥有清单 | `DeviceCostumes`、`DeviceOverlays` | K10，[衣装](costumes.md) | 菜单和歌表里的 COS 比角色部件表大 1 |
| 11 | `mod_gm_customize_item_tbl.farc` 发型、配饰菜单 | `cstm_item.*.id` | `end_`，加拥有清单 | 同上 | K10，同上 | 发型和配饰共用号。绑定的衣装号要另外改 |
| 12 | `mod_chritm_prop.farc` 角色部件 | 每个角色各自的 `cos.*.id`、`item.*.no` | `end_` | 同上 | K10，同上 | 不同角色可以同号 |
| 13 | `osage_play_data/mod_opd_db.txt` 布料预计算 | 没核过，名字会重复 | 不写 | 无 | 不做 | 日版用不上。Edit 歌的 `use_osage_play_data=false` 仍要照顾 |
| 14 | `mod_hand_item_data.txt` 手持道具 | `data.N.item_str`，`uid` 另发 | `dlc_patch_` | `DeviceScenes`、`DeviceSceneLayer` | K9，[场景](scene_effects.md) | 模型网格名要一起改。缺道具只写一句，不算缺舞台 |
| 15 | `skin_param/mod_sp_skp_db.txt` 皮肤参数索引 | 动作或 PV 的行号和子项下标 | `end_` | `AndroidSkin` | K10，[物理参数](costumes.md#物理参数) | 从 0 计数，同名不合并，只随衣装带实际引用的归档 |
| 16 | `skin_param/mod_osage_setting.txt` 物理设置 | `cat.N.name`、`obj.N.name` | `end_` | `DeviceCostumes`、`DeviceOverlays` | K10，[物理参数](costumes.md#物理参数) | 类别改了名，对象里的引用也要改 |
| 17 | `mod_gm_plate_tbl.farc` 名牌 | 没核过 | 不写，留原件 | 无 | 不做 | 没有样本 |
| 18 | `mod_gm_collection_card_tbl.farc` 收藏卡 | 没核过 | 不写，留原件 | 无 | 不做 | 没有样本 |
| 19 | `mod_module_info.txt` 衣装拥有清单 | — | 不读输入，按生效的衣装写 `end_module_info.txt` | `DeviceOverlays` 的 `menu` | K10 | `module.N` 从 1 数起，另写 `module.length`。照抄 PC 的号会解锁错的衣装 |
| 20 | `mod_customize_item_info.txt` 配饰拥有清单 | — | 同上，`end_customize_item_info.txt` | 同上 | K10 | 别和 `dlc10_customize_item_info.txt` 混，见 [DMROMFS1](dmromfs1.md) 末尾 |
| 21 | `mod_rob_sleeve_data.txt` 袖子 | 没核过 | 不写，留原件 | 无 | 不做 | 没有样本 |
| 22 | `mod_pv_weight_db.txt` 权重 | 没核过 | 不写，留原件 | 无 | 不做 | 没有样本 |

【实，仅电脑】两个本机包的 `sp_skp_db` 各有 417 个动作项，却只有 416 个名字；Core 的 `opd_db` 有 807 项、794 个名字。所以第 13、15 项不能按名字去重。

## 3. 必须整份写的文件

这些不走前缀，只能写完整副本，日版原有的内容一项都不能少。

| 文件 | 怎么写 | 代码 | 卡 |
| --- | --- | --- | --- |
| `gm_pv_list_tbl.farc` | 原有的槽和次序不动，往后追加 | `PVList` | K3，[单页](pv_db.md) |
| `2d/spr_db.bin` | 日版原表加宽，再追加。没有 MOD 时用底里那份只加宽的 | `SpriteDB`、`Covers` | K3、C7、K7，[单页](spr_db.md) |
| `2d/spr_sel_pvtmb.farc` 共用小图集 | 日版的这份是**加密归档，不解密**。可用自备明文 `spr_sel_pvtmb.bin` 合图，仅供自用。没有明文时写[独立组](spr_db.md#独立小图组) | `Atlas`、`Covers`、`DeviceBase` | C4、K7 |
| `fontmap.farc` | 第 15、17 号字表追加新字，其余原样。这份没有加密；字库**贴图**归档是加密的，不解密，字形由宿主在贴图上传后补 | `ChineseFont` | K7、C8，补单页 |
| `pv_db_switch.txt` | Mix Mode 的曲库，不写，只认里面的号已被占用 | `CatalogMerge` 的 `reservedIDs` | K3 |

## 4. 导入

| 文件 | 用来做什么 | 代码 | 卡 | 容易错在哪 |
| --- | --- | --- | --- | --- |
| `config.toml` | 包名、作者、开关、内容目录。身份相同就是更新 | `TOML`、`DML` | K5，更新是 K12 | `include` 是字符串等于没给。语言目录下面还有一层 `rom/` |
| ZIP | 自己解 | `Archive`、`ZIPNames` | K5 | 文件名有 UTF-8、日文、简中三种编码，规则见 MODS 第 1 节 |
| 7z、RAR4、RAR5 | libarchive 解 | `Archive` | K5 | RAR4 第一卷解到最后像是正常结束，要先认出分卷。一个压缩包里可能有几个 MOD |
| `mod.json`、`preview.png` | 来源和预览，不决定身份 | 无 | K5 | 只有预览不等于有能用的内容 |
| `lang2/mod_str_array.toml` | 衣装名、配饰名 | `DeviceCostumes`、`DevicePackFiles` | K10，补单页 | 位置固定。旧号写法要减掉 PC 的偏移，见 MODS F02 |
| 属性文本（各类 `.txt` 表） | 共用的读写 | `DeviceTables` | K6 | 写出时完整键按 UTF-8 字节排序，`10` 排在 `2` 前面。游戏用二分查找，次序错等于没有 |
| PC 音效菜单 `gm_btn_se_tbl.farc` 等四份 | 认出来，不用 | 无 | K10 | 不是增量表，也不是 `sound/*.farc` |
| `str_array.bin`、`*.xml`、`*.bak`、`cover_db.toml` | 认出来，不用 | 无 | K5 | 按文件名满盘搜会读到备份 |
| `.dll` | 只列名字，不解、不执行 | `DML` 的 `dllNames` | K6 | `dll=[""]` 不等于有插件 |
| New Classics 的 `nc_db.toml`、`script_nc/` 等 | 认出来，不进普通谱、不进修订 | 无 | K6 | 同一个包里的普通谱照收 |
| `.ass`、`.vtt`、`gm_module_pose_tbl.toml`、`photo_print/` | 认出来，不用 | 无 | K5 | 字幕不是歌词 |

## 5. 谱面、歌词、声音

| 文件 | 代码 | 卡 | 容易错在哪 |
| --- | --- | --- | --- |
| `script/*.dsc` | `DSC`、`DeviceCharts` | K6，[单页](dsc.md) | 游戏最多读 180000 字节。不能按文件名猜难度。时间倒退不能重排 |
| 歌表里的 `lyric.*` 和谱里的歌词指令 | `PackChecks`、`DeviceSongFields` | K14、C2 | 按字节数算长度，不是字数。明写空值、缺键、`-1` 清屏是三回事 |
| `lyrics_eden/*.toml` | 无 | 首版不做 | 只有 Core 有，见 MODS E04、E05 |
| `lyrics/*.toml`、`rom/lyrics.txt` | 无 | 不做 | 认出来并写明 |
| `sound/song/*.ogg` | `Audio` | K6，[歌曲表](pv_db.md) | 2、4、8 声道都有。X 的 807、817 主音轨没有结束页，后面全是零，不收【实，仅电脑】 |
| `another_song.*`、`ex_song.*` | `Catalog`、`VoiceRows` | K14 | 0 号是原唱。`ex_song` 是按角色自动换的，不进手选列表 |
| `core-voices.tsv` | `CoreAudio`、`VoiceRows` | K15 | 四列：`pv`、`index`、`file`、`sha256`。7 首官方歌共 10 条 |
| `sound/bgm/*.ogg` | `DeviceResources` | K10 | 能整份换，和 `sound/song/` 不同 |
| `sound/*.farc` | `DeviceResources` | K10 | 缺一个日版成员就不换。写成不压缩的 |

## 6. 归档、图和字

| 文件 | 代码 | 卡 | 容易错在哪 |
| --- | --- | --- | --- |
| `FArc`、`FArC`、`FARC` | `DeviceArchives`、`FArC` | K1，[单页](farc.md) | 大小写有意义。加密的不解 |
| `2d/spr_*.farc` | `DeviceSprites`、`Artwork` | K7、K10，[单页](texture.md) | 换图集要按日版的图名和次序重排，缺一张就整份不换 |
| 图集和模型里的贴图 | `DeviceModels`、`Artwork` | 同上 | 2 是 RGBA8，6 是 DXT1，9 是 DXT5。不能从名字猜 |
| `2d/spr_sel_pv*.farc` 封面 | `DeviceCovers`、`Covers` | K7 | BG、JK、LOGO 三张。图名里的数字不一定是曲号 |
| `2d/spr_sel_pvtmb*.farc` 小图 | `DeviceCovers`、`Atlas` | C4、K7 | 按图名找，再找 `_EX`。旧合集不能整份盖 |
| 静图背景 | 还没有，现在编成静止影片 | C4 试，K1 写，K7 用真包看 | 1280×720 的 IMAGE 图、`field.length=1`、`field.01.spr_set_back`、谱开头的 `CHANGE_FIELD(1)` 缺一不可 |
| 衣装、配饰的缩略图 | `DeviceCostumes` 的 `preview` | K10 | 只留最大两级，留整串时连翻列表内存会一直涨 |
| `fontmap.farc`、补字 | `ChineseFont`；宿主在 `native/session` | K7 写表，C8 画字形，补单页 | 每组 270 格，一共 4 组。格子 40×40，要对齐 BC3 的块，错位会伤到旁边的字 |

## 7. 影片

由 [DeviceMovie](../../modkit/Sources/PJDModKit/DeviceMovie.swift) 处理，验收方法见[影片卡](../cards/media.md)。

| 文件 | 要点 | 容易错在哪 |
| --- | --- | --- |
| `movie/*.usm` | 取出视频块，不重编码 | 先按歌表写的路径找，再试同名的 `.usm`、`.mp4`，都没写才按**原曲号**找。扩展名和内容常常对不上 |
| USM 里的 VP9 | 取 IVF 的时间基和每帧时间戳，转成毫秒，正好半毫秒取偶数 | 只收 profile 0、8 位 4:2:0，宽 180–4096 且为偶数，高 180–2304 |
| USM 里的 H.264 | 按解码次序写样本，按 POC 排显示次序。`ctts` 与 `elst` 共同还原显示时间 | `@SFV` 的 `+16` 是块时标。首个视频块 `+20` 除以 100 给出帧率，2397、2997、5994 分别取 24000、30000、60000 除以 1001。VUI 不参与换算 |
| 写出的 WebM | 文件名仍是 `pv_<运行号>.mp4` | 要有 SeekHead 和 Cues，否则开头会丢画面 |
| `movie/*.mp4` | 检查后原样用。逐行 8 位 4:2:0，Baseline、Main、High 到 5.1，宽 48–4096，不分段 | 至多一条 `mp4a`，音频条目的前 28 字节后须有 `esds`。按描述长度和标志跳过可选字段，解码配置的对象类型必须是 `0x40`。拒绝主品牌 `qt  ` 和 `ctts` 版本 1 |
| MP4 样本描述 | `stsd` 的条目数须与实际相符且大于零。同轨的每份描述都要合格，所有视频条目的宽高须一致 | 不依赖 `stsc` 判断使用了哪些描述。每个 `avcC` 只核首份 SPS。任一视频条目尺寸不同都不交给播放器 |
| MP4 时长 | `stts` 各段的帧数乘以每帧时钟，累加后按 `mdhd` 时间基拆成整秒和余数，结果取整毫秒 | 总时钟须能用 64 位无符号整数表示，帧数和应答毫秒须能用 64 位有符号整数表示。超界按“文件不完整”处理 |
| 起播和时长 | 谱里原有的第一个 `67 1` 决定起点，没有就放在 MUSIC_PLAY 处 | 影片比歌短超过 0.5 秒才提示黑尾，不改谱。宽高比与 16∶9 相差超过 0.02 才提示拉伸 |

## 8. 场景和衣装

[场景](scenes.md)归 K9，由 `DeviceScenes`、`DeviceSceneTables`、`DeviceSceneLayer` 处理。衣装和整份替换归 K10，分别用 `DeviceCostumes` 和 `DeviceResources`。

| 文件 | 要点 | 容易错在哪 |
| --- | --- | --- |
| `auth_3d/*.farc`、`.a3da` | 按新类别名写成**不压缩**的 FArc | 压缩了游戏读不出也不报错，镜头和机关就不动 |
| `CAMPV*`、`ITMPV*` 等带号的名字 | 按运行号重建 | 类别、UID、归档、成员要一致。不能全文替换数字，长度变了会破坏内部偏移 |
| `rob/mot_*.farc` | 按组或单个动作写出，重新登记 | 登记的比实物多时，只跳过缺的那个 |
| `rob/mothead_*.bin` | 改组号、首尾号、停止标记 | 首帧的 `0x40` 标记和 `edit-motion-stop` 插件配套，否则该停的动作会一直循环 |
| `2d/aet_*.bin` | 改场景号、图号 | 图集、图号、动画要齐 |
| `2d/spr_gam_*.farc`、`spr_edit_*.farc` | 特效图和编辑背景 | 没有登记表的不能给别的包用 |
| `objset/*.farc`、`*_obj.bin`、`*_tex.bin` | 模型、材质、贴图号按映射改 | 只改自己的名字和贴图，别人的引用不动。同名替换会影响所有用到它的歌 |
| `light_param/*.txt`、`ibl/*.ibl`、`stage_param/*.txt` | 跟着舞台改名，或整份替换 | 漏改会没有环境光、碰撞或风 |
| `light_param/light_pv*.farc`、`particle/`、`pv_expression/`、歌曲的 `material_adjust_param/` | 首版不放，去掉引用并写明 | 去掉文件时也要去掉表里的引用 |
| `add_param/pv_*.adp`、`pv_param/pv*/*.txt` | 改路径里的号，内容不动 | 前者有下划线，后者没有 |
| `skin_param/ext_skp_*.txt` | 跟着衣装的部件走 | 和物理设置的类别配对 |

## 9. 成绩、库和做底

| 文件 | 谁写谁读 | 卡 | 容易错在哪 |
| --- | --- | --- | --- |
| `eden144.tsv` | 随 PJDIOS 导入，在 `profiles/0100F3100DA46000/` | K4，[身份](identity.md) | 三列：`slot`、`id`、`lock`。861、899 不在里面。不许改 |
| `held-songs.tsv`、`reviewed.tsv` | 同上 | K4 | 前者是同作者表外的 38 首，按普通歌的规则收，收得下 34 首；后者是 PJDIOS 核过的例外谱 |
| `roster.tsv`、`names.tsv`、`font.tsv` | 内核写，会话和插件读 | C2 读前两张，C8 读 `font.tsv`，[单页](tables.md) | 要和同一次应用的结果一起换 |
| 原版存档 | 游戏读写 | C2 | 300 个成绩槽，每槽 `0x11F4` 字节。导入的歌不占 |
| `records.sqlite3` | `features/song-limit/native/extension.c` 读写 | C2，[身份](identity.md) | 等原版存档提交成功才写 |
| 发号账本、库、方案、`result.json` | 内核自己读写，不给游戏。启动检查只看 `result.json` | K4、K5，中断和清理是 K13 | 格式由 K4、K5 定，可以改，改了就请玩家重新导入。账本不能跟着库一起清 |
| 做底的事实清单 | `DeviceBase`、`DeviceFacts`、`DeviceSceneFacts` | K3 | 官方曲号按全部 DLC 保留，动作和素材只算装了的 |

## 10. 游戏包和生成物

| 文件 | 卡 | 要点 |
| --- | --- | --- |
| `DMROMFS1` 镜像 28 份，清单 `images.tsv` | A3、B3，[单页](dmromfs1.md) | 本体一份，DLC 27 份 |
| NSP、XCI、NCA、CNMT、RomFS、ExeFS | E1，补单页 | 不能按文件名判断齐不齐。日志和界面不许出现密钥 |
| [代码改写配方](recipe.md) | S3、E3 | 不含原游戏指令，见[规格](../SPEC.md)第 5 节。只产出改写后的模块、`fixups`、`gates`，不带 `cuts`、`obs`、`sites` |
| 着色器任务表、`shaders.dmsv` | B2、E4 | NX2Android 的工具生成，见它的 `nxnative/dm/android/tools/dmsv.py` |
