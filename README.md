# 歌姬计划A · PJD for Android

把 Nintendo Switch 日版《初音ミク Project DIVA MEGA39's》（`0100F3100DA46000`）1.0.9 和它的 27 份 DLC 移植到安卓的离线自用工程。安装包里没有游戏文件、歌曲和密钥，游戏、DLC 和 MOD 都用自己的文件在手机上导入。

它是 [PJDIOS](https://github.com/Hatsunemiku3901831/PJDNX) 的安卓版。运行层基于仓内的 [NX2Android](https://github.com/shirai91/nx2android)：按配方改写游戏的 ARM64 代码、转制着色器，由宿主实现 Horizon 系统服务，并把 NVN 图形转到 Vulkan。MOD 内核和多数功能插件来自 PJDIOS。选曲、判定和结算都由原游戏完成。本工程与官方及 DivaModManager 无隶属关系。

> PJD for Android is a personal, offline Android port of the Japanese Nintendo Switch release of *Hatsune Miku: Project DIVA MEGA39's* (v1.0.9 with up to 27 DLC), built on the NX2Android runtime and the mod kernel from PJDIOS. It targets Snapdragon 8 series phones on Android 12 or later. No game files, keys or songs are included here or in the app. You import your own game, DLC and song packs on the device. Documentation is in Chinese.

**下载** 还没有公开发布 APK，目前要自己[从源码构建](#首次构建)。

[玩家使用说明](docs/USAGE.md) · [MOD 规则](docs/MODS.md) · [安装和构建说明](docs/SETUP.md) · [开发入口](Harness.md)

文中的标记：【实】跑过，【静】只读过代码，【推】推测。写着“仅电脑”的没有上过手机。

## 功能

这里写的是已经做进去的功能，哪些在手机上验过见[项目状态](#项目状态)。

- **原版玩法** 由原游戏选曲、判定、演奏和结算，使用标准判定。默认 720p、60 帧。
- **在手机上导入游戏** 选自己的日版 XCI 或 NSP 和 `prod.keys`，应用自己整理成镜像、改写代码、转制着色器。DLC 可以不全，以后随时补。见[导入游戏](#导入游戏)。
- **在手机上管理 MOD** 导入 DivaModLoader（DML）格式的歌曲包、衣装包、资源包和公共素材包，可以开关、拖动排序、删除和搜索，开关和次序能存成几套方案。详情里写明每个包收了什么、没收什么、被谁盖住。见[歌曲包](#歌曲包)。
- **一键安装** 在 GameBanana 或 DivaModArchive 点安装链接，或者把链接粘贴进管理器，确认文件和大小后才下载。
- **保留原曲号** 导入的歌尽量沿用作者的原号，最高到 24575。撞上官方号、保留号或超出范围的才另发，详情里写明原因。
- **影片和 3D PV** 带影片就放影片，带 3D PV 就放 3D。影片不转码，缺关键素材的退回影片或封面，并写明缺什么。
- **Eden** 原始包当普通歌曲包导入，其中 144 首使用固定的成绩身份，算法与 PJDIOS 相同。
- **扩展成绩** 原生 300 个成绩槽保持原样。导入歌的成绩写入独立的 SQLite 库，按歌曲身份、谱面修订、规则指纹和模式分开记录，换号、停用或删掉再导入都不丢。
- **长歌词** 接管超过原生 75 字节缓冲的歌词行，最长 255 字节，不截断文本。
- **难度开放** 开放已有的 Extreme 与 Extra Extreme 谱面。
- **简体中文** 游戏语言和管理器均为简体中文。导入的歌缺字时现补字形，补不上的显示成方框。
- **触控与外设** 触控按键可调整位置、大小和透明度。双摇杆默认不显示，在左半屏或右半屏的空白处按下滑动，即以落点为中心驱动对应摇杆。触控、手柄和键盘可以同时用，键位见 [keyboard.tsv](profiles/0100F3100DA46000/keyboard.tsv)。
- **存档备份** 存档和扩展成绩一起导出成 ZIP，导入后还能恢复上一份。自动演奏用单独的测试档，不计入玩家成绩。


## 项目状态

开发中。原版和四类 MOD 在一台华为 Mate X3（骁龙 8+ Gen 1，合上后的外屏）上跑通了，别的手机都没试过。

| 级别 | 现状 |
| --- | --- |
| 电脑 | 【实，仅电脑】歌曲、场景、衣装、资源四类共 21 个代表包已回归。手机导入用的那份 XCI，生成的 28 份镜像和五个程序模块在电脑上逐一核对通过 |
| 导入游戏 | 【实】0.2.0 试装包从空应用导入 XCI 里的本体、更新和 27 份 DLC，打完《Yellow》Hard，退出重开后成绩还在 |
| 原版演奏 | 【实】停用全部 MOD 打完 266 Hard，平均 59.982 帧，最长一帧 34.8 毫秒。中途因电池到 42 °C 暂停过，不含暂停区间 |
| MOD | 【实】启用 For The Sky、Eden F 2nd、Hyperbole、Restore Cut Songs、Green Peony 和 Miku sings SEGA 六个包，共 13 首导入歌。影片、绿牡丹衣装正常，SEGA 包的音效文件有打开记录。从 Chrome 点 GameBanana 一键安装，成功导入 PPD SE |
| 原曲号 | 【实】用调试包导入 843 首，全部保留原号，五位号 15061 和 Eden 的 1230 重开后都读回成绩。这批包是精简过的，只留五首原音轨，没有影片和三维场景 |
| 切换和升级 | 【实】演奏中切到桌面或进管理器，返回后能接着打。试装包从版本码 200 覆盖到 201，成绩、选曲位置和启用的 MOD 都在，镜像没有重导 |
| 内存 | 【实】701 从演奏到结算的采样峰值为 1748.17 MiB |
| 还没试 | 其他手机、内屏、实体手柄和键盘的插拔、触控手感、完整的千首曲库连续演奏、在全新的 Windows 上构建 |

### 0.2.0 验收包

【实，仅电脑】以下 APK 早于原曲号功能，均用本机临时调试身份签名，仅供本地核验，没有公开提供。正式发布前需重新签名并更新摘要。试装包的包名带 `.trial`，可以和原应用并存，数据分开。

| 变体 | 版本码 | SHA-256 |
| --- | --- | --- |
| release | 200 | `71734c5f7916e46552fa6077788cbba21146f9e2d92cca3284fc701f996bb3db` |
| trial | 200 | `8ded16c6ff9afffd127d4b5b713c68c4ffcdab9aea93b441a8f13c72a7284b98` |
| trial | 201 | `16e74991838074b6a8e2b4029be21b3aaf742aebe1fcc0470270fc599a59bbee` |

## 已知问题

**画面和运行**

- 【实】只有 720p、60 帧。Mate X3 外屏请求 120 Hz 后会回落到 60。1080p 只留了位置，暂不可选。
- 【实】熄屏时导入会暂停，亮屏后继续。请让管理器留在前台。
- 【实】连续换很多首歌，内存会涨。旧版不挂 MOD 连换 60 首，峰值为 2693 MiB。
**歌曲**

- 【静】导入歌不参加网络排行。游戏每张播放列表最多收录 393 首。
- 【实，仅电脑】有 4 首歌因官方占号会换号：Restore Cut Songs 的 19《鸽子》、27《甩葱歌》、207《saturation》，以及 Eden F 2nd 的 701《Melt（F2 版）》。
- 【实，仅电脑】Eden 的 182 首里有 4 首不收：1206、1224、1312 的谱面时间为负或倒退，1375 缺结束标记。
- 【实，仅电脑】Core 为 83、93、95、276、434、623 提供的补谱，不作为新歌导入。
- 【实】For The Sky 的《空に免じて》在选曲和结算时，曲名图位置显示 `SONG_LOGOPVID` 占位字样。封面、小图和影片可见。
- 【静】Restore Cut Songs 的 19、27、207 缺动作，只有静态背景。【实】27 的封面由小图补出，放大后不太清楚。

## 环境要求

**玩**

- 骁龙 8 系手机，安卓 12 以上，arm64。
- 自己的日版本体、1.0.9 更新（XCI 或 NSP）和从自己主机导出的 `prod.keys`。DLC 最多 27 份。
- 全装的镜像约 39 GiB，另留 2 GiB 临时空间。源包也放在手机上时还要算上它，约 40 GiB 的整合 XCI，复制前至少空出 81 GiB。

**构建**

- Windows x64 和 WSL2。Windows 侧要 Python 3.12、JDK 21、Android SDK 36、NDK r27c 和 .NET SDK 10，WSL2 侧要 Ubuntu 24.04、Swift 6.4.4 和 NDK r30。版本、下载地址和摘要见[工具表](docs/SETUP.md#要装什么)。
- 从自己主机导出的游戏文件：合好 1.0.9 更新的本体和全部 27 份 DLC，解开成目录。
- 【推】从零准备，电脑另留 80 GiB，手机另留 50 GiB，不含原始输入和 MOD。

## 首次构建

完整步骤以[安装说明](docs/SETUP.md#第一次从源码到选曲)为准，这里是概要。装好工具，把游戏文件和工具的位置写进根目录的 `local.properties`，再在项目根目录依次执行：

```powershell
python -B -m pip install --user --only-binary=:all: -r requirements.txt
python -B tools/doctor.py
python -B tools/build.py debug-key
python -B tools/build.py inputs
python -B tools/build.py generate
python -B tools/build.py apk
python -B tools/modkit.py base
```

`doctor` 有报错就先处理，不要往下走。做完以后用数据线连上开了 USB 调试的手机，下面这条会安装调试包、传游戏数据并启动：

```powershell
python -B tools/build.py run
```

`private/` 和 `local.properties` 被 Git 忽略，游戏文件、密钥和产物都只留在本机。

## 构建选项

都写在 `python -B tools/build.py` 后面，参数以 `--help` 为准。

| 动作 | 作用 |
| --- | --- |
| `inputs` | 核对输入，做成 28 份镜像。加 `--check` 只核对已有的 |
| `generate` | 生成改写后的模块、着色器和清单。加 `--check` 只核对现有产物 |
| `debug-key` | 首次创建本机调试身份，已有则保留。换了身份就不能覆盖安装 |
| `apk` | 编译并核对调试包，不读游戏输入。加 `--release` 编译正式变体 |
| `debug` | `generate` 加 `apk` |
| `run` | 编译并增量部署到手机，再启动。加 `--no-launch` 只部署 |

调试包的游戏数据由电脑传，正式变体能在手机上导入游戏。正式变体要另备五个 NuGet 包，没有配置正式签名时用本机调试身份，只供本地验证，见[构建正式变体](docs/SETUP.md#构建-020-正式变体和试装包)。

## 导入游戏

用正式变体时，第一次点图标就会打开「准备游戏」。选上自己的游戏包和密钥，点「开始导入」，完成后点「启动游戏」。

- **认什么** 日版的 XCI 和 NSP，本体、更新和 DLC 可以多选。装在 zip、7z、rar 里的先解开。
- **密钥** 只保存需要的几行，留在应用内部，不进备份，随时能在设置里删。
- **DLC** 有几份装几份，以后在管理器设置里点「补游戏文件」。很多 MOD 要用 DLC 里的动作、舞台和特效，建议装齐。
- **导入时** 插上电，停在页面上，不要熄屏。中途取消可以重来。

以后点图标直接进游戏。长按图标选「MOD 管理」，或者从游戏内菜单进，都能打开管理器。上次异常退出时，管理器会写明原因，有可用的原版底就能「不带 MOD 启动」。详见[使用说明](docs/USAGE.md)。

## 歌曲包

在管理器点「导入 MOD」，从别的应用分享过来，或者用一键安装，都可以。ZIP、7z、RAR 和解开的文件夹都收，加密或分卷的压缩包不收。导完点「应用更改」，退出游戏再打开才生效。典型的 DML 歌曲包如下，歌号和文件名取自包自身的声明。

```text
曲包甲/
  config.toml
  rom/
    mod_pv_db.txt
    script/pv_1234_extreme.dsc
    sound/song/pv_1234.ogg
    2d/spr_sel_pv1234.farc
    2d/spr_sel_pvtmb.farc
    movie/pv_1234.usm
```

- **能玩就收** 坏的部分就地跳过并写明原因。坏一张谱只丢那一档，影片放不了退回封面，3D 缺舞台退回影片或封面。
- **次序** 所有包共用一条次序，排在上面的优先。两个包有同一原号的歌，只有上面的生效。
- **影片** 收 USM 和 MP4，编码是 VP9 或 8 位 H.264，一部不超过 512 MiB。
- **衣装和配饰** 最多导入衣装 393 套，发型和配饰合计 690 件，超出的先待用。一套的贴图超过 64 MiB 时自动缩小。
- **Eden 和 Core** 曲包能单独启用、排序和删除。Core 当素材库用，不列成歌曲，另给 7 首官方歌加 10 条核对过的另唱。
- **放不了的** New Classics 的谱面不收。PC 的 DLL 插件不会运行，靠它做的效果会没有，歌照样检查和导入。
- **成绩** 停用、删除、换次序、换背景都不影响。换了谱面算另一份成绩。
- **出错时** 导入或应用没做完，继续用上次成功的结果。

完整规则见 [MOD 规则](docs/MODS.md)。

## 检查与测试

```powershell
python -B tools/gate.py check index delta diff py doctor
```

以 `ALL PASS` 结尾才算过。这几项查文档链接、上游改动登记、空白改动、Python 用例和本机环境。Swift 内核、安卓编译、代表包回归等其余的门见 [Harness.md](Harness.md#现在能用的命令)。公开测试只用自制数据。

## 目录结构

| 路径 | 内容 |
| --- | --- |
| [android](android/README.md) | 唯一的应用：入口、MOD 管理器、导入服务和游戏界面 |
| [native](native/README.md) | `runtime` 是 NX2Android 运行层，`ext` 是通用扩展，`session` 接入本游戏，`eden` 和 `devmods` 来自 PJDIOS |
| [modkit](modkit) | Swift 内核 PJDModKit，检查、转制和合并导入的 MOD，手机和电脑共用 |
| [features](features) | 功能插件：扩展成绩、曲号范围、小图组、长歌词、难度开放、简中、高刷、自动演奏等 |
| [profiles](profiles) | 游戏版本的配置：改写地址、输入摘要、键位和规则表 |
| [pjd](pjd/README.md) | 电脑端代码：核对输入、生成、部署和真机测试 |
| [tools](tools) | 构建和检查的命令入口 |
| [tests](tests/README.md) | 用例，只用自制数据 |
| [docs](docs) | 规格、规则、格式和领域入口卡 |
| `private/`、`local/` | 本机的输入、产物、日志和工作记录，不入库 |

## 文档

- [USAGE.md](docs/USAGE.md)：玩家操作、存档和已知问题。
- [SETUP.md](docs/SETUP.md)：装环境、构建和部署。
- [MODS.md](docs/MODS.md)：MOD 收什么、怎么冲突、显示什么提示。
- [SPEC.md](docs/SPEC.md)：做什么、不做什么、分层和发布标准。
- [Harness.md](Harness.md)：工程入口，检查命令和按任务选择领域的路由表。
- [AGENTS.md](AGENTS.md)：协作规则与编码规范。
- 领域入口卡：[host](docs/cards/host.md) · [graphics](docs/cards/graphics.md) · [catalog](docs/cards/catalog.md) · [charts](docs/cards/charts.md) · [media](docs/cards/media.md) · [audio](docs/cards/audio.md) · [lyrics](docs/cards/lyrics.md) · [modules](docs/cards/modules.md) · [scores](docs/cards/scores.md) · [manager](docs/cards/manager.md) · [upstream](docs/cards/upstream.md) · [workspace](docs/cards/workspace.md)。

## 致谢与许可

本仓库自己的代码采用 [MIT 许可](LICENSE)，第三方代码各按原许可，不含游戏、音乐或 MOD 的使用和分发权。许可全文在管理器设置里可以看，完整清单见 [THIRD-PARTY.md](THIRD-PARTY.md)。

| 来源 | 用途 | 许可 |
| --- | --- | --- |
| [NX2Android](https://github.com/shirai91/nx2android)（提交 `edb8b502`） | 运行层，位于 `native/runtime`，含本地改动 | MIT，见 [LICENSE](native/runtime/nxnative/LICENSE) |
| [PJDIOS](https://github.com/Hatsunemiku3901831/PJDNX)（提交 `ba4bea40`） | MOD 内核、功能插件、版本配置、成绩和歌词会话 | MIT，见[许可原文](docs/licenses/PJDIOS.txt) |
| Ryujinx 着色器库、libadrenotools 等 | 随运行层提供的第三方代码 | 各自原许可，见 [third_party/README.md](native/runtime/nxnative/dm/third_party/README.md) |
| TOMLDecoder、libarchive、liblzma、stb_vorbis、DSC 指令参数表 | 编进 Swift 内核 | 各自原许可，见 [modkit/THIRD-PARTY.md](modkit/THIRD-PARTY.md) |
| [SQLite](https://www.sqlite.org/) | 扩展成绩库 | 公有领域 |
| [思源黑体](https://github.com/adobe-fonts/source-han-sans) | 简体中文补字的字形 | SIL OFL 1.1，见 [OFL.txt](features/zh-hans/OFL.txt) |
| [DivaModLoader](https://github.com/blueskythlikesclouds/DivaModLoader) | 只参考 MOD 的格式和合并行为，未包含其代码 | MIT |
| [DivaModManager](https://github.com/TekkaGB/DivaModManager) | 只参考管理器的使用方式，未包含其代码 | GPL-3.0 |
| Eden Project 及各歌曲 MOD | 由用户自己准备和导入，不随程序分发 | 归原作者 |
