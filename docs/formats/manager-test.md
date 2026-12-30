# 用调试入口核对管理器

【静】[入口活动](../../android/app/src/debug/java/dev/pjdfa/game/LibraryProbeActivity.kt)只编到调试版，调用者需要 DUMP 权限。它和管理页都调用 `deviceLibrary`，由工作进程补齐路径、可用空间、挂载编号和设备能力。[操作字段](kernel.md)沿用内核接口。脚本不经过系统文件选择器，不能证明分享授权和点击流程有效。

## 电脑

【静】从本机真包导入到游戏里核对重启与重导后的成绩，见[单曲对照](sky.md)。

```powershell
python -B -m unittest tests.test_manager_probe
python -B -m pjd.manager_probe reference
```

【实，仅电脑】第二条用本地 28 份镜像独立做底。两个 ZIP 使用同一个灯光参数路径，内容为自制文字，只用来比库，不在游戏里挂载。依次导入甲、导入乙、停用甲、启用甲、乙排到甲前面、复制方案并切换、切回默认、删除甲、应用。最终结果只有乙。每步记录库内每个文件的 SHA-256。

## 设备准备

【静】使用当前源码构建的调试包、生成清单和全套镜像。入口脚本核对已安装包与清单，连接多个设备时先指定测试机的 ANDROID_SERIAL。证据留在 `private/logs/M2/library-<编号>`。

1. 主、游戏、工作三个进程都退出后，按[隔离入口](../cards/host.md)的条件启用固定标记。仅在本项目全新的 `files/test/entry` 里放置 `armed` 和 `local-base` 两个文件，不复用其他试验的目录。下文用 T 表示 `files/test/entry/test`。
2. `armed` 隔离存档、会话、成绩和 MOD 库。附加 `local-base` 才使用 `T/base/<底键>`，不会动玩家的底。单独 `armed` 时本脚本拒绝做底和开库清理。退出三个进程后再收起试验目录，保留原件。
3. 每次任务前核温度。工作过程中按功能测试的温度线监看。每个应答后核玩家区摘要，变化立即停止。脚本不会安装、清库或替换玩家文件。

## 自制库对照

【静】工作进程逐秒采样，漏掉整秒即判失败。发布中断且游戏还在运行时，开库会推迟到游戏退出后的首次管理页访问，须检查延迟恢复后库与结果一致。

以下两条各自要求空的隔离库和已退出的游戏，验全套用第二条即可。

```powershell
python -B -m pjd.manager_probe compare
python -B -m pjd.manager_probe interrupt
```

【静】先经工作进程做底、核底键，`interrupt` 另采做底期间的工作进程峰值，再将设备报告的 limits 传给电脑上的 pjdmod。两个内核收到的 ZIP 字节、名称和导入时刻相同。设备库按原件回读，在电脑上逐文件计算摘要，与电脑端运行同一操作后的文件集合逐项比对，缺件、多件、暂存有残留和摘要不符都停。两份清单为 `序号.pc.json`、`序号.device.json`。设备还多一次做底，操作 1 对应设备请求 2。

【静】interrupt 在上述九步后追加 1 GiB 自制填充件。收到首次进度时分别取消和终止本应用的工作进程，恢复后列表、摘要应和之前相同。终止到界面侧收到中断应答须在 5 秒内，实际横幅仍须在管理页核对。再在导入期间停用乙，导入结束前后都须保持停用。工作进程按秒取样，峰值不超过 512 MiB。任务提前完成或没有采样不算通过。

## 单项操作

```powershell
python -B -m pjd.manager_probe call device-base --measure
python -B -m pjd.manager_probe call device-import --source <本地文件或文件夹>
python -B -m pjd.manager_probe call device-list
python -B -m pjd.manager_probe call device-disable --request <参数文件>
python -B -m pjd.manager_probe call device-apply
python -B -m pjd.manager_probe call finish
```

【静】参数文件只含该操作的参数，例如 `{"id":"mods-m2a-2af50690"}`。`--measure` 用在需要采工作进程内存的长任务。做底失败的反例在三个进程退出后布置。把隔离底移出 T/base 留样，在同级 `files/test/entry/fail-base` 放一个文件，点图标应报空间不足且只能重试。旧底反例另用该留样的副本，把 base.json 中 kit 的一个十六进制字符换掉，镜像摘要保留。按[底键](dmromfs1.md)重算目录名后放回 T/base，保留 fail-base。再次点图标后应能选择「不带 MOD 启动」，只挂旧底。收起故障文件后再重试，检查新底和原方案。

【静】脚本先把导入源推到应用外部 `manager-probe/<会话>/input/`，再推 `<会话>/<序号>.json`，其中只有 operation 和 request。活动只接收两个正整数，导入只认该收件目录下的单段文件名。结果写到 `T/probe/<会话>/<序号>.json`，含 reply、startMs、elapsedMs 和 limits。原始请求和结果分别保存在电脑证据目录的 `<序号>.request`、`<序号>.reply`。自制库不能代替实际的选曲、长按、删除挂载中包后的演奏、重启清理及成绩验证。
