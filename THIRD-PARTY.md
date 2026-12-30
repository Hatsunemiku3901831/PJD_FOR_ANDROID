# 第三方代码

每加一份第三方代码，在这里加一行。各自的许可文件跟着代码走。

| 来源 | 用在哪里 | 许可 | 状态 |
| --- | --- | --- | --- |
| [NX2Android](https://github.com/shirai91/nx2android) `edb8b502185bb4a67af652296adb93d1d669654f` | `native/runtime` | [MIT](native/runtime/nxnative/LICENSE)，另见[随附组件](native/runtime/nxnative/dm/third_party/README.md)、[libadrenotools](native/runtime/nxnative/dm/third_party/libadrenotools/LICENSE)、[linkernsbypass](native/runtime/nxnative/dm/third_party/libadrenotools/lib/linkernsbypass/LICENSE)、[SGSR](native/runtime/nxnative/dm/android/shaders/sgsr1.LICENSE) | 【实】A1 已导入 |
| [PJDIOS](https://github.com/Hatsunemiku3901831/PJDIOS-C2Research) `ba4bea40bd6b255aa9754108d58f9a48461c6633` | `modkit`、`features`、`profiles`、`native/eden`、`native/devmods` | MIT，© 2026 PJDIOS contributors，[许可原文](docs/licenses/PJDIOS.txt) | 【实】A1 已导入 |
| PJDIOS `5f91b95` | [场景帧率插件](features/stage-rate/)、[日版观察表](profiles/v589824/0100F3100DA46000/hooks.tsv)的四行、[场景用例](tests/devmods/stage.c) | MIT，[许可原文](docs/licenses/PJDIOS.txt) | 【实，仅电脑】插件和四行原样取，用例改为断言 |
| libarchive、liblzma、stb_vorbis、TOMLDecoder、DSC 参数表 | 随 PJDIOS 导入 `modkit` | [来源、版本和许可](modkit/THIRD-PARTY.md) | 【实】A1 已导入 |

## 一键安装

【网】2026-12-29 核对 [GameBanana 条款](https://gamebanana.com/wikis/334)、[接口说明](https://gamebanana.com/wikis/1899)和 [DivaModArchive v1](https://divamodarchive.com/api/v1.json)。[管理器](docs/cards/manager.md)仅响应玩家点按，按帖子访问 GameBanana apiv11 或 DivaModArchive v1。后者的 [robots.txt](https://divamodarchive.com/robots.txt) 禁止爬取 API，不做批量抓取。两站的内容不随程序分发，包另按作者许可使用。只实现协议和接口，没有引入第三方代码。

## 成绩会话

| 来源 | 用在哪里 | 许可 | 状态 |
| --- | --- | --- | --- |
| [SQLite 官方合并源码 3.55.0](https://www.sqlite.org/2026/sqlite-amalgamation-3550000.zip) | [sqlite3.c](native/third_party/sqlite/sqlite3.c)、[sqlite3.h](native/third_party/sqlite/sqlite3.h) | 公有领域，原声明保留在源码中 | 【实】保留原件空白及文本差异，构建时逐件核 SHA3-256，C 文件为 `0ec0baba5c3f7d2a1b50193495f90d4336bf218d7d10ee29af0c7dedf16d3156` |
| PJDIOS `ba4bea40bd6b` | [成绩](tests/extension/test.c)、[歌词](tests/lyric_runtime/test_observer.c)、[升级](tests/upgrade/test.c)、[衣装名](tests/devmods/names.c)、[表格](tests/devmods/tables.c)，[难度核对](pjd/scores.py)参照 `pjdios/chart_access.py` | MIT，[许可原文](docs/licenses/PJDIOS.txt) | 【实】五份 C 用例按原路径导入，输入由本项目自制 |

## 简中补字

【网】[思源黑体 SC 2.005R](https://github.com/adobe-fonts/source-han-sans/releases/tag/2.005R) 由 Adobe 发布，许可 [SIL OFL 1.1](features/zh-hans/OFL.txt)，保留字体名称 Source。构建产物名为 `glyphs.bc3`，继续按 OFL 1.1 分发。【网】[Unihan 17.0.0](https://www.unicode.org/Public/17.0.0/ucd/) 按 [Unicode License V3](features/zh-hans/Unicode.txt) 使用，只取 kTGH 2013 码位求差集。两份许可与字形包一起放在 `assets/font/`。OTF 和 Unihan 原件不进 APK。

| 电脑上的输入 | 【实】SHA-256 |
| --- | --- |
| [SourceHanSansSC-Regular.otf](https://raw.githubusercontent.com/adobe-fonts/source-han-sans/2.005R/OTF/SimplifiedChinese/SourceHanSansSC-Regular.otf) | `f1d8611151880c6c336aabeac4640ef434fa13cbfbf1ffe82d0a71b2a5637256` |
| [SourceHanSansSC-Bold.otf](https://raw.githubusercontent.com/adobe-fonts/source-han-sans/2.005R/OTF/SimplifiedChinese/SourceHanSansSC-Bold.otf) | `df2b90f5bcc6d01dfc964cec5f6d535d6b6aebd26ed7fd79a9c1b3f2112fcb6b` |
| [Unihan.zip](https://www.unicode.org/Public/17.0.0/ucd/Unihan.zip) | `f7a48b2b545acfaa77b2d607ae28747404ce02baefee16396c5d2d7a8ef34b5e` |

## 电脑端

| 来源 | 用在哪里 | 许可 | 状态 |
| --- | --- | --- | --- |
| PJDIOS `ba4bea40bd6b` 的 `pjdios/features.py`、`common.py`、`score_hooks.py`、`lyric_hooks.py` | [插件装载器](pjd/features.py)及[兼容层](pjd/shim/pjdios/)，适配登记表、设备版排序、成绩与歌词校验 | MIT，[许可原文](docs/licenses/PJDIOS.txt) | 【实，仅电脑】四个参考文件与固定提交逐字节相同，成绩校验用自制输入对照 |
| PJDAndroid `96b04b0d55a59750a4d192c6e265ebee44302dbf` | 工具与输入检查、镜像、宿主接口、真机框架、生成流程、六张日版着色器表、安卓构建与游戏入口、调试包部署和真机自测思路、日版号池、精灵表两行和空表路径、镜像读取与路径表、启动检查和镜像用例、JNI 字节传递思路 | [MIT](docs/licenses/PJDAndroid.txt) | 【实】从固定提交适配 |
| [AGP](https://developer.android.com/build) 8.10.1、[Kotlin](https://kotlinlang.org/) 2.2.0、[kotlinx.serialization](https://github.com/Kotlin/kotlinx.serialization/tree/v1.9.0) 1.9.0 | 构建插件、标准库和清单 JSON 解析 | Apache-2.0 | 【实】版本见[构建表](android/gradle/libs.versions.toml)，通过 Google Maven 和 Maven Central 解析 |
| [JUnit](https://junit.org/junit4/) 4.13.2、[Hamcrest](https://hamcrest.org/) 1.3 | JVM 单元测试 | EPL-1.0、BSD | 【实】测试使用 |
| [Ryujinx 1.3.2](native/runtime/nxnative/dm/third_party/ryujinx/README.md) 和 Spv.Generator | 桌面和安卓翻译器 | [MIT](native/runtime/nxnative/dm/third_party/ryujinx/LICENSE.txt) 和[子项目许可](native/runtime/nxnative/dm/third_party/ryujinx/src/Spv.Generator/LICENSE) | 【实】使用 NX2Android 随附源码 |
| [Gommon](https://github.com/GreemDev/Gommon) 2.8.1.2、[Humanizer](https://www.nuget.org/packages/Humanizer/3.0.10) 3.0.10、[Microsoft.IO.RecyclableMemoryStream](https://www.nuget.org/packages/Microsoft.IO.RecyclableMemoryStream/3.0.1) 3.0.1、[System.CodeDom](https://github.com/dotnet/corefx/blob/master/LICENSE.TXT) 4.4.0、[MsgPack.Cli](https://www.nuget.org/packages/MsgPack.Cli/1.0.1) 1.0.1 | 翻译器依赖 | 【网】前四项 MIT，MsgPack.Cli 为 Apache-2.0 | 【实】使用 NX2Android 自带的 DLL，限电脑构建，不进 APK |
| [Gradle 8.11.1](https://services.gradle.org/distributions/gradle-8.11.1-bin.zip) | `android/gradlew*` 和 `android/gradle/wrapper` | [Apache-2.0](android/gradle/wrapper/LICENSE)，[声明](android/gradle/wrapper/NOTICE) | 【实】沿用旧工程 Wrapper 和分发包摘要 |
| [lz4](https://pypi.org/project/lz4/)、[capstone](https://pypi.org/project/capstone/)、[Pillow](https://pypi.org/project/pillow/)、[fonttools](https://pypi.org/project/fonttools/)、[PyYAML](https://pypi.org/project/PyYAML/)、[backports.zstd](https://pypi.org/project/backports.zstd/) | 电脑端 Python 依赖 | 依次为 BSD、BSD、MIT-CMU、MIT、MIT、PSF-2.0 | 【实】版本见[依赖表](requirements.txt)，不随包分发 |
| [Swift 6.4.4](https://www.swift.org/) 和配套 Android SDK | WSL2 中编译、测试 MOD 内核 | Apache-2.0 及 Swift 运行库例外，详见工具链 `usr/share/swift/LICENSE.txt` | 【实】安装包和摘要见[安装说明](docs/SETUP.md) |
| [Android NDK](https://developer.android.com/ndk/downloads) r27c、r30 | Windows 运行层、Linux 内核 | 组件许可分别见各 NDK 的 NOTICE | 【实】构建工具 |
| [Ubuntu 24.04.5](https://releases.ubuntu.com/24.04.5/) 和编译依赖 | WSL2 构建环境 | 每包许可见发行版 `/usr/share/doc/<包名>/copyright` | 【实】仅本机使用 |
| cryptography 41.0.7（Ubuntu 的 python3-cryptography） | 只用于制作自制导入测试包 | Apache-2.0 或 BSD-3-Clause | 【静】不随应用分发 |
| [XZ Utils 的 liblzma](modkit/THIRD-PARTY.md) | CDigest 复用内核已有的 SHA-256 和轮常数，支持时用 ARM 或 x86 指令处理整块 | [0BSD](modkit/Vendor/CLzma/COPYING.0BSD) | 【实】沿用 PJDIOS 自带版本 |
| [Python 3.12](https://docs.python.org/3.12/library/codecs.html) | [生成](tools/make_codepages.py) 932 和 936 映射表 | [PSF-2.0](https://docs.python.org/3.12/license.html) | 【实】使用标准库的 cp932 与 gbk 解码结果 |

## C5 甲的翻译器试验

【实，仅电脑】以下五包供 C5 试验及安卓版翻译器编译。已逐一核对 NuGet 包内的标识、版本、作者、许可表达式和包文件 SHA-256。完整包保留在本机，离线还原。

【实，仅电脑】试验子程序从上表的 Ryujinx、Spv.Generator 和桌面翻译器编译，NativeAOT 引用了上表的五份 DLL，摘要计算沿用 liblzma 的 SHA-256。未签名试验包只装编好的原生程序，不单带 DLL。正式变体许可页附 Ryujinx、Spv.Generator 及 NativeAOT 的许可和声明。

| 官方包 | 用途 | 许可 | SHA-256 |
| --- | --- | --- | --- |
| [Microsoft.DotNet.ILCompiler](https://api.nuget.org/v3-flatcontainer/microsoft.dotnet.ilcompiler/10.0.16/microsoft.dotnet.ilcompiler.10.0.16.nupkg) 10.0.16 | NativeAOT 编译目标 | Microsoft，MIT | `7a13857e375b337ed08d1385aadd582a5c1946a2b6581b2f9f4bd9ab5cf26fac` |
| [Microsoft.NET.ILLink.Tasks](https://api.nuget.org/v3-flatcontainer/microsoft.net.illink.tasks/10.0.16/microsoft.net.illink.tasks.10.0.16.nupkg) 10.0.16 | IL 裁剪工具 | Microsoft，MIT | `134764dcc75bf66ab8e69ac8326eeb580df4ed6ac149a997db5e94bf38c38e45` |
| [Microsoft.NETCore.App.Runtime.NativeAOT.linux-bionic-arm64](https://api.nuget.org/v3-flatcontainer/microsoft.netcore.app.runtime.nativeaot.linux-bionic-arm64/10.0.16/microsoft.netcore.app.runtime.nativeaot.linux-bionic-arm64.10.0.16.nupkg) 10.0.16 | 安卓 arm64 的 Bionic 运行库 | Microsoft，MIT | `5456dd31a3205d0646ed10d05f40aa4d4acb60f1077701c675767e8954ac6c0d` |
| [runtime.win-x64.Microsoft.DotNet.ILCompiler](https://api.nuget.org/v3-flatcontainer/runtime.win-x64.microsoft.dotnet.ilcompiler/10.0.16/runtime.win-x64.microsoft.dotnet.ilcompiler.10.0.16.nupkg) 10.0.16 | Windows x64 的主机编译器 | Microsoft，MIT | `cf244d7d2c70fde200a1e16168af1b562829284a0c20b0e62e249d31b97ae030` |
| [runtime.linux-arm64.Microsoft.DotNet.ILCompiler](https://api.nuget.org/v3-flatcontainer/runtime.linux-arm64.microsoft.dotnet.ilcompiler/10.0.16/runtime.linux-arm64.microsoft.dotnet.ilcompiler.10.0.16.nupkg) 10.0.16 | Linux arm64 编译器，还原所需 | Microsoft，MIT | `51acce4680e9430bf7f21c556fd2c5f1c5fcb171346c10bf84939b343db81286` |

## 只参考、不搬代码

| 项目 | 许可 | 参考什么 |
| --- | --- | --- |
| [Intel SHA Extensions](https://www.intel.com/content/www/us/en/developer/articles/technical/intel-sha-extensions.html) | Intel 公开指令说明 | 【网】查询处理器特性、SHA-256 指令的输入和输出，独立编写整块处理函数 |
| [DivaModLoader](https://github.com/blueskythlikesclouds/DivaModLoader) | MIT | 配置、查找次序、合表的行为 |
| [DivaModManager](https://github.com/TekkaGB/DivaModManager) 及其分支 | GPL-3.0 | 管理器的使用方式 |
| MikuMikuSwitchPlugin、eden-to-switch | GPL-2.0 | 公开说明里的事实 |
| AutoPlay、ModifierAPI | 专有，禁止反编译和取用部件 | 公开说明里的功能 |
| DivaMixPlus、pjdv_mega39s_android、AutoPlayH | 没有识别到许可证 | 公开说明 |

## 发布许可索引

【静】一行对应一份来源。运行层的版本与改动见[上游说明](native/runtime/nxnative/dm/third_party/README.md)，内核的见[内核说明](modkit/THIRD-PARTY.md)。翻译器自带的 Ryujinx、Spv.Generator 和本地化资源随对应组件。SQLite 声明摘自 sqlite3.h。

| 目录或组件 | 来源和许可 | 随附原文 |
| --- | --- | --- |
| `native/runtime/nxnative` | NX2Android 运行层，MIT | [LICENSE](native/runtime/nxnative/LICENSE) |
| `modkit` | PJDIOS 及同源插件、地址表和接入代码，MIT | [PJDIOS.txt](docs/licenses/PJDIOS.txt)、[LICENSE-DSC.txt](modkit/LICENSE-DSC.txt) |
| `PJDAndroid` | 旧工程，MIT | [PJDAndroid.txt](docs/licenses/PJDAndroid.txt) |
| `android/gradle/wrapper` | Gradle Wrapper，Apache-2.0 | [LICENSE](android/gradle/wrapper/LICENSE)、[NOTICE](android/gradle/wrapper/NOTICE) |
| `Kotlin` | Kotlin 和 kotlinx.serialization，Apache-2.0 | [LICENSE](android/gradle/wrapper/LICENSE) |
| `features/zh-hans` | 思源黑体与 Unihan，OFL 1.1 和 Unicode V3 | [OFL.txt](features/zh-hans/OFL.txt)、[Unicode.txt](features/zh-hans/Unicode.txt) |
| `.NET NativeAOT` | 10.0.16 安卓翻译程序所用运行库，MIT | [许可](docs/licenses/NativeAOT.txt)、[第三方声明](docs/licenses/NativeAOT-NOTICES.txt) |
| `Swift` | Swift 6.4.4 运行库，Apache-2.0 和运行库例外 | [Swift.txt](docs/licenses/Swift.txt) |
| `ICU` | [FoundationICU](https://github.com/swiftlang/swift-foundation-icu/tree/swift-6.4.4-RELEASE) 和 [ICU 76.1](https://github.com/unicode-org/icu/blob/release-76-1/LICENSE)，见分项声明 | [FoundationICU.txt](docs/licenses/FoundationICU.txt)、[ICU.txt](docs/licenses/ICU.txt) |
| `native/third_party/sqlite` | SQLite 3.55.0，公有领域 | [SQLite.txt](docs/licenses/SQLite.txt) |
| `modkit/Vendor/CArchive` | libarchive | [COPYING](modkit/Vendor/CArchive/COPYING)、[补充声明](modkit/Vendor/CArchive/NOTICES)（PJDIOS 49347c3） |
| `modkit/Vendor/CLzma` | liblzma | [COPYING](modkit/Vendor/CLzma/COPYING)、[COPYING.0BSD](modkit/Vendor/CLzma/COPYING.0BSD) |
| `modkit/Vendor/TOMLDecoder` | TOMLDecoder | [LICENSE.md](modkit/Vendor/TOMLDecoder/LICENSE.md) |
| `modkit/Vendor/stb_vorbis` | stb_vorbis | [LICENSE](modkit/Vendor/stb_vorbis/LICENSE) |
| `native/runtime/nxnative/dm/third_party/bcdec` | bcdec，MIT | [LICENSE](native/runtime/nxnative/dm/third_party/bcdec/LICENSE) |
| `native/runtime/nxnative/dm/third_party/flip` | NVIDIA FLIP，BSD-3-Clause | [LICENSE](native/runtime/nxnative/dm/third_party/flip/LICENSE) |
| `native/runtime/nxnative/dm/third_party/fusion-pixel-font` | 融合像素字体及三种来源字体，OFL 1.1 | [OFL.txt](native/runtime/nxnative/dm/third_party/fusion-pixel-font/OFL.txt)、[OFL.txt](native/runtime/nxnative/dm/third_party/fusion-pixel-font/LICENSES/ark-pixel/OFL.txt)、[OFL.txt](native/runtime/nxnative/dm/third_party/fusion-pixel-font/LICENSES/cubic-11/OFL.txt)、[LICENSE.txt](native/runtime/nxnative/dm/third_party/fusion-pixel-font/LICENSES/galmuri/LICENSE.txt) |
| `native/runtime/nxnative/dm/third_party/libadrenotools` | libadrenotools，BSD-2-Clause | [LICENSE](native/runtime/nxnative/dm/third_party/libadrenotools/LICENSE) |
| `native/runtime/nxnative/dm/third_party/libadrenotools/lib/linkernsbypass` | linkernsbypass，BSD-2-Clause | [LICENSE](native/runtime/nxnative/dm/third_party/libadrenotools/lib/linkernsbypass/LICENSE) |
| `native/runtime/nxnative/dm/third_party/libvpx` | libvpx，BSD 及专利声明 | [LICENSE](native/runtime/nxnative/dm/third_party/libvpx/LICENSE)、[PATENTS](native/runtime/nxnative/dm/third_party/libvpx/PATENTS) |
| `native/runtime/nxnative/dm/third_party/macnativegames` | MacNativeGames，MIT | [LICENSE](native/runtime/nxnative/dm/third_party/macnativegames/LICENSE) |
| `native/runtime/nxnative/dm/third_party/ryujinx` | Ryujinx，MIT | [LICENSE.txt](native/runtime/nxnative/dm/third_party/ryujinx/LICENSE.txt) |
| `native/runtime/nxnative/dm/third_party/ryujinx/src/Spv.Generator` | Spv.Generator，MIT | [LICENSE](native/runtime/nxnative/dm/third_party/ryujinx/src/Spv.Generator/LICENSE) |
| `native/runtime/nxnative/dm/third_party/stb_vorbis` | stb_vorbis | [LICENSE](native/runtime/nxnative/dm/third_party/stb_vorbis/LICENSE) |
| `native/runtime/nxnative/dm/third_party/vulkan-headers` | Vulkan-Headers，按文件声明 | [LICENSE.md](native/runtime/nxnative/dm/third_party/vulkan-headers/LICENSE.md) |
| `native/runtime/nxnative/dm/third_party/zstd` | Zstandard，选用 BSD | [LICENSE](native/runtime/nxnative/dm/third_party/zstd/LICENSE) |
| `native/runtime/nxnative/dm/third_party/flip/tool/stb_image.h` | stb_image.h，许可随头文件 | [stb_image.h](native/runtime/nxnative/dm/third_party/flip/tool/stb_image.h) |
| `native/runtime/nxnative/dm/third_party/flip/tool/stb_image_write.h` | stb_image_write.h，许可随头文件 | [stb_image_write.h](native/runtime/nxnative/dm/third_party/flip/tool/stb_image_write.h) |
| `native/runtime/nxnative/dm/third_party/flip/tool/tinyexr.h` | tinyexr.h，许可随头文件 | [tinyexr.h](native/runtime/nxnative/dm/third_party/flip/tool/tinyexr.h) |
| `native/runtime/nxnative/dm/android/shaders/sr.frag` | SGSR 1.0，BSD-3-Clause | [sgsr1.LICENSE](native/runtime/nxnative/dm/android/shaders/sgsr1.LICENSE) |
| `native/runtime/nxnative/dm/gfx/nvn/include/nvn.h` | h1k421，MIT | [nvn.h](native/runtime/nxnative/dm/gfx/nvn/include/nvn.h) |
| `native/runtime/nxnative/dm/gfx/nvn/nvn_tex.c` | [deko3d](https://github.com/devkitPro/deko3d/blob/master/LICENSE)，zlib | [deko3d.txt](docs/licenses/deko3d.txt) |
| `native/runtime/nxnative/dm/tools/tt_dat/Lzham.cs` | LZHAM，公有领域，来源声明在文件头 | [Lzham.cs](native/runtime/nxnative/dm/tools/tt_dat/Lzham.cs) |
| `native/runtime/nxnative/dm/gfx/tools/dmsh_xlate_bin/Gommon.dll` | [Gommon](https://github.com/GreemDev/Gommon/blob/master/LICENSE)，MIT | [Gommon.txt](docs/licenses/Gommon.txt) |
| `native/runtime/nxnative/dm/gfx/tools/dmsh_xlate_bin/Humanizer.dll` | [Humanizer](https://github.com/Humanizr/Humanizer/blob/main/license.txt)，MIT | [Humanizer.txt](docs/licenses/Humanizer.txt) |
| `native/runtime/nxnative/dm/gfx/tools/dmsh_xlate_bin/Microsoft.IO.RecyclableMemoryStream.dll` | [Microsoft.IO.RecyclableMemoryStream](https://github.com/microsoft/Microsoft.IO.RecyclableMemoryStream/blob/master/LICENSE)，MIT | [RecyclableMemoryStream.txt](docs/licenses/RecyclableMemoryStream.txt) |
| `native/runtime/nxnative/dm/gfx/tools/dmsh_xlate_bin/MsgPack.dll` | [MsgPack](https://github.com/msgpack/msgpack-cli/blob/master/LICENSE.txt)，Apache-2.0 | [MsgPack.txt](docs/licenses/MsgPack.txt) |
| `native/runtime/nxnative/dm/gfx/tools/dmsh_xlate_bin/System.CodeDom.dll` | [System.CodeDom](https://github.com/dotnet/corefx/blob/master/LICENSE.TXT)，MIT | [CodeDom.txt](docs/licenses/CodeDom.txt) |
