# 工作区（workspace）

**范围** 环境、输入、测试机、产物位置、量内存、发布。

出处：`R/` = 本机 `local/research/`。装什么、装在哪里见[安装说明](../SETUP.md)。

## 输入

都只读，位置写在本机的 `local.properties`，代码只从那里读。

| 是什么 | 键 | 内容 |
| --- | --- | --- |
| 游戏文件 | `pjd.gameRoot` | 解开的日版。`v589824/` 是合好更新的 1.0.9，`DLC/` 是 27 份 DLC。别的文件夹不用 |
| PC 的 MOD | `pjd.mods` | Steam 版的 `mods/`，76 个目录，启用的约 84 GB【实】。代表包 21 个，约 16.3 GB，不含 `EdenProject_Module` |
| 主目录 | `pjd.main` | 只在 `private/worktrees/` 的副本里写，指向主目录。镜像、输入、参考都从那里读，不拷第二份 |
| 主机导出的密钥和 NSP/XCI | 无 | 用户放进 `private/inputs/`，阶段 4 才用 |

【实】头两个键名沿用旧工程。统一调用 [config.load()](../../pjd/config.py)，可选 `pjd.oldImages` 指向旧镜像目录。副本里的产物和日志写副本自己的 `private/`。28 份镜像一共 41,944,453,214 字节，约 39 GiB【实，旧工程】。

## 产物

| 位置 | 内容 |
| --- | --- |
| `private/build/` | 镜像、工具缓存和编译中间产物 |
| `private/build/generated/` | 五个模块各三份文件、着色器包和清单，一共 17 份 |
| `private/build/android/app/outputs/apk/debug/` | 调试包 `app-debug.apk`，不含上面的游戏文件 |
| `private/build/android/app/outputs/apk/release/` | 本机验证包 `app-release.apk`，使用同一把调试密钥，宿主按正式开关编译 |
| `private/android-user/` | AGP 的应用调试身份，留在本机 |
| `private/logs/<卡号>/` | 日志、截图、采样 |
| `private/lab/<卡号>/` | 试验、没做完的补丁 |
| `private/reference/` | 旧工程没提交的内存补丁和量出来的数 |

`private/` 和 `local/` 都不入库。里面有游戏内容，不外传。

## 测试机

【实】华为 Mate X3，型号 ALT-AL00，骁龙 8+ Gen 1（SM8475），Adreno 730，12 GB 内存。`getprop` 报鸿蒙 4.0.0、Android 12、API 31。`cmd gpu vkjson` 报 Vulkan 1.1.128。验收只用合上后的外屏。B12 安装前 `/data` 可用 145,701,720,064 字节，约 135.7 GiB。

| 现象 | 怎么办 |
| --- | --- |
| 旧应用 `dev.pjda.game` 已清掉，`/data` 剩 136 GB【实】2026-12-27 | 存档已导出，B4 可以用 |
| 【实】放好 28 份镜像并清理旧散文件副本后，`/data` 剩 103,270,133,760 字节，约 96.2 GiB。启用的 MOD 约要 58 GB | 真机只放代表包。原件加成品最多约 33 GB，D4 启用前先算 |
| 选曲页也全速渲染，会发热 | 热状态到 3 或电池到 42 °C 就熄屏降温 |
| 系统把日志级别压到 E，看不到 I 级 | 只给自己的标签临时打开，用完还原 |
| `am kill` 以后系统记成用户要求退出 | 不当崩溃 |
| 用 adb 直接建的 `files` 目录归 shell，应用写不了 | 先开一次应用，再推文件 |
| 【实】调试部署可中断后继续，等长坏文件能检出 | [部署工具](../../pjd/deploy.py)按 SHA-256 比文件，已完成的文件不重传 |
| 【实】Windows 上 adb shell 的管道会改变换行，二进制输入还会提前结束 | 传文件用 push，取原始字节用 exec-out，见 [device.py](../../pjd/device.py) |
| 解锁命令返回时，锁屏动画还没完 | 等锁屏真的消失再点 |

以上来自旧工程的真机记录（`R/old-runtime-lessons.md` 3.7）。新系统上的行为（安卓 13 的通知权限、15 的后台时限、16 KB 页）这台机测不到。

## 量内存

- **量谁**：只量 `:game` 进程。
- **怎么算**：`dumpsys meminfo` 的 TOTAL 行，取 Private Dirty 加 SwapPss Dirty，再加 `/proc/<pid>/fdinfo` 里 `exp_name: qcom,system` 的大小，按 inode 去重。
- **为什么要补**：系统几乎不计硬件缓冲。不补会少 1.6 GB 左右，超线的也像达标【实，旧工程】。
- GL mtrack、EGL mtrack 已经在 TOTAL 里，不再加。可回收的文件缓存单列。日志里的 `footprint` 偏小很多，不能用。
- **取哪一段**：从进选曲到结算的最高值，加载也算。旧工程只取演奏那一段，旧数字比现在的口径低一点（长测里加载 2046，演奏 2014）。
- 装好后先开一次再退出，第二次启动才算。每秒采样一次。
- 读 `fdinfo` 要 `run-as`，**只有调试包能量**。
- 这个口径只在这台机上校准过，换机型要重做。

【实】游戏启动并开始显示画面后运行 `python -B tools/build.py mem --card B4 --seconds 30`。可加 `--stage 选曲` 标记阶段。没有标记时只记录本应用的界面名或“后台”。Mate X3 的完整窗口记录会同时列出已退出的游戏和当前管理器，故只查 `dumpsys window displays` 的当前焦点。[采样器](../../pjd/memory.py)每秒检查前后的进程号、温度、内存和帧计数。错过整秒、进程变化、缺列或温度到线就报错，已取得的有效样本保留。采样器本身不替玩家控制游戏。

- `private/logs/B4/mem-<时间>/` 中每份原文可与 `samples.jsonl` 按秒对照。结束时输出 `samples.tsv`。`corrected_kib` 是验收值，除以 1024 得 MiB。`rss_file_kib` 单列。
- `fps` 只在运行层更新显示帧数时按两次差值计算。整曲平均按有效区间总帧数除以总时长，暂停期间单列。

上限和趋势见[规格](../SPEC.md)第 8 节。

## 发布

- 阶段 3 发布源码，阶段 4 发布源码和 APK，都由用户发布。
- 地址表里每处可以留不超过 16 字节的原指令，用来核对，和 PJDIOS、NX2Android 一样。它不进配方，也不进 APK。
- 带游戏内容的 APK 和数据只能自己用。
- 发布前把 APK 解开，和游戏文件逐段比。压缩或加密的附件不许进包，否则查不出来。
- 正式签名由用户自己生成和保管，丢了就不能覆盖升级。包名发布后不能改。
- 版本号用应用自己的递增号，不用游戏的版本号。

## 未决项

| 问题 | 哪张卡 |
| --- | --- |
| 其他机型的硬件缓冲统计口径 | 换测试机后按原始样本另行校准 |
| 正式包怎么验内存 | C5、E6 |
| 别的 Windows 照说明能不能构建 | D5、D6 |

## 归属

| 类别 | 路径 |
| --- | --- |
| 电脑端代码 | `pjd/` |
| 命令 | `tools/`，`upstream.py` 除外 |
| 用例 | `tests/`，`test_upstream.py` 除外 |
