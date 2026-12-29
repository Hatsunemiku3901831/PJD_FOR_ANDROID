# 代表包全开和异常恢复

【静】[自制期望](../../tests/Stress.tsv)先定收包范围和提示。电脑执行 `python -B -m pjd.stress` 现做样本，打印的目录为 $bad。复查用 `python -B -m pjd.stress --check $bad`。每个拒收样本从已有正常包及已应用结果开始，比较操作前后库内每个文件的 SHA-256，检查临时区、包外和后续导入。号池用 600 首，两次应用逐件比对。写入中空间不足另由 AndroidSpaceTests 注入，逐点中断由 cuts 检查。

【静】管理器对选择器传入的 7z 分卷提示先解压全部分卷。ZIP 加密包提示解压后导入文件夹。路径错误保留条目名，空间不足有完整字节数时同时显示差额。调试入口给每个任务记录阶段、已做、总量，便于按进度核对中断时机。正式包不含该入口。

【静】从[代表包回归](packs.md)取最近一次全量汇总 $summary。电脑命令 `python -B -m pjd.stress_play plan --summary $summary` 重算输入期望并核对两次全开摘要。原件总量、结果所引实物、最大单包暂存与 2 GiB 余量相加。结果层已含在实物内。

## 设备线

【静】沿用[隔离库接续](eden-tour.md)，$sample 是单曲参考目录。安装后首次启动只核选曲。每个后续段的 $prior 都取刚刚完成的目录。

```powershell
python -B -m pjd.stress_play install --summary $summary --sample $sample
python -B -m pjd.stress_play memory --summary $summary --sample $sample --resume $prior
python -B -m pjd.stress_play frames --summary $summary --sample $sample --resume $prior --hz 60
python -B -m pjd.stress_play manager --summary $summary --sample $sample --resume $prior
python -B -m pjd.stress_play off --summary $summary --sample $sample --resume $prior
python -B -m pjd.stress_interrupt --lab $bad --sample $sample
```

【静】内存场同进程依次打 40、266、268，再打 268、导入的 701、721、829，再连换 60 首不同的导入曲。单场超过 2560 MiB 要定位，超过 3072 MiB 立即停。帧率独立场另用 --hz 120，60 档逐首对照既有值，120 档先核 118 的绝对线，实际同包基线缺失时不得宣称差值通过。按提示手动开管理器拖动并返回，另核主进程与工作进程内存。停用后复查原版选曲、成绩和文件。

【静】异常段另起空库。30% 和 70% 以解包进度计，应用中点按步骤计。任务已结束或越过取证时机不能算通过。调试脚本只核原库、错误回执及恢复。管理器提示、旧结果实进游戏、真实空间不足及温度和持续演奏另验。
