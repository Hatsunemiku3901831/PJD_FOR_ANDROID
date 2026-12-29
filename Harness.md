# 工程入口

规则见 [AGENTS](AGENTS.md)。本机计划 `PLAN.md`、交接 `HANDOFF2.md` 和 `local/` 不入库。

把日版《Project DIVA MEGA39's》1.0.9 移植到安卓。

## 现在有什么

【实】日版输入和镜像已核对。Swift 内核已在 Mate X3 上独立运行。`python -B tools/build.py debug` 生成游戏文件并编译调试包，`python -B tools/build.py run` 部署到测试机并启动。已在 Mate X3 上以 720p 进入选曲和演奏。

## 现在能用的命令

```powershell
python -B tools/gate.py check index delta diff py doctor
```

以 `ALL PASS` 结尾才算过。把 `check` 换成卡号，日志在 `private/logs/<卡号>/`。

游戏运行时用 `python -B tools/build.py mem --card B4 --seconds 30` 每秒记录一次[内存和温度](docs/cards/workspace.md)。

准备无人值守测试用 `python -B tools/build.py run --no-launch`。随后用 `python -B tools/build.py play 40 Extreme --mode judge --card B8` 验一首。整组命令、输入对照和失败证据见[演奏测试](docs/formats/play.md)。

| 门 | 查什么 |
| --- | --- |
| `index` | 文档链接、篇幅、计划和任务卡对得上 |
| `delta` | 上游改动登记和限额 |
| `diff` | 多余的空白改动。要先有一次提交 |
| `py` | Python 用例 |
| `doctor` | 本机设置、工具和 Python 依赖版本，见[安装说明](docs/SETUP.md) |
| `inputs` | 核对游戏输入与 28 份镜像，首次用 `python -B tools/build.py inputs` 准备 |
| `recipe` | 生成两次[配方](docs/formats/recipe.md)，比较输出并检查原指令来源 |
| `generated` | 重做两次模块和着色器，比较清单和产物摘要，运行清单用例 |
| `android` | 编译调试和正式变体并跑两组单测，核对清单、快捷方式、资源、原生库和调试签名 |
| `modkit` | 在 WSL2 编译并运行内核用例，逐项核对上游 239 条和新增用例，见[安装说明](docs/SETUP.md) |
| `modkit-phone` | 交叉编译并在已授权测试机运行上游 238 条和新增用例，核验 1 GiB 文件摘要 |
| `base` | 用四组真实镜像分别做两次原版底，核对资源数、号池、挂载表和精灵登记表 |
| `ids` | 核对[身份](docs/formats/identity.md)固定向量、三步发号枚举、保留和回收、重导、超额和回滚 |
| `library` | 按[库的固定期望](tests/LibraryCases.tsv)分片核对收包、次序、同号和应用等行为。可用 `python -B -m pjd.library intake` 单跑收包 |
| `update` | 按[更新期望](tests/UpdateCases.tsv)核对三类文件连续更新的 819 组、重导和旧成绩登记。可用 `python -B -m pjd.update tables` 单跑歌曲表 |
| `cuts` | 用自制库逐次中断写盘，重开核对库、登记和应用结果，检查损坏提示与清理 |
| `songs` | 按[固定期望](tests/SongCases.tsv)检验选谱、歌表和主音轨，再逐档复算本机代表包。单跑用 `python -B -m pjd.songs fixtures` 或 `samples` |
| `voices` | 按[固定期望](tests/VoiceCases.tsv)验翻唱和音轨，逐档回读歌词时刻、颜色和正文。可单跑 `python -B -m pjd.voices media` 或 `lyrics` |
| `costumes`、`resources` | 核对[衣装和资源](docs/formats/costumes.md) |
| `scenes` | 从[自制包](tests/SceneCases.tsv)和本机六包核对场景选择、引用实物、限额和峰值。单跑用 `python -B -m pjd.scenes fixtures`、`x` 或 `other` |
| `art` | 核对封面、补图、方向和补字，见[贴图格式](docs/formats/texture.md) |
| `packs` | 用两套空库核对 21 个代表包及自制坏包，见[代表包回归](docs/formats/packs.md) |
| `core` | [素材库](docs/cards/media.md)、官方另唱和十轮开关 |
| `movies` | 核对[影片规则](tests/MovieCases.tsv)、120 部影片的 K1 摘要和逐帧时间、载荷。单片用 `python -B -m pjd.movies --shard 1/6`，首次录基准见[影片卡](docs/cards/media.md) |
| `eden` | 逐项比对本机 14 个 Eden 曲包的身份与号，独立复算 Doatz 七首歌的整曲修订 |
| `kit` | 编译两端内核动态库，核对[三个导出函数](docs/formats/kernel.md)，用独立 C 程序对照命令行应答 |
| `work` | 在已装调试包的测试机上，用自制库验 Binder、进程隔离、内存、取消、异常和锁屏 |
| `native-build` | 用运行层 NDK 编译宿主库和独立的 arm64 测试程序 |
| `native` | 自动先跑一次 `native-build`，成功才在已授权的 Mate X3 上执行，结束后清理临时文件 |

新增[门](tools/gate.py)时补这张表。接上游用 [upstream.py](tools/upstream.py)，用法见[上游卡](docs/cards/upstream.md)。

## 去哪里看

先看[规格](docs/SPEC.md)，再按任务选入口卡。

| 任务涉及 | 看哪里 |
| --- | --- |
| 进程、入口、装载、观察门、读镜像、输入、存档、崩溃判断、自动演奏 | [host](docs/cards/host.md) |
| Vulkan、着色器、分辨率、帧率、显存开关 | [graphics](docs/cards/graphics.md) |
| 收哪些包、曲号、方案、合表、做底、Eden 和 Core | [catalog](docs/cards/catalog.md) |
| 谱面、难度 | [charts](docs/cards/charts.md) |
| 封面、小图、影片、3D PV | [media](docs/cards/media.md) |
| 主音轨、另唱 | [audio](docs/cards/audio.md) |
| 歌词、长句、中文补字 | [lyrics](docs/cards/lyrics.md) |
| 衣装、发型、配饰、资源替换 | [modules](docs/cards/modules.md) |
| 成绩、成绩身份、扩展库 | [scores](docs/cards/scores.md) |
| 管理器界面、导入服务、一键安装 | [manager](docs/cards/manager.md) |
| 接 NX2Android 或 PJDIOS 的新版本 | [upstream](docs/cards/upstream.md) |
| 输入、测试机、产物、量内存、发布 | [workspace](docs/cards/workspace.md) |

| 另外 | 看哪里 |
| --- | --- |
| MOD 收什么、怎么冲突、显示什么字 | [MOD 规则](docs/MODS.md) |
| 游戏文件格式、成绩身份的算法 | [格式索引](docs/formats/README.md) |
| 装环境 | [安装说明](docs/SETUP.md) |
| 第三方代码和许可 | [THIRD-PARTY](THIRD-PARTY.md) |

文件只归一张卡，见卡末“归属”。

## 目录

| 目录 | 放什么 | 来源 |
| --- | --- | --- |
| [android/](android/README.md) | 应用入口、管理器、服务、游戏界面 | 自己写 |
| [native/](native/README.md) | 运行层、扩展、本游戏的接入 | `runtime`、`eden`、`devmods` 来自上游，别的自己写 |
| `modkit/` | MOD 内核，Swift | PJDIOS |
| `features/` | 功能插件，不写地址 | PJDIOS，`autoplay` 自己写 |
| `profiles/` | 每个版本的地址、摘要、规则表 | PJDIOS，加安卓的配置 |
| [pjd/](pjd/README.md) | 电脑端代码：环境、输入、生成、部署、真机测试 | 自己写 |
| `tools/` | 命令入口 | 自己写 |
| [tests/](tests/README.md) | 用例，只用自制数据 | 自己写 |
| `docs/` | 规格、规则、格式、入口卡 | 自己写 |
| `private/`、`local/` | 输入、产物、日志；任务卡、报告。不入库 | 本机 |
