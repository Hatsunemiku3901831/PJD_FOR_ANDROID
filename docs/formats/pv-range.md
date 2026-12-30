# 普通模式曲号与 iOS 移植

【静】仅适用于日版 `0100F3100DA46000` 的 1.0.9。普通模式运行号为 1 至 24575，Mix 模式沿用原有枚举。导入歌不参加网络排行。

## 先定 Eden 预设

【静】iOS 的 144 个预设位置已有歌曲数据和小图。继续使用这份预设时，把这些位置和官方号、版本保留号一起传给 `originalNumbers`，只给预设以外的歌发号。若要让预设里的歌也恢复原号，须先按新号重建预设中的数据和图，再释放旧位置。两种做法都保留 `eden144.tsv` 的身份、锁和[成绩键](identity.md)。

【静】安卓按包的优先级选出同原号的第一首有效歌，再把可用原号全部留给原歌。撞号和超界的歌优先沿用空闲的旧登记，其余从上限往下找空号。只登记另发的号。

## 可共用的文件

【静】按 [DELTA.tsv](../../DELTA.tsv) 中 H1 至 H6 且 `upstream` 为「是」的行列出。已有文件只合入对应改动，保留 iOS 侧其他更新。

### 可原样取用的新增文件

- [`features/pv-range/feature.json`](../../features/pv-range/feature.json)
- [`features/pv-range/hooks.py`](../../features/pv-range/hooks.py)
- [`features/pv-range/native/next_pv.h`](../../features/pv-range/native/next_pv.h)
- [`features/thumb-sets/native/thumbnail_groups.h`](../../features/thumb-sets/native/thumbnail_groups.h)
- [`modkit/Sources/PJDModKit/OriginalNumbers.swift`](../../modkit/Sources/PJDModKit/OriginalNumbers.swift)
- [`modkit/Sources/PJDModKit/ThumbnailSet.swift`](../../modkit/Sources/PJDModKit/ThumbnailSet.swift)
- [`modkit/Tests/PJDModKitTests/ThumbnailSetTests.swift`](../../modkit/Tests/PJDModKitTests/ThumbnailSetTests.swift)

### 已有文件中要合入的改动

- [`modkit/Sources/PJDModKit/CatalogMerge.swift`](../../modkit/Sources/PJDModKit/CatalogMerge.swift)
- [`modkit/Sources/PJDModKit/Covers.swift`](../../modkit/Sources/PJDModKit/Covers.swift)
- [`modkit/Sources/PJDModKit/DeviceBase.swift`](../../modkit/Sources/PJDModKit/DeviceBase.swift)
- [`modkit/Sources/PJDModKit/DeviceCovers.swift`](../../modkit/Sources/PJDModKit/DeviceCovers.swift)
- [`modkit/Sources/PJDModKit/DeviceImport.swift`](../../modkit/Sources/PJDModKit/DeviceImport.swift)
- [`modkit/Sources/PJDModKit/LoadPack.swift`](../../modkit/Sources/PJDModKit/LoadPack.swift)
- [`modkit/Sources/PJDModKit/MergeInputs.swift`](../../modkit/Sources/PJDModKit/MergeInputs.swift)
- [`modkit/Sources/PJDModKit/SongConversion.swift`](../../modkit/Sources/PJDModKit/SongConversion.swift)
- [`modkit/Sources/PJDModKit/SongPlan.swift`](../../modkit/Sources/PJDModKit/SongPlan.swift)
- [`modkit/Sources/pjdmod/MergeCommands.swift`](../../modkit/Sources/pjdmod/MergeCommands.swift)
- [`modkit/Tests/PJDModKitTests/DeviceBaseTests.swift`](../../modkit/Tests/PJDModKitTests/DeviceBaseTests.swift)
- [`modkit/Tests/PJDModKitTests/DeviceFixtureTests.swift`](../../modkit/Tests/PJDModKitTests/DeviceFixtureTests.swift)
- [`modkit/Tests/PJDModKitTests/DeviceLibraryTests.swift`](../../modkit/Tests/PJDModKitTests/DeviceLibraryTests.swift)
- [`modkit/Tests/PJDModKitTests/MergeTests.swift`](../../modkit/Tests/PJDModKitTests/MergeTests.swift)
- [`modkit/Tests/PJDModKitTests/PresetTests.swift`](../../modkit/Tests/PJDModKitTests/PresetTests.swift)
- [`native/devmods/host/PJDRoster.h`](../../native/devmods/host/PJDRoster.h)

## 在 iOS 重新接入

1. **版本与改写**　【静】从[版本配置](../../profiles/v589824/0100F3100DA46000/modkit.json)的 `pools.SONG.max` 生成 `PJD_PV_MAX`，官方号表、难度表和在用曲号表都开到上限加一。核 SHA-256、build ID 和原字节后，将[改写表](../../profiles/v589824/0100F3100DA46000/hooks-android.tsv)里 `pv-range` 的五处改写和两处观察点接入 iOS 的 `hooks.tsv`。枚举上界为上限加一，读写活动标志表时跳过高号。
2. **观察门**　【静】安卓小图用 25，跳号用 26。iOS 的 25 已占用。先分配空闲门号，再同步插件声明、观察点和宿主回调。两处枚举回调后都会执行原加一指令，故将下一有效号减一写回 `x21`。
3. **歌单与错误**　【静】从同一次应用的结果目录读取 [`tables/roster.tsv`](tables.md) 和宽精灵表。按 iOS 的目录定位文件，把读表错误交给宿主，带文件名和行号。在打开存档前停下，保留上次可用的结果。
4. **小图**　【静】按 iOS 实际预设确定精灵组数、已用位置和剩余容量。把[独立小图组](spr_db.md#独立小图组)接到启动时的请求、等待和释放流程。组 ID 和组下标分开传。
5. **组合锁**　【静】核对新增插件与同时启用的其他插件的改写和观察门，再用 `mac_arm.py` 为新组合登记 `arm-locks.json`，保留已有组合锁。

## iOS 验收

- 用同一存档分别冷启动空库与整库，比较从启动到能选曲的时间。
- 首次进选曲先不动光标，检查官方歌和导入歌的邻行小图。排序翻页后再查未选中的四位、五位号歌曲。
- 分别打完五位号歌曲和 Eden 歌，退出重开查成绩。切换方案后再确认旧成绩仍归原歌。

【实】安卓 Mate X3 用 843 首精简包验过启动和邻行小图，15061 和 1230 退出重开后能读回成绩。iOS 尚未验证。
