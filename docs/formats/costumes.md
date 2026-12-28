# 衣装、发型与配饰

【静】衣装、角色部件与预览使用不同的号。先按原号找齐物品和模型，再把[统一登记](identity.md)给的运行号写入新增菜单。游戏从 `rom_switch_dlc/dlc_patch/rom/` 找以 `end_` 开头的增量表。官方表不动，场景另用 `dlc_patch_` 前缀。决定是否采用某个物品的规则见 [A01 到 A05](../MODS.md#10-衣装资源与补字)。

## 菜单和拥有清单

| 包内文件 | 成员和记录 | 增量文件 |
| --- | --- | --- |
| `mod_gm_module_tbl.farc` | `gm_module_id.bin`，`module.N.id`、`chara`、`cos`、`name` | `end_gm_module_tbl.farc` |
| `mod_gm_customize_item_tbl.farc` | `gm_customize_item_id.bin`，`cstm_item.N.id`、`chara`、`obj_id`、`parts`、`bind_module`、`name` | `end_gm_customize_item_tbl.farc` |
| `mod_chritm_prop.farc` | 各角色的 `*_tbl.txt`，如 `mikitm_tbl.txt` | `end_chritm_prop.farc` |

【静】成员是 UTF-8 键值文本。两张菜单的行号从 0 数起，`module.data_list.length`、`cstm_item.data_list.length` 给行数。每包按原号取第一条合格记录，跨包同号各自登记。发型用 `KAMI`，配饰用 `ZUJO`、`FACE`、`NECK`、`BACK`，共用一个号池。发型和配饰的 `bind_module` 跟随所属衣装的运行号。

【静】拥有清单 `end_module_info.txt` 和 `end_customize_item_info.txt` 分别用 `module` 和 `customize_item` 作键。写 `<键>.length` 和从 1 开始的 `<键>.N=<运行号>`。没有入选的物品不写行。名字按[名称表](tables.md#3-衣装名-namestsv)的类别和运行号查，不占官方字符串表。

## COS 和物品

【静】歌曲按角色和 `performer.N.pv_costume` 选衣装。日版已登记的原有 COS 继续指向官方，强制穿着的 `costume` 原值也交给歌表校验，须与 `pv_costume` 一致。普通歌曲包只取原角色和原 COS，旧预制包里的固定映射不代表已装衣装。新增的先找歌曲本包，再从启用包中按次序找，找不到用该角色的 1。预览和写歌表用同一份选择。衣装的 `id` 和角色的 COS 分开分配。若菜单写 `COS_003`，歌表就用 3，角色表查 `cos.N.id=2`。角色表的 `cos.length`、`item.length` 分别给两组记录数。

【静】从 `cos.N.item.length` 和 `cos.N.item.I` 找 `item.M.no`。发型、配饰从 `obj_id` 出发。沿 `org_itm` 追到原物品，沿 `objset.I` 找模型组，沿 `data.obj.I.uid` 找网格。日版原有物品用原号，新增的物品从 20000 起。模型与贴图布局见[模型表](scene_models.md#模型)。同名模型与已用路径相撞时，组名、归档名、网格名、模型实物里的名字偏移、物品引用和物理文件一起调整。组名、网格名相同不等于两个包共用实物。

| 衣装增量表 | 衣装起号 | 场景起号 |
| --- | --- | --- |
| `objset/end_obj_db.bin` 模型组 | 4000 | 10000 |
| `objset/end_tex_db.bin` 贴图 | 90000 | 200000 |
| `2d/end_spr_db.bin` 预览图组 | `0x10000` | `0x18000` |
| 同一精灵表里的图和纹理 | `0x20000` | `0x40000` |

【静】预览文件用 `2d/spr_sel_md<号>cmn.farc` 和 `2d/spr_cmnitm_thmb<号>.farc`，号最少三位，输入查原号，输出查运行号。成员名同文件名但用 `.bin`。每个面的贴图只保留最大的两级，图名和矩形不变。位置字按[宽表](spr_db.md)编码。没有预览时仍可用衣装。

## 物理参数

【静】`skin_param/mod_osage_setting.txt` 中 `cat.N.name` 是类别，`obj.N.name` 是网格，`obj.N.cat` 连接二者。新增类别附本包起始模型号，跟着改引用，写成 `skin_param/end_osage_setting.txt`。独立的 `ext_skp_<网格>.txt` 随实际网格走。

【实，仅电脑】本机的 F 2nd 在 `skin_param/mod_sp_skp_db.txt` 写有 417 条动作记录、416 个不同名称，另有 21 条 PV 记录。各级下标从 0 开始。第 54、55 组的子项和声明长度对不上，两个归档也只带了其中一个。它没有附带衣装，不能据此确定其他角色的映射。

【静】[皮肤索引](../../modkit/Sources/PJDModKit/AndroidSkin.swift)按 `farc_list.N` 列出同目录归档。按 `motion.I.name` 或 `pv.I.name` 读取记录，`skp.J.obj` 指向网格，`skp.J.farc` 是归档下标，每个数组各有 `length`。只保留本包衣装用到且有实物的条目，PV 行还须能按本包歌曲换号。合并后重新编号，写 `skin_param/end_sp_skp_db.txt`。同名动作不合并，数量不符的行列出位置。布料预计算的 `osage_play_data/` 整目录跳过，按文件数提示。

## 核对

- [衣装用例](../../tests/CostumeCases.tsv)覆盖换序、缺件、编号用尽、文字表、模型重名和停用。自制底用日版已有的角色部件 0 表示默认衣装。
- [资源用例](../../tests/ResourceCases.tsv)按白名单核对日版路径、成员、网格、图集顺序与展开上限。
- [真实输入的期望](../../tests/ModuleSamples.tsv)只列件数和检查点。[独立读表器](../../pjd/module_verify.py)从实际挂载结果逐级检查，不使用转换器的中间表。
- 【静】含 `mod_obj_db.bin` 的衣装包可以给其他歌提供模型，收包时的 `scene` 只表示候选。独立衣装须没有歌曲、没有实际 3D 场景，挂载文件名中也不能有 `dlc_patch_` 前缀。
- 【静】联合导入从空库开始。Green Peony 先传，日版底备好就能导入。X 的两路传输都成功后才放标记，先核齐原包 846 件，再导入并逐名比较留下的 810 件的长度和摘要。造底、传入、导入、预览、应用和核对都算在同一分钟内。
