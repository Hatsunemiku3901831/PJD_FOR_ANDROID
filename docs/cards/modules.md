# 衣装与资源（modules）

**范围** 衣装、发型、配饰，同名资源替换。

**现状** 【静】内核按[登记](../formats/identity.md)选衣装和发型配饰，再写[菜单与部件表](../formats/costumes.md)。同名替换按[资源规则](../MODS.md#10-衣装资源与补字)逐件判断。

【实，仅电脑】已在新底上导入并应用衣装包和资源包。换底补齐同名原件后，原来待用的资源可以生效。手机游戏内显示和穿着另验。

出处：`R/` = 本机 `local/research/`，`旧/` = 旧工程 `96b04b0`，`IOS/` = PJDIOS `ba4bea4`。

## 已定结论

**编号**
- 【实，旧工程】日版 1.0.9 还能放 **393 套衣装**，发型和配饰合计 **690 件**。衣装号 1 到 1023，发型和配饰共用 0 到 1535。
- 【静】按当前方案发号，写进 `ledger.json`，删掉再导入尽量拿回原号。预览时不写登记，应用时把最终分号和结果一起发布。
- 【静】菜单和歌表里的 COS 号，比角色部件表大 1。混用会穿错。

**怎么写给游戏**
- 新衣装写在 `end_` 开头的表里，游戏会找，官方没用过。原版的表不动，新衣装直接拥有。场景用 `dlc_patch_`。`dlc19_` 已经被官方 DLC 占用，不能用。（`旧/docs/formats/README.md`）
- 【静】没装 DLC 11、15 时，游戏不去找 `dlc_patch` 目录，衣装、场景、资源会不声不响地不生效。C7 改 `main` 的 `0x1f18b8` 一处，让它总是去找。
- 新衣装的名字由 `device-names` 插件按号提供，不占原来的名称表。名字在 `tables/names.tsv`，见[交给游戏的表](../formats/tables.md)。它在 PJDIOS 用 19 号门，和 NX2Android 撞号，要走我们新增的门，见[运行层卡](host.md)。
- 缩略图只留最大两级。【实，IOS】带整串小级时，在列表里连翻内存会一直涨。

**资源替换**
- 只换白名单里的类别，按同名整份换，文件名用日版的大小写。
- PC 的整库文件（`obj_db`、`auth_3d_db`、`pv_field` 等）一律不挂，会盖掉官方内容。
- 菜单图集在 PC 和日版上次序不同，要按图名重排，图齐了才换。
- 布料预计算（OPD）日版用不上，不导入，本机能省 21 GB【实】。

**不支持** PC 的 DLL。包里带 DLL 就写一句说明，别的内容照收。

## 未决项

| 问题 | 哪张卡 |
| --- | --- |
| 衣装名插件接上新的门 | C2 |
| 没装 DLC 时衣装和资源也生效 | C7，E5 再验 |
| 衣装、预览、名称、3D PV 里的穿着，真机上看 | D2 |

## 归属

`EdenProject_Module` 这种衣装大包不在代表包里，能导就导，不验收。

| 类别 | 路径 |
| --- | --- |
| 内核 | `modkit/Sources/PJDModKit/` 的 `AndroidWardrobe`、`AndroidSelection`、`AndroidResources`、`AndroidSkin`、`DeviceCostumes`、`DeviceModels`、`DeviceOverlays`、`DeviceResources`、`ModuleAssets`、`ModuleData`（都是 `.swift`） |
| 插件 | `features/` 的 `module-id`、`device-names` |
| 读衣装名的 C 代码 | `native/devmods/host/PJDNames.h` |
