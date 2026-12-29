# 影片、场景和衣装取证

【静】[入口](../../pjd/showcase.py)使用[单曲验收](sky.md)的隔离区和管理器。只有 run 访问设备。目录、图片、记录及样本只放 private。电脑用以下两条命令，第二条的参数来自[代表包回归](packs.md)。

```powershell
python -B -m pjd.showcase prepare
python -B -m pjd.showcase check $summary
```

【静】prepare 在本机沿用单曲试验的做法，另建三个试验曲号。自制 MP4 分别声明非 AAC 声音、QuickTime 主品牌和第 1 版 ctts。按导入回执核拒绝原因，应用后核三首均有运行号、显示封面且无坏影片挂载。check 从原包复算身份，读独立两轮列表，核对选曲、影片编码和舞台分类。X 使用换序记录，1216 另读停用 Core 的记录。

## 分段运行

【静】仅供持有设备的验收线。先按单曲验收准备 reference，把其目录记为 $sample。把本页 prepare 输出的目录记为 $bad。单项加 `--case`，可先单包再按段叠加。每段单独准备底，核对后才开始计时。文件保留在本次隔离区。

```powershell
python -B -m pjd.showcase run movie --sample $sample --bad $bad
python -B -m pjd.showcase run scene --sample $sample
python -B -m pjd.showcase run costume --sample $sample
python -B -m pjd.showcase run frames --hz 60 --sample $sample
python -B -m pjd.showcase run frames --hz 120 --sample $sample
```

| 段 | 取证目标 | 复核 |
| --- | --- | --- |
| movie | still、sky、ex、uhd、900、901、902 | 19 静态和 4130 动态先标定。133 只有 EX EXTREME。1298 有原因时可回退。三个坏片整曲不崩溃 |
| scene | restore、trio、screen、x809、x829、core、without | 27 的加密封面占位与缺动作分开记。701 三人及影片、800 舞台大屏、809 和 829 的完整结算、1216 启停 Core |
| costume | green | 266 选曲后有 60 秒手动试穿绿牡丹，回到同一曲 Hard，核名称、预览、发型和着装 |
| frames | restore、trio、screen、green | 分开请求两档，核实际刷新周期、投票和节拍，均值下限分别为 59.5 和 118 |

【静】管理器精简列表只给原号和运行号，歌曲身份取自同一包的导入回执。启动隔离游戏，选曲与结算各截图。内存场从选曲起逐秒采样，超过 3072 MiB 立即停。帧率场不采内存、不在演奏中截图。每次核玩家文件摘要。失败留在本机日志，按段单独复跑。

【静】内存场首判后每三秒截一张，共六张。对静态和纯影片使用[相邻帧灰度差](../../pjd/movie_motion.py)，场景里的大屏和人物需看六张原图，不能从整屏变化推断。逐张核封面、小图及相邻行。人物站立或滑行、衣装不对、缺实际场景时均不得记作 3D 通过。

## 四层更新

【静】先用 `python -B -m pjd.showcase_update prepare` 创建新目录 $lab。仅限与本机样本同卷的工作区。未修改的文件以硬链接只读复用，改动的表和音效单独写入。使用 `python -B -m pjd.showcase_update check --lab $lab` 复查。电脑和设备共用[操作顺序](../../pjd/showcase_changes.py)，排序拆成上移和移回两次应用。

【实，仅电脑】四层依次是 Hyperbole、Restore、Green Peony 和开场声音。旧版删 914、207、简体衣装名，用一秒静音。对手包带独立身份，歌名加乙，27 舞台名故意写错，声音用自制测试音。上移、移回时两套衣装都应有不同编号。移回后 914 和 207 仍由下方的完整对手包提供。移除对手再更新，第一包只带配置、歌表和 914 文件，按 U04 合并，另三包整包换。全部删除后歌单和映射为空。原件中 27 和 207 缺动作，不能据此验证舞台恢复成 3D。

【静】设备验收线运行 `python -B -m pjd.showcase_update run --lab $lab --sample $sample`。做底后限 60 分钟。每步核对歌单、开启状态、编号和实际映射的开场音效摘要，重启隔离游戏。旧版和对手版各打 133 和 27，回到原版后复查原成绩，停用和删除后检查 SQLite 仍保留原行。旧版 27 选曲后按提示试穿。衣装穿着、停用后的默认衣装、标志声音的实际打开记录和画面另核。首次导入及更新回执保存在隔离日志。
