# 歌曲表、选曲列表和主音轨

**歌曲表**是一行一个 `键=值` 的文本，游戏按曲号读。取舍规则见 [MODS](../MODS.md) 第 5 节，成绩见[成绩身份](identity.md)。

## 1. MOD 里的 mod_pv_db.txt

- UTF-8，开头可以有 BOM，行尾 LF 或 CRLF，最后一行可以没有换行。
- 每行 `pv_<原曲号>.<键>=<值>`，按**第一个**等号分开。空行和 `#` 开头的行跳过。
- 原曲号 1 至 2147483647。前面补的零不影响曲号，`pv_065` 就是 65。
- 必需的五个键：`song_name`、`song_name_reading`、`bpm`、`date`、`song_file_name`。
- 难度依次是 `easy`、`normal`、`hard`、`extreme`。`difficulty.<档>.length` 是槽数，`difficulty.<档>.<槽>.` 下面有 `script_file_name`、`edition`、`script_format`、`version` 等。EX EXTREME 写成 `extreme` 里 `edition=1` 的一槽，可以独占第 0 槽。
- 另唱写在 `another_song.<序号>.`，0 号是原唱。去掉缺失条目后按声明顺序压紧，`another_song.length` 包含原唱。歌词写在 `lyric.<三位号>`，以该主行及对应语言键的字节内容判断能否共号。

【实，仅电脑】`Catalog.swift` 的 `parsePV` 在导入时跳过坏行并报告行号。同表内重复键取最后一行。跨根按[有效登记](../MODS.md)取首条，同号不拼接。写出的表由同一解析器严格回读。

## 2. 写给游戏

曲号换成三位的运行号。

| 文件 | 怎么写 |
| --- | --- |
| `rom_switch/rom/pv_db.txt` | 原版的完整副本加新行（`CatalogMerge.swift` 的 `extendPV`）。原有的行、注释、换行一个字节不动 |
| `rom/script/pv_<号>_<档>.dsc` | 有第二槽时加 `_1`。表里的 `script_format` 按谱头改写成 `0x` 加 8 位小写十六进制 |
| `rom/sound/song/pv_<号>.ogg` | 包内主音轨用原文件，不转码。另唱用 `_alt`、`_alt_2` 等后缀，同一原件可以供多条映射使用。官方音轨只在表里写原路径 |
| `rom/movie/pv_<号>.mp4` | 换好封装的影片。即使里面是 WebM，也用这个名字 |
| `rom_switch_dlc/dlc_patch/rom/dlc_patch_pv_db.txt` | 只有放 3D 的歌才写。写**整行**，`date` 比前面那份大 1，谱面名改成 `_3d.dsc`（`DeviceSceneLayer.swift` 的 `scenePV`） |

- **新行按完整键的 UTF-8 字节排序**，插进原表对应的位置，`10` 排在 `2` 前面。游戏用二分查找，次序错等于没有。
- 同一个曲号有两份完整的行时，日版取 `date` 大的那份【静，PJDIOS 在 iPad 上这样用】。
- 官方歌只有加另唱时才动，做法见 MODS 的 E06，由 K15 写。Mix Mode 的 `pv_db_switch.txt` 不动。

## 3. 选曲列表 gm_pv_list_tbl.farc

里面只有一个压缩成员 `gm_pv_list.bin`，归档见 [FArC](farc.md)。内容也是 `键=值` 文本。代码是 `PVList.swift` 的 `appendList`。

- 每个槽有一行 `pv_list.<槽>.id=<曲号>`，槽从 0 连续编号，曲号不重复。最后一行是 `pv_list.data_list.length=<槽数>`。
- 【实，仅电脑】日版原表 221 个槽。旧槽、注释、空行和没见过的字段都原样保留。
- 新歌按运行号从小到大，接在旧槽后面，再按完整键的字节次序插入。只改最后的总数。
- 固定文件名，没有增量表，只能整份写。原表格式不对就停下，不能硬写。

新槽写这些字段：

| 字段 | 值 |
| --- | --- |
| `id`、`name`、`ignore` | 运行号、`song_name`、`0` |
| `adv_demo_st_*`、`adv_demo_ed_*` | 2029 年 1 月 1 日、2000 年 1 月 1 日，也就是不进演示 |
| `easy`、`normal`、`hard`、`extreme`、`encore` 的 `length` | 有几张谱写几，至少为 1 |
| 每张谱的 `edition`、`ver` | 取歌曲表里的 `edition`、`version` |
| 每张谱的起止日期 | 2009 年 1 月 1 日、2029 年 1 月 1 日 |
| 没有谱的档 | 留一个占位槽，日期、`edition`、`ver` 全写 −1 |

【实，仅电脑】`version` 缺省补 1。`edition` 必须给出。原表 861 个真实的难度槽全是 1，302 个占位槽是 −1。补 1 后已回读自制包的歌曲表，游戏内待验。

## 4. 主音轨

只收 Ogg Vorbis，原样放。代码是 `Audio.swift` 的 `vorbisPages`，不靠声音库就能核对。

1. 每页以 `OggS` 开头、版本 0，段表和长度合法，页的 CRC 正确。
2. 只有一条流：第一页有开始标记，最后一页有结束标记，所有页的流序号相同。
3. 第一页里是 Vorbis 的识别头，取采样率。
4. 结束页的采样位置除以采样率就是时长，必须大于 0。

不能只认双声道，本机有四声道和八声道的。【实，仅电脑】仅按页核流和时长，保留采样率、声道和原始数据。
