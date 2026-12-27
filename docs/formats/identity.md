# 歌曲身份和成绩

哪些成绩算同一首歌、同一版谱。日版 1.0.9。收歌规则见 [MODS](../MODS.md)。

**改了这里的算法，玩家的成绩就接不上了**，所以必须和 PJDIOS 逐字节相同。换方案、换背景、调次序、停用、删掉再导入，成绩都还在。

三个标识都是 UTF-8，按字节相等判断。

| 名称 | 用在何处 | 例 |
| --- | --- | --- |
| 包身份 | 库里的更新与方案 | `mods-demo-alice-8ce45ac7` |
| 歌的 id | 绑定一个包中的原曲号，也用来给歌发号 | `mods-demo-alice-8ce45ac7-1369` |
| 成绩键 | 歌单第二列和 SQLite 的 `song` | `mods-demo-alice-8ce45ac7-1369/pv-1369` |

**原曲号**来自 MOD 作者的歌表，**运行号**是给日版菜单发的 1 至 999 号。运行号可以变。成绩库的主键还包括整曲修订、规则指纹和模式。官方歌留在原版的 300 个槽里，导入的歌都写扩展库。

代码在 `modkit/Sources/PJDModKit/`，用例在 `modkit/Tests/PJDModKitTests/`，都从 PJDIOS 导入，见[来源](../../THIRD-PARTY.md)。

【实，仅电脑】下面的固定用例都用独立的 Python 重算过，全部相符，不需要游戏文件。Swift 代码在安卓上还没跑过。例子里的 `␀` 表示一个零字节，`U+0307` 是单独的组合点。

## 1. 从配置到包身份

【静】`DML.swift` 的 `packagePrefix`、`identityPrefix`、`identityLowercase`，`TOML.swift`，`JSON.swift` 的 `truth`、`pythonString`，`Representation.swift`。

1. 取实际根的 `config.toml`，跳过开头的 UTF-8 BOM。取值先按 TOML 解引号和转义。下文“有值”排除缺项、假、数值零、空串、空数组和空表。空格是内容。不要裁空格、统一大小写或给配置值做 Unicode 归一化。
2. `id` 有值时原文就是它，不拼作者。否则原文是 `name`、单字节 00、`author` 依次拼接。作者无值取空串，仍要 00。`mod.json` 的网站号、版本、显示名翻译和开关都不参与。
3. 名字无值时用实际含配置的文件夹末段。配置就在压缩包根时，用压缩包名去最后一段扩展名。只对这个替代名做 NFC，保留空格、大小写、版本尾巴和网站后缀。用原来的输入名，不能用暂存目录名。若靠它算身份，提示“这个包没有写名字，换了文件名再导入会当成另一个包”。
4. 取原文 **原始 UTF-8 字节**的 SHA-256，从左取 8 个小写十六进制字符作尾码，不能先转小写。
5. 短名另算。以 00 切段，各段用 `en_US_POSIX` 做 Unicode 整串小写转换，按原样以 00 接回。取转换后连续的 ASCII `[a-z0-9]+` 片段，用单个 `-` 连接。没有片段用 `pack`。拼好截前 32 个 ASCII 字节，截到 `-` 也保留。
6. 拼成 `mods-<短名>-<尾码>`。相同包身份算更新。通常同名同作者即可，有显式 `id` 时以它为准。两个不同的显式 id 即使显示名相同也要分开。

兼容值的表示按上述 `pythonString`。字符串直接用原文。布尔写作 `True`、`False`，整数十进制，浮点用 Double 的最短往返表示，保留浮点小数点，指数形式用小写 e 和带符号至少两位的指数，原结果以 `e+15` 结尾时改为一位小数的定点式。数组用方括号，表用花括号和输入键序，项间 `, `、键值间 `: `，末项无逗号。嵌套字符串及键按 Python `repr`，优先单引号，只含单引号却不含双引号就用双引号。反斜杠、选中的引号、制表、换行和回车分别转义。其他不可打印字符按码点宽度用 `\xhh`、`\uhhhh`、`\Uhhhhhhhh`，小写十六进制。普通空格保留。例 `id = ["A", 3]` 取 `['A', 3]`。

### 包身份向量

`SongTests.swift` 的前九例直接给原文，不能再补 00。小写结果也要验，逐字符转换会漏掉希腊语尾字形。

| 原文 | 整串小写结果 | 包身份 |
| --- | --- | --- |
| 中文 | 中文 | `mods-pack-72726d88` |
| かな | かな | `mods-pack-384231ea` |
| ＡＢＣ | ａｂｃ | `mods-pack-7410406b` |
| É | é | `mods-pack-a755f65d` |
| ß | ß | `mods-pack-cd3a7e92` |
| İ | i 后接 U+0307 | `mods-i-a65018cf` |
| ΟΣ | ος | `mods-pack-f286d82b` |
| DEMO_01/中文İΣ | demo_01/中文i 加 U+0307 再接 ς | `mods-demo-01-i-1f71f55b` |
| 曲名␀作者 | 曲名␀作者 | `mods-pack-c61e00bb` |

同一用例的后五例配置为空。每个目录分别给 NFC 和 NFD 两种输入，期望相同。以下各原文的末尾都有 00。

| 目录 | 包身份 |
| --- | --- |
| ガイドパック | `mods-pack-3c431d65` |
| Pokémon | `mods-pok-mon-749896ed` |
| 한국 | `mods-pack-5c28040a` |
| はなび | `mods-pack-84febc0d` |
| 歌包 | `mods-pack-5afe0fff` |

补充的边界，未列的配置项均省去。

| 输入 | 包身份 |
| --- | --- |
| `id="song"` | `mods-song-63f75c89` |
| `name="song"` | `mods-song-d2df46bb` |
| `name="Song"` | `mods-song-5176eb41` |
| `Demo_123_site8.zip` 根配置无名 | `mods-demo-123-site8-9cf0cf3c` |
| id 由 31 个 a 加 `!bb` 组成 | `mods-aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa--258a2551` |
| `name="Pokémon"`，NFC，`author="Dev"` | `mods-pok-mon-dev-ea564b56` |
| 同上，仅名字改为 NFD | `mods-poke-mon-dev-40bc2641` |

## 2. 从包身份到成绩键

【静】`DML.swift` 的 `discoverSongs`，`Catalog.swift` 的 `pvName`，`Readback.swift` 的 `SongIdentity`。原曲号为 1 至 2147483647，拼接时用不补零的十进制，所以 `pv_065` 拼 `65`。

- 普通包用 `<包身份>-<原曲号>` 作歌 id。Eden 的作者精确为 `Eden Project Team` 且原曲号命中 `profiles/0100F3100DA46000/eden144.tsv` 里某行 id 的最后一段时，直接用那一行的 `id` 和 `slot`。现在的代码还没有这一步，由 K4 加。不从包名、谱面、标题或 `lock` 猜。其余按普通包。表内 144 个槽为 837 至 982 中除 861、899 之外的号，以逐行实际值为准。
- 成绩键一律为 `<歌 id>/pv-<原曲号>`，全串匹配 `[a-z0-9_-]+/pv-[0-9]+`。导入的歌即使原号和官方一样，也用另发的运行号和自己的成绩键。只有另唱的官方行不在扩展歌单里。
- 同一原号两份有效自带谱各算各的。隐藏下方包不删记录。上方只有翻唱且无自带谱时，继承有效原歌的整套谱、版次、运行号、歌 id、成绩键和修订。原歌若是另一个 MOD 的 701，不能因同号去借教学曲的成绩。

两组自制例，原曲号均为 1369，曲谱用第 4 节 A、B。

| 项目 | 普通包 | Eden 包 |
| --- | --- | --- |
| 配置（均未写 id） | name 为 Demo，author 为 Alice | name 为 Eden，author 为 Eden Project Team |
| 包身份 | `mods-demo-alice-8ce45ac7` | `mods-eden-eden-project-team-6eca0274` |
| 运行号 | 假设分到 983 | 表第 63 行给 900 |
| 歌 id | `mods-demo-alice-8ce45ac7-1369` | `edenclubmixpack-1369` |
| 成绩键 | `mods-demo-alice-8ce45ac7-1369/pv-1369` | `edenclubmixpack-1369/pv-1369` |
| 难度、版次、原谱 | easy 0 A | hard 0 A、extreme 1 B |
| 整曲修订 | `e9f272ab37845220ee974babaa9e85006b429b8e1af51acafc7136782e2fa818` | `3dc6378925e12081874198e423285527c99be0adc98a35c3dd7b65a572d12ced` |
| 极限难度掩码 | 0 | 2 |

Eden 例只把作者换成 Other，成绩键变为 `mods-eden-other-6584c25f-1369/pv-1369`。不再固定为 900。

## 3. 哪些谱算进整曲修订

这张表决定修订，**发布以前要定住**。发布以后就算放宽了能玩的谱，旧成绩的修订仍按这张表算。New Classics 的风格和成绩不进来。现在的代码做不到的，见 [MODS 第 14 节](../MODS.md#14-规则和现有代码的差别)的 T 行。

先按[歌曲规则](../MODS.md)判定生效行，每首独立选谱。只从这条歌的自带普通谱取，按 easy、normal、hard、extreme 顺序，各档按原索引递增。先判这一张能不能收，收下才占版次。留下的槽向前排紧，重写 `length`，保留实际版次。不因文件名、文件摘要相同去重。

| 编号 | 什么时候排除 | 一个输入及结果 | 说明 |
| --- | --- | --- | --- |
| I01 | 非当前歌行，或普通表没有列入 | 包乙的 31 被甲盖住，乙的 EX 不拼给甲 | 按包的次序选整首 |
| I02 | 非四档普通谱 | `encore`、Mix Mode、`nc_db.toml`、`mod_nc_pv_db.txt` 或 `script_nc/` 的 CONSOLE 谱均不计。另有普通谱只计普通谱 | 普通谱不加风格这一维 |
| I03 | 长度丢失、非整数或不为正的档无有效行，超界槽也不算 | `length=1` 忽略索引 1。若为 2 且只有索引 1，仍检查它 | 非整数只损失这一档 |
| I04 | 缺 `script_file_name` 或本包无对应文件 | 仅另一包有 E，自己有 H，修订只有 H。任意合法相对文件名均按表找，大小写不敏感 | 不按文件名里的曲号和难度筛 |
| I05 | 版次缺失、非整数或不在 0、1 内 | `edition=2` 那张去掉，0 仍在。`version` 不代替 `edition` | 只丢这一张，不连累整首 |
| I06 | 同档版次重复，先前已有**收下的**同版次且本行 `attribute.extra=1` 时先改为 1，再判重复 | 依次给 0、带 extra 的 0、1，留下 0 和改成 1 的第二张。单独的 1 移到槽 0 仍是 1 | 按整数比较。easy 也能有 1 |
| I07 | 文件不足 8 字节、非整字、未知指令或参数不足 | 头后为 `1,0,111,0` 或 `1,0,6,0`，各丢这张，报告原字节位置 | 只丢这一张 |
| I08 | 头未知，或原谱超出 180000 字节读取窗口 | 180004 字节不收。头 `0x12020220` 能完整解析则收 | 本机有 103 张这种谱头，核过能读完整 |
| I09 | 没有 TIME、起音不早于结束，或 MUSIC_PLAY、PV_END、END 任一缺失或多次 | 1375 两张缺 END 与 PV_END，均不计。`TIME → PV_END → PV_END → END` 的别的谱不计 | 不加、不挪、不删时点来凑数。**例外 7 张**，按原谱摘要认，照收，见表后 |
| I10 | END 后还有非零内容 | 887 两张尾部各有 20 字节，均不计。连续两个 END 也违背 I09 | 按整流严格判 |
| I11 | 出现负 TIME | 1007 Hard 首个负时点发音符，整张不计 | 负时点即使未发音符也拒 |
| I12 | TIME 小于此前最大值，直到恢复到该值之前出现演奏或歌词指令 | `TIME 120 → TIME 80 → TARGET → TIME 120` 丢该张，去掉 TARGET 则收 | 空段和只有画面指令的段都收，原位保留 |
| I13 | 无 TARGET（6） | 普通谱仅有场景，另配 NC 谱，两份都不进入普通修订 | 和 PJDIOS 相同 |
| I14 | 任一 TARGET 类型不在普通集合 | 8800 含类型 8、10，不能只删这些音符 | 和 PJDIOS 相同 |

- **9 张 Doatz 谱和 PJDIOS 一样算**，这样成绩身份和 iOS 相同。【实，仅电脑】7 张末尾有两个 PV_END：3319 Hard、3328 Extreme、3332 Hard、3336 Extreme、3337 Extreme、3347 Hard、3347 Extreme。检查时跳过多出的那个，修订仍用原谱全部字节算。3358 的 Hard、Extreme 在曲终后还有音符，见第 4 节第 1 条。名单按摘要写死在 `Tables.v589824.generated.swift` 的 `_DOUBLE_END`、`_REVISED`，别的谱不套用。
- I08 所认十六进制头为 `11062018 12020220 13013121 13081522 13122519 14012316 14031318 14050921 15021718 15122517 16030121`。声明高于 PC 上界时先按歌表判整条无效。其余以文件头为准，写出时更正声明。应用输出也须在 180000 字节内，背景或补词引起的超长不反向重算源谱身份。
- I12 以 10 微秒为一刻。`TIME` 只推进检查，段内 `0、6、24、25、26、28、32、58、65、73、83` 有一个就拒该谱。多次小幅回升仍低于先前最大值，仍在同一回退段。空段如 1219 Hard，纯镜头段如 `TIME 120 → TIME 80 → 镜头 → TIME 120` 均收。不能把指令按时间排序。
- I14 收 `0–7、12、13、15、16、18–21、23、24`。飞行时间或位置超出观察值、58 前或 PV_END 后发目标、非默认分支、模式指令均单独提示，不仅凭提示删谱。依据是 `Tables.v589824.generated.swift` 的 `dsc` 和 `DeviceCharts.swift` 的 `relaxedNotices`。
- 同一文件给 Easy、Normal 各用一次，计两个三元组。Hard 引用 `pv_999_edit.dsc` 即使本歌号为 31 也照取。星级、贴图、影片和舞台都不筛谱。
- 本歌带了引用的谱却一张都没留下，整首拒收，让给下一个有效包。没有自带谱才可改写。缺主音轨这类**整首歌的条件**另见 [MODS](../MODS.md)，不以多删一档的办法绕过。未生效的歌不写歌单。修订不同的记录一直保留。

【实，仅电脑】固定的 144 首在本机样本里用到 332 张谱，用一份独立脚本按这张表查，一张都没被排除，所以它们的谱集合不受放宽影响。

## 4. 整曲修订怎么算

【静】`Readback.swift` 的 `SongIdentity`，`Files.swift` 的 `fingerprint`，`JSON.swift` 的 `canonical`。

1. 在任何改谱步骤之前，对每张入选 DSC 的**全部原始字节**算 SHA-256，记为 64 个小写十六进制字符。代码里谱的记录有 `source` 就取它，没有才取 `revision`。不能对剥离场景或重编号后的文件再算。**唯一例外**是 3358 的两张：先去掉末尾 324 字节、接回最后 4 字节，对得上登记的摘要，再用这份算（`DSC.swift` 的 `reviseCharts`）。
2. 每张组成 `[难度字符串,版次整数,原谱摘要字符串]`。按难度的 UTF-8 字节、版次的数值、摘要的 UTF-8 字节依次升序排列。实际顺序为 easy、extreme、hard、normal，和选谱顺序不同。
3. 序列化为最外面一层也是数组的紧凑 JSON。字符串用双引号，版次无引号，逗号之间无空白。UTF-8 无 BOM、无结尾换行。整个字节串再做 SHA-256，记为 64 个小写十六进制字符，这才是整曲 `revision`。
4. 改原谱一个字节、增减入选谱或改变版次都会改变修订。只改星级、标题、路径、运行号、播放背景、插入 Core 歌词、调整歌词号、换另唱或排序均不变。开关翻唱包不能改变它借用的原歌的修订。

### 可直接复算的向量

以下短字符串只用来测算法。前两项的期望值直接写在用例里，后几项按用例的输入算出。

| 来源及输入 | 期望修订 | 极限掩码 |
| --- | --- | --- |
| `DeviceLayerTests.swift`，983、`a/pv-1`、`[["extreme",0,"rev1"]]` | `6a71566b4c394bd5f6db91648acda7ed77616352edfc543f8319c922eff1a97e` | 1 |
| 同处，984、`b/pv-2`、`[["extreme",1,"rev2"]]` | `4382ca7db1b26cba565d7fd3f9ebfbdcf95975c71771b91170e606a2bab28089` | 2 |
| `DeviceChartsTests.swift`，hard 0，source 为 one、revision 为 two，等于只给 revision 为 one | `73753b2e6f4ee93294a37367d51fd78da66a843eb9c8f30b8127a74c1ec7e365` | 0 |
| 同处，hard 0，只给 revision 为 two | `178989cc0fcbfc73229690cbd8fecf4f446c7429529b3fcfa3083265e7eab1f1` | 0 |
| PJDIOS 的 `tests/test_parity.py`（没有导入），813、`sample/pv-10`，先给 hard 0 摘要为 64 个 b，再给 extreme 1 摘要为 64 个 a | `5254504345ef55a4750d9dfa4b3f63bfb2f102221895a8bf8532db7819b01543` | 2 |
| 同上，只将 extreme 的版次改为 0 | `5b56ed245bbc0873691662c213c3749e2d4447ba609ded7a05f55c811a2ffa32` | 1 |

端到端用 `DeviceFixtureTests.swift` 的自制单目标输入。A 为下面 22 个 32 位字，逐字按小端排列，B 仅将 120001 改为 120002。完整测试包还需 DML 的 `include` 和歌表五键。

```text
0x14050921,1,0,25,67,1,68,1,58,1200,6,1,120001,86000,0,220000,500,0,1,100000,32,0
```

| 输入 | 原谱摘要或整曲修订 |
| --- | --- |
| A 全文件 | `40c2f7a4b719db2994652f24bedfd61c36e15082fee97d5c16e826bcccb86997` |
| B 全文件 | `2e844f6a1a0c6278068a7a00d57228cb22163cf6b5cafd7790d189ecfef93e3c` |
| easy 0 B | `c49d107cdd9e3f3974d338f04eee68bdaa9551c29682a9076625ec2e3e19b82c` |
| easy 0 A、normal 0 A | `48e533d5e9c500977afda09901666fd9020469458d091044015e000000df4c6a` |
| hard 0 A | `96ea992430d555c28073ca06feafd7fcc02ca4a9ec2261ff708ca6297913d44d` |
| easy 0 A、normal 0 B、hard 0 B、extreme 0 A、extreme 1 B | `3e9fc07ccca2d82b76155145949eea8630519f932bcd234199983b6791f1397c` |

## 5. 固定会话和写入

【静】`DeviceLayer.swift` 的 `tables`，`Readback.swift` 的 `extraMasks`，`features/song-limit/native/` 的 `extension.c`、`extension.h`。

- 歌单 `roster.tsv` 为 UTF-8 无表头，每行四列，TAB 分隔，LF 结束。依次写运行号、完整成绩键、整曲修订、极限掩码。extreme 0 置 1，extreme 1 置 2，按位或得 0 至 3。无新增歌可以为空。不得重号、重键或占官方号。歌单损坏须在接触存档前退出。逐列说明见[交给游戏的表](tables.md)。
- `extension_jp108` 在日版 1.0.9 仍叫此名。`WITHOUT ROWID`，主键依次为 `song TEXT, revision TEXT, rules TEXT, mode INTEGER`，另有 `data BLOB`，各列都 `NOT NULL`。检查 `typeof(data)='blob'` 且长度 4592。槽步长 `0x11F4`，跳过前 4 字节运行号，后 `0x11F0` 原样保存。取出后填当前运行号。主档成功提交后才提交扩展记录。
- 固定标准模式为 0。自动演奏走隔离的测试目录，不能借玩家的库。换规则或修订时留旧主键，换回原谱还能读。PJDIOS 的 `tests/extension/test.c`、`tests/score_catalog/test.c` 有对应的用例，没有导入，C2 要用时再取。

1.0.9 的规则指纹由下列单行紧凑 JSON 的 UTF-8 字节算 SHA-256，不计末尾换行。已核为 `d4bcb1f3556234bfa92a6649a7ef2aff2cec2fe1dc2132ad809ec564439a56d6`。它是固定值，不能随背景或装了哪些插件重算。`main` 是日版 1.0.9 原版 `main` 的摘要，不是改写后的。

```json
{"autoplay":false,"judgment":"unchanged","layout":"jp-108-11f4","main":"a370a68b4700a63d943a316916eb41ddedea5f5382c5b04eb3f126a9b8614e52","mode":"standard"}
```
