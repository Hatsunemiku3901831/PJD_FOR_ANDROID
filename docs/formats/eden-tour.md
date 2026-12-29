# Eden 独立库巡检

【静】[电脑入口](../../pjd/eden_roster.py)先按原包和两张身份表生成 182 行独立期望，随后把十四个曲包和 Core 应用到一套全新库。逐个包核对原号、状态、弃谱、修订及成绩键。普通号使用日版号池扣除保留号和全部 Eden 固定号。核对完整列表与管理器摘要。去掉新增歌曲后，官方底表仅允许 [E06](../MODS.md#11-eden-与-core) 的十条另唱及配套日期变化。

```powershell
python -B -m pjd.eden_roster prepare
python -B -m pjd.eden_roster check --lab $lab
```

【静】$lab 用第一条打印的目录。check 重读原件和实际歌单，核对 1138 的原唱及六条另唱，生成 route.json。全套空间预估为原包总量加成品引用总量、最大单包和系统余量 2 GiB。成品包含直接挂载的原件，估计偏高。

## 设备段

【静】限验收线运行。$sample 是[单曲验收](sky.md)的 reference 目录。安装只收回本次成功导入的临时副本。每段启动前核 APK、生成清单及玩家区。每段结束收起隔离库，下段 --resume 指向刚刚打印的证据目录，不可反复使用上上段的路径。失败时保留记录，确认隔离库仍完整才接续。

```powershell
python -B -m pjd.eden_play install --lab $lab --sample $sample
python -B -m pjd.eden_play 1 --lab $lab --sample $sample --resume $prior
```

【静】将第二条的 1 依次换为 2、3、full、controls、core、swap。三段巡检按整包分组，段内保持同一个游戏进程。每首首判后 10 秒截图，满 20 秒回选曲。full 按最高有效档完成十首。controls 先后在原版与启用库时记录教学，按提示依次切换七个试听选项，另需目验同一教学时刻和实际发声。core 检查停用再启用的背景、原版另唱及成绩。swap 另装 X，七个同号按次序切换，核 803 两份成绩和恢复后的原歌单。

【实，仅电脑】测试替身覆盖两次连续短场、进歌、截图、退歌和同进程接续。它不能证明设备画面、读档、试听、发热或内存通过。
