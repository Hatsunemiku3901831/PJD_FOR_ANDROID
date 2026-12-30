# 安装说明

在 Windows x64 上搭环境。【实，仅电脑】新克隆在已有工具链、Gradle 缓存、字体、调试身份与 28 份镜像的电脑上完成了输入核对、生成、调试包构建和做底。没有在全新的 Windows 上验证过构建。【实】已验证环境检查、日版输入生成与调试包构建。

【实】2026-12-27 直接检查已安装的工具。没有安装包时只记录实测版本。分发包摘要取自固定提交的 Wrapper 配置。

## 第一次从源码到选曲

【静】先从[下载页](#从哪里下载)安装 Git for Windows 和 64 位 Python 3.12，把两个命令加入 PATH，重新打开 PowerShell。以下逐行执行，把方括号里的占位内容换成自己的地址或目录。命令失败先处理该步。工具和用户输入不在仓库里。

1. 在空目录克隆，建议选本机 NTFS 盘上的短路径，全程只用 ASCII 字符。调试身份和同盘着色器输入会用到硬链接，Android 构建插件会检查项目路径中的非 ASCII 字符。先确认 `python` 是 3.12，克隆时保留完整历史才能运行源码检查。

```powershell
git --version
python -B --version
git clone "[仓库地址或本机仓库路径]" pjdf
Set-Location pjdf
python -B -m pip install --user --only-binary=:all: -r requirements.txt
```

2. 照[工具表](#要装什么)和[下载页](#从哪里下载)安装 JDK 21、Android SDK、NDK r27c、.NET SDK 10 和 platform-tools。再按[内核环境](#在-wsl2-中编译-swift)装 WSL2、Swift 和 NDK r30，做到 `Pop-Location` 返回项目根目录。Gradle 由 Wrapper 下载。先建字体和 MOD 目录。

```powershell
New-Item -ItemType Directory -Force private/lab/C8,private/inputs/mods
```

按[字体清单](../THIRD-PARTY.md#简中补字)取两个 OTF，保持原名放入 `private/lab/C8/`，核对两行 SHA-256。

```powershell
Get-FileHash -Algorithm SHA256 -Path private/lab/C8/*.otf | Format-List Path,Hash
```

3. 游戏文件从自己的主机导出，解开并合好 1.0.9 更新，准备好 27 份 DLC。目录布局见[输入说明](#核对游戏输入和制作镜像)。在根目录用文本编辑器新建 UTF-8 的 `local.properties`，已有时只补缺项。以下各项填目录，用正斜杠。没有 PC MOD 时保留示例的空目录。

```properties
pjd.gameRoot=[游戏根目录]
pjd.mods=private/inputs/mods
pjd.jdk=[包含 bin/javac.exe 的 JDK 21 目录]
pjd.ndkRuntime=[解压后的 android-ndk-r27c 目录]
pjd.dotnet=[包含 dotnet.exe 的目录]
pjd.adb=[包含 adb.exe 的 platform-tools 目录]
pjd.platform=[Android SDK 根目录]/platforms/android-36
pjd.buildTools=[Android SDK 根目录]/build-tools/36.0.0
```

可选。要把导入歌的小图放到日版共用图集，请在做底前把自己已有的明文成员放在 `private/inputs/spr_sel_pvtmb.bin`，共 2,570,728 字节，SHA-256 见[版本清单](../profiles/v589824/0100F3100DA46000/content-lock.json)的同名项。不要放归档或其他版本。此文件和合图仅供自用，调试部署单独传到应用目录，均不装入 APK。没有它也能构建，见[小图说明](formats/texture.md)。

4. 逐项检查、创建调试身份、核对镜像、生成启动文件、编译应用和制作底。以下都是电脑步骤。首次 Gradle 解析依赖需要网络，`apk` 中的 Gradle 步骤限 400 秒，建议先按[本机设置](#本机设置)预热。不要同时启动多个编译。

```powershell
python -B tools/doctor.py
python -B tools/build.py debug-key
python -B tools/build.py inputs
python -B tools/build.py generate
python -B tools/build.py apk
python -B tools/modkit.py base
```

【静】`debug-key` 仅为调试构建创建本地身份，已有 `private/android-user/debug.keystore` 会保留。换目录构建要继续覆盖安装时，先在本地保留并沿用自己的调试身份，不要上传它。签名不同不能覆盖，切勿为了安装直接清数据。未设置正式签名的 APK 只用于本地验证。

5. 用数据线连接一台安卓 12 或更新、支持 arm64 的骁龙 8 系手机。启用 USB 调试，在手机上确认这台电脑的授权。保持解锁亮屏并确认允许安装。仅连一台已授权设备时不用指定型号。若有多台，按[部署说明](#安装调试包和启动)明确选择。

```powershell
python -B tools/build.py run
```

【静】等待传输和启动。启动命令只检查进程。跳过片头，在标题画面确认，进入主菜单的节奏游戏。新存档若先出现模式选择或教学，按画面提示继续，看到曲目列表才算进入选曲。若先看到管理器，读顶部原因。操作、备份和已知问题见[玩家说明](USAGE.md)。内存采样只对校准过的 Mate X3 有验收意义。

### 时间和空间

【推】从零准备建议电脑另留 80 GiB，手机原版另留 50 GiB，均不含原始输入和 MOD。工具下载、首次安装和重启视网络另计。下面按本机速度估算，不作为新机器限时。

| 步骤 | 预计用时 | 新增空间 |
| --- | --- | --- |
| 克隆、安装依赖、准备两份字体 | 5–15 分钟 | 约 1 GiB |
| Windows 工具和 WSL2 环境 | 30–90 分钟 | 约 20 GiB，含下载缓存 |
| 检查工具、创建调试身份 | 1 分钟内 | 不足 1 MiB，不含工具缓存 |
| 从散文件制作镜像 | 10–40 分钟 | 约 39.1 GiB |
| 生成启动文件、编译应用和做底 | 5–20 分钟 | 建议留 10 GiB 给临时产物和缓存 |
| 首次部署并进入选曲 | 15–45 分钟，降温另计 | 手机约 40 GiB，另留安装和临时空间 |

## 要装什么

| 工具 | 版本 | 用在 | 这台电脑 | SHA-256 |
| --- | --- | --- | --- | --- |
| Python | 3.12 | 全部电脑端代码 | 有，3.12.10 | 已装，未核摘要 |
| Git | 2.38 以上，`upstream.py check` 要用 `merge-tree --write-tree` | 接上游 | 有，2.56.0 | 已装，未核摘要 |
| NDK r27c | 27.2.12479018 | 运行层、`native/` 的 C 代码 | 有 | 已装，未核摘要 |
| .NET SDK | 10 | 着色器翻译器 | 有，10.0.405 | 已装，未核摘要 |
| platform-tools | 不限 | adb | 有，37.0.4 | 已装，未核摘要 |
| JDK | 21 | Gradle | 有，Temurin 21.0.13.1 | 已装，未核摘要 |
| Android SDK Platform | 36 | 应用 | 有 | 已装，未核摘要 |
| Android Build Tools | 36.0.0 | 应用 | 有 | 已装，未核摘要 |
| Gradle | 8.11.1 | Android 构建 | 已装，未核原安装包 | 配置锁定 `f397b287023acdba1e9f6fc5ea72d22dd63669d59ed4a289a29b1a76eee151c6` |
| WSL2 | 3.0.5.0 | 编译和运行 Swift 用例 | 已装，内核 6.18.58.1-1 | 已装，未核摘要 |
| [Ubuntu 24.04.5](https://releases.ubuntu.com/24.04.5/ubuntu-24.04.5-wsl-amd64.wsl) | amd64，WSL | Linux 环境 | 已导入 | `bb415d824822c4b878125729af451a5d18fb13d1cf5cbed9a7393ad64ac6039e` |
| [Swift](https://download.swift.org/swift-6.4.4-release/ubuntu2404/swift-6.4.4-RELEASE/swift-6.4.4-RELEASE-ubuntu24.04.tar.gz) | 6.4.4 | MOD 内核 | 已装，约 3.5 GiB | `d43c5cd756284117b617ffc7a2bfa262073c2777eb13c26ef5f2fc68b6e28ef6` |
| [Swift Android SDK](https://download.swift.org/swift-6.4.4-release/android-sdk/swift-6.4.4-RELEASE/swift-6.4.4-RELEASE_android.artifactbundle.tar.gz) | 6.4.4 | 安卓交叉编译 | 已装，约 1.2 GiB | `02cbb6152920de71709c135d21e4b6797ee136825f834ed68396246f4a20f770` |
| [NDK r30 Linux](https://dl.google.com/android/repository/android-ndk-r30-linux.zip) | 30.0.16248370 | 只编 MOD 内核 | 已装，约 2.3 GiB | `753611f410d002cfcd3f3dc2ef49aad532089d3180b436c060a90bf0fcb64df2` |

【静】安装 Android 命令行工具时，把解压出的 `bin`、`lib` 等放到 SDK 根目录下的 `cmdline-tools/latest/`。确认 `bin/sdkmanager.bat` 就在这一层下。在 PowerShell 执行以下命令，按提示阅读许可。下例使用默认 SDK 根目录，换目录时让后面的 `pjd.platform` 和 `pjd.buildTools` 指向同一套 SDK。

```powershell
$env:JAVA_HOME = "[JDK 21 根目录]"
$env:ANDROID_HOME = "$env:LOCALAPPDATA/Android/Sdk"
& "$env:ANDROID_HOME/cmdline-tools/latest/bin/sdkmanager.bat" "platforms;android-36" "build-tools;36.0.0" "platform-tools"
```

- 两份 NDK 并存。运行层用 r27c，Swift 内核用 r30，互不替换。
- 【实】r27c 同时传 `-Wl,-z,max-page-size=16384` 和 `-Wl,-z,common-page-size=16384`。只传前者，样品的 LOAD 均已对齐，但 GNU_RELRO 末尾落在 `0x9000`。[检查函数](../pjd/elf.py) 还核对 Android note 的修订名和构建号。
- 【静】新装的工具可放在 `%LOCALAPPDATA%\PJD_FOR_ANDROID`，Android SDK 可用上例目录。把实际位置填入第一节的 `local.properties`。按上例安装的 platform-tools 就在 SDK 根目录下。
- 【静】开发机沿用的默认目录为 `%APPDATA%\nx2android\toolchains` 下的 NDK r27c、.NET 和 platform-tools，以及 `%LOCALAPPDATA%\PJDAndroid\jdk-21` 下的 JDK。新机器无需安装旧工程。清理旧工程的本地工具目录前，先把 JDK 移走并更新 `pjd.jdk`。
- [版本表](../android/gradle/libs.versions.toml) 固定 AGP 8.10.1、Kotlin 2.2.0 和 Compose BOM 2025.05.01。Wrapper JAR 的实测 SHA-256 为 `2db75c40782f5e8ba1fc278a5574bab070adccb2d21ca5a6e5ed840888448046`。

【实，仅电脑】编译 APK 前，按[来源和摘要](../THIRD-PARTY.md)把 `SourceHanSansSC-Regular.otf`、`SourceHanSansSC-Bold.otf` 放在 `private/lab/C8/`，副本也可从主目录读取。运行 `python -B -m pjd.glyphs` 生成补字点阵，`python -B -m pjd.glyph_check` 解码核对。构建离线读已登记名单，无需游戏字表和 Unihan。只有复核名单时才另放同表列出的 `Unihan.zip`，执行 `python -B -m pjd.glyph_list private/lab/C8/Unihan.zip`，需要已核的日版镜像。

Python 依赖：`lz4`、`capstone`、`pillow`、`fonttools`、`pyyaml`、`backports.zstd`，这台电脑都有。版本见[依赖表](../requirements.txt)。

## 从哪里下载

只用官方来源。

| 工具 | 来源 | 大小 |
| --- | --- | --- |
| Python | [python.org](https://www.python.org/downloads/) | |
| Git | [Git for Windows](https://git-scm.com/download/win) | |
| NDK r27c、r30 | [r27c Windows](https://dl.google.com/android/repository/android-ndk-r27c-windows.zip)、[Android NDK](https://developer.android.com/ndk/downloads)，先看许可 | r30 约 730 MB |
| SDK Platform、Build Tools | [Android SDK Manager](https://developer.android.com/tools/sdkmanager)，安装 `platforms;android-36` 和 `build-tools;36.0.0` | |
| platform-tools | [Google Windows 版](https://dl.google.com/android/repository/platform-tools-latest-windows.zip) | |
| Gradle | [8.11.1 分发包](https://services.gradle.org/distributions/gradle-8.11.1-bin.zip)，Wrapper 首次运行时获取 | |
| .NET SDK 10 | [Microsoft](https://dotnet.microsoft.com/download/dotnet/10.0) | |
| JDK 21 | [Adoptium](https://adoptium.net/temurin/releases/?version=21) | |
| WSL2 | [Microsoft](https://learn.microsoft.com/windows/wsl/install)，Ubuntu 与两份 Swift 包见上表 | |

## 在 WSL2 中编译 Swift

【实】电脑端和安卓端都在同一个 Ubuntu 24.04 环境编译。目标为 `aarch64-unknown-linux-android31`。源码从 Windows 工作区读，编译缓存放在 WSL2 的 Linux 文件系统中。

【静】已有专用发行版 `PJDF-24.04` 时跳过本节，先按第一节配置并用 `doctor` 检查。已装 WSL2 但没有专用发行版时，跳过下一条安装命令。首次安装时，在管理员 PowerShell 只安装 WSL，按提示重启。下文另行导入指定版本的 Ubuntu。

```powershell
wsl.exe --install --no-distribution
```

回到普通 PowerShell 的项目根目录，确认 WSL 状态并建立下载目录。重启过就先用 `Set-Location "[克隆出的 pjdf 目录]"` 回到这里。

```powershell
wsl.exe --status
$tools = "$env:LOCALAPPDATA\PJD_FOR_ANDROID"
New-Item -ItemType Directory -Force "$tools\downloads"
```

将[工具表](#要装什么)中的 Ubuntu、Swift、Swift Android SDK 和 Linux 版 NDK r30 按原名放进这个目录，逐个比对 SHA-256。

```powershell
Push-Location "$tools\downloads"
Get-FileHash -Algorithm SHA256 -Path *.wsl,*.tar.gz,*.zip | Format-List Path,Hash
```

四份摘要全部一致后，仍在下载目录执行下列命令。

```powershell
wsl.exe --import PJDF-24.04 "$tools\Ubuntu" ./ubuntu-24.04.5-wsl-amd64.wsl --version 2
wsl.exe -d PJDF-24.04
```

在该发行版的下载目录内执行下列命令。导入的镜像默认使用 root，SDK 随当前 Linux 用户安装。

```bash
apt-get update
apt-get install -y --no-install-recommends gcc g++ python3-cryptography zlib1g-dev libcurl4t64 libxml2 libsqlite3-0 libedit2 libncurses6 gpg unzip zip time
mkdir -p /opt/swift /opt/android-sdk/ndk
tar -xf swift-6.4.4-RELEASE-ubuntu24.04.tar.gz --strip-components=1 -C /opt/swift
unzip -q android-ndk-r30-linux.zip -d /opt/android-sdk/ndk
mv /opt/android-sdk/ndk/android-ndk-r30 /opt/android-sdk/ndk/30.0.16248370
export PATH="/opt/swift/usr/bin:$PATH"
export ANDROID_HOME=/opt/android-sdk
swift sdk install "$PWD/swift-6.4.4-RELEASE_android.artifactbundle.tar.gz"
swift sdk list
exit
```

退出 Linux 后，在刚才的 PowerShell 返回项目根目录。

```powershell
Pop-Location
```

按前文补齐本机设置后执行 `python -B tools/doctor.py`。其中 `swift` 组核对 WSL2、Swift、对应的 Android SDK 和 Linux 版 NDK。需要改安装目录时，`pjd.swift` 和 `pjd.ndkSwift` 用 Linux 路径，分别指向 Swift 和 NDK 根目录。NDK 目录结构保持为 `<SDK>/ndk/<完整版本号>`。

### 编译和测试内核

```powershell
python -B tools/modkit.py build
python -B tools/modkit.py build --release
python -B tools/modkit.py build --android
python -B tools/modkit.py build --android --release
python -B tools/gate.py check modkit
```

产物在 `private/build/modkit/<linux 或 android>/<debug 或 release>/pjdmod`。Windows 负责调用 WSL2，Linux 版程序在发行版内运行。安卓产物的架构、段对齐和 NDK 标记由 [ELF 检查](../pjd/elf.py)核对。

【实，仅电脑】Swift 6.4.4 在本机把 `DeviceCostumes.swift` 放到编译分组开头时，调试构建报 `JSON` 循环引用。调试构建每个模块固定一个编译批次，带 `-O` 的调试测试用三个批次。release 构建和测试套件的并行方式不变。

`modkit` 用上面的命令单独跑，不与其他门同时点名。新增套件默认并行，必须共用可写状态时才标串行并在旁边说明原因。

【静】首次运行 `ids` 和 `eden` 时各自要编译一份 Swift 用例，两道门各限 120 秒。

【实】上游 248 条用例中，5 条收件箱和 3 条影片编解码依赖苹果系统，1 条探针需要未导入的 Python 工具。电脑逐项核对剩余 [239 条](../tests/modkit-portable.txt)，手机再去掉读仓库源码的 1 条。新增用例[单独计算](../pjd/modkit.py)。`python -B tools/make_codepages.py --check` 可复核内置的 932、936 表。

### 电脑端的场景、衣装和资源检查

【静】`scenes`、`core`、`costumes` 和 `resources` 共用 [scenes.py](../pjd/scenes.py) 中的 `BUILD_TESTS`，给 Swift 编译器传 `-Xswiftc -O`，给 C 编译器传 `-Xcc -O2`。用 `-v` 查看 `sha256.c` 的实际命令。若参数另放在 `@…resp`，按出现次序展开，最后一个优化选项应为 `-O2`。这些选项只用于电脑上的验收程序。

【实，仅电脑】在同一份 1 GiB 自制文件上，三次 `pjdmod digest` 结果一致。本机调试版 45.9 MB/s，只优化 Swift 60.3 MB/s，两项都开 258.2 MB/s。实际时限包含合表、收包和文件读写，不能从摘要速度推算是否通过。

在本机工具链上先单独预编验收程序，之后并行测衣装与资源。

```powershell
python -B -c "from pjd import config,modkit,scenes; modkit.swift(config.load(), 'build', *scenes.BUILD_TESTS, scenes=True)"
python -B tools/gate.py check costumes resources
```

【静】上面的两门并行核对[衣装与资源](formats/costumes.md)。编译单独记时。每门从编译结束到独立核对完毕共 60 秒，包含造底、传入、收包、预览、应用、停用、读回和自制用例。每个真实样本库在本副本专属的 WSL 编译目录内临时新建。Windows 只读枚举完整样本目录，按原名通过未压缩的 tar 管道传入 WSL，不先筛歌或另存归档，传入耗时计在门内。Windows 上的 Python 通过 `\\wsl.localhost\` 读回清单、表和衣装件，逐行检查挂载路径与实物长度，不复制整库。每轮的 `request.json` 记下临时位置，`phases.json` 记录各段用时，只留本机。完整 X 的 846 件按 R08 排除忽略项后，应和库内清单的 810 件逐名、逐长度、逐摘要相符。换过封装的影片比较原件字段。另测的 Miku 衣装仅是该包的一个子集。

【静】[Core 检查](../pjd/core.py)从空库开始。除了[自制用例](../tests/CoreCases.tsv)，还由独立 Python 直接读包核对[两个 Edit 包](../tests/CoreSamples.tsv)、官方另唱和加密归档分布。WSL 传入整包，源目录所有文件名和内容的摘要相同可复用输入，仍须实际收包和应用。四片分别用 `python -B -m pjd.core fixtures`、`edit`、`masochist`、`official`，末片还会在同一库启用两包，开关 Core 一轮。`core` 和 `scenes` 共用编译目录、底和无 Core 的场景缓存。同时点名时，门会自动等其他检查跑完再执行 `core`，其四片仍并行。

### 编译内核接口

```powershell
python -B tools/modkit.py build --library --release
python -B tools/modkit.py build --library --android --release
python -B tools/gate.py check kit
```

【实，仅电脑】动态库 `libPJDKit.so` 和同环境的 `pjdmod` 在同一产物目录。编译时由 [modkit.py](../pjd/modkit.py) 将内核摘要传给 C 目标，链接时只公开[接口页](formats/kernel.md)所列的三个函数。做底也使用这个摘要。省去 `--release` 编译调试版。独立 C 用例由 WSL2 中的 GCC 编译，读表、参数错误、缺文件、取消、回调重入及多次调用均有核对。

### 从镜像做原版底

先按下文核对 28 份镜像。在 Windows 的项目根目录执行以下命令。WSL2 中的 `/usr/bin/time` 用来记录耗时和峰值内存。

```powershell
python -B tools/modkit.py base
python -B tools/gate.py check base
```

【实，仅电脑】第一条命令将全装的[原版底](formats/dmromfs1.md)写进 `private/build/base/<键>/`，相同输入复用已核对的成品。第二条在临时目录里核对一次全装结果，限 4 分钟。`run` 准备并发布全装底，启动时由游戏核对挂载。

### 安卓内核验证

【实】命令行与 JNI 试验库选静态链接 Swift 运行库和 C++ 标准库。使用 r30 的链接脚本，不改 NDK 或 Swift 安装目录。试验 APK 只有两份自编库，逐份核对 r30 和两项 16 KiB 对齐。试验代码在 [Tests/device](../modkit/Tests/device) 下，不接入游戏进程。

【实】独立单元测试使用 SDK 自带的动态 Swift Testing。部分 SDK 库的 GNU_RELRO 末尾未按 16 KiB 对齐，NDK 自带的动态 C++ 库标为 r28。它们只用于 4 KiB 页测试机的命令行测试，不能随应用发布。逐库结果保存在 `private/logs/S2/testing-runtime.log`。测试运行器和自编测试库仍走完整 ELF 检查。


需要分步对照电脑与手机的测试报告时，依次执行下面三条命令。

```powershell
python -B tools/modkit.py test
python -B -m pjd.device_tests prepare
python -B -m pjd.device_tests run
```

本机如有 S2 的私有 JNI 试验应用，`python -B -m pjd.device` 可重做六种运行方式的逐字节对照、内核用例和调试崩溃还原。未剥符号的库必须与运行版本相同。单独还原用 `python -B -m pjd.symbolize <崩溃日志> <同一构建未剥符号的库>`。

### 用自制输入验工作进程

在测试机上安装与工作区同版的调试包。测试使用应用的内部 `mods`、`work-state`、`work-probe` 三个目录，已有这些目录或工作进程还在运行时会停止。请使用专用测试机，保留已有内容。无需游戏文件。

```powershell
python -B tools/gate.py check work
```

【静】[验收脚本](../pjd/work.py)按次序运行两段，总时限 12 分钟。只跑一段可用 `python -B -m pjd.work check`，把最后一项换成下表中的参数。调试入口只接受具备系统调试权限的本机调用，读取固定目录里的自制请求。实际游戏进程的映射在游戏已运行时核对，否则单列未验。

| 参数 | 核对内容 |
| --- | --- |
| `check` | 命令行和 JNI 应答、超过 256 KiB 的应答文件、进程映射、空间不足和 1 GiB 包导入时的内存 |
| `cancel` | 解包、转制、入库前取消，长任务排队和短操作及时返回 |

【实】Mate X3 上两段均通过。熄屏后系统冻结导入线程，亮屏时由原进程继续。导入时请停在这一页，最好插着电。没有修改系统省电设置。

## 本机设置

根目录建 `local.properties`，不入库：

```properties
pjd.gameRoot=<解开的日版所在文件夹>
pjd.mods=<Steam 版的 mods 文件夹>
```

可选 `pjd.oldImages` 指向已有的镜像目录。用 `pjd.<工具名>` 覆盖工具根目录，名字见[工具表](../pjd/toolchain.py)，运行层 NDK 叫 `ndkRuntime`。相对路径从项目根目录算。签名键留给正式构建，不在检查结果中显示。

【静】在项目根目录预热 Gradle 时，填入与第一节一致的 JDK 和 Android SDK 根目录。下面的命令下载分发包并配置插件，首次编译仍需联网解析应用和测试依赖。缓存齐全后才可加 `--offline`。

```powershell
$env:JAVA_HOME = "[JDK 21 根目录]"
$env:ANDROID_HOME = "[Android SDK 根目录]"
$env:GRADLE_USER_HOME = "$PWD/private/build/gradle-home"
./android/gradlew.bat -p android help
```

路径用正斜杠。每个文件夹里要有什么，见[工作区卡](cards/workspace.md)。

用 `git worktree` 另开一份副本时，把这个文件拷过去，加一行 `pjd.main=<主目录>`。镜像、输入和参考就从主目录读，不用再拷 42 GB。

## 核对游戏输入和制作镜像

把 `pjd.gameRoot` 指向含 `v589824/ExeFS`、`v589824/RomFS` 和 `DLC/<标题 ID>/RomFS` 的目录。本体和更新需已合并。首次运行如下命令。

```powershell
python -B tools/build.py inputs
python -B tools/build.py inputs --check
```

【静】第一条命令只读已有成品。缺失时先检查 `pjd.oldImages`，同盘且整组符合[清单](../profiles/v589824/0100F3100DA46000/images.tsv)才建硬链接。否则从散文件生成缺少的镜像，全部重做需 41,944,453,214 字节。硬链接共用数据，切勿原地改写。已有镜像损坏时保留现场，移走报错的文件再重做。

第二条命令只核对输入和成品，不补文件。核对范围为 7 个 ExeFS 文件、28 个 RomFS 源目录和每份镜像的大小、索引摘要、整体摘要。散文件的内容以制作镜像时的摘要为准。两条命令在副本里都使用主目录的镜像路径。

## 生成和构建

```powershell
python -B tools/build.py debug
```

【实】先用日版 ExeFS 和 404 份 BNSH 做出 [17 份文件](cards/workspace.md)，再构建 `dev.pjdfa.game` 的调试包。两步也能单独运行。

| 命令 | 用途 |
| --- | --- |
| `python -B tools/build.py generate` | 五个模块按[配方](formats/recipe.md)生成，着色器用当前源码编译的翻译器转换。输入或生成器有变化时重做，写完才换目录 |
| `python -B tools/build.py generate --check` | 复查格式、画面档、生成器、输入、文件名单、大小和摘要，保留已有产物 |
| `python -B tools/build.py apk` | 编译调试变体。核对单元测试、清单、快捷方式、签名、16 KiB 对齐和资源名单。需要上述两份字体，使用默认工具目录时无需游戏文件和 `local.properties` |

【静】生成器摘要包括日版配置、启用的功能、Python 生成步骤、改写器和着色器工具的内容。图标启动核对清单、文件名单和大小、镜像头和索引。外部目录缺文件或有不明产物时，应用停在管理页。当前只启用 720p、60 帧。

### 构建 0.2.0 正式变体和试装包

【静】两者都用优化的 Swift 内核、`DM_RELEASE` 宿主和系统解出的安卓翻译程序。准备好上述游戏输入和镜像，把[表中五个 NuGet 包](../THIRD-PARTY.md#c5-甲的翻译器试验)按链接中的文件名放在主目录 `private/build/shader-feed/`。依次执行下列命令。

```powershell
python -B -m pjd.recipe_build
python -B tools/build.py generate
python -B tools/build.py apk --release
python -B tools/check_apk.py private/build/android/app/outputs/apk/release/app-release.apk
```

【静】`release` 版本码 200。构建时已调用[检查工具](../tools/check_apk.py)，最后一条可单独复核。只接受列出的文件，核对 APK 内五份配方的指令来源、清单、着色器任务表的七列，并检查密钥、签名材料和本机路径。不能以此替代原来连续 32 字节重合检查的结论。未获确认前仅限本机验证。

【静】正式签名只从项目根目录的 `local.properties` 读取 `pjd.releaseStoreFile`、`pjd.releaseKeyAlias`、`pjd.releaseStorePassword` 和 `pjd.releaseKeyPassword`，按 `键=值` 写，密钥库路径相对于项目根目录或用绝对路径。配置四项或全部省略。省略时使用本机临时调试身份。不要提交或分享这些文件。

【静】`python -B -m pjd.apk --trial 200` 以本机调试身份构建 `dev.pjdfa.game.trial`，输出到 `private/build/android/app/outputs/apk/trial/app-trial.apk`。与原应用分开存储。把 200 改成 201 即可构建覆盖升级用的试装包。副本沿用主目录的调试身份。`run` 仍只安装调试包。

【实】Gradle 缓存放在 `private/build/gradle-home`，首次构建从 Google Maven 和 Maven Central 解析依赖。用 AGP 的调试身份，留在本机 `private/android-user`。调试包使用系统驱动，只打包 arm64。运行层 `libdmhost.so` 使用 r27c，内核 `libPJDKit.so` 和 JNI 桥 `libpjdfjni.so` 使用 r30。后两份带符号的原件按变体放在 `private/build/modkit/android/debug/` 或同级 `release/`，用于同一构建的崩溃定位。

### C5 甲的离线试验环境

【实，仅电脑】独立试验包 `dev.pjdfa.game.lab` 用 Windows x64、.NET SDK 10.0.405、运行时 10.0.16、NDK r27c、JDK 21、Android SDK 36 和 Build Tools 36.0.0 编制。试验源码和产物只留本机。这套环境仅用于试验，主应用的构建步骤保持不变。

1. 按[五份 NuGet 包的登记](../THIRD-PARTY.md#c5-甲的翻译器试验)核对包名、版本、作者、许可及 SHA-256。前四份放同一个本地源，Linux arm64 编译器放第二个本地源。用短路径单独设置 `DOTNET_CLI_HOME` 和 `NUGET_PACKAGES`。本次长路径曾触发 MSB3030，缩短试验目录后通过。
2. 用当前源码先编桌面翻译器，核对内嵌源码摘要。试验工程引用这次编出的依赖，启用 `PublishAot`、`InvariantGlobalization`、`AllowUnsafeBlocks`、`JsonSerializerIsReflectionEnabledByDefault`。摘要计算静态链接已登记的 liblzma，资源 JSON 用 CRLF。
3. 把 r27c 的 LLVM 和 .NET SDK 加到当前进程的 PATH。`dotnet publish` 用 `-r linux-bionic-arm64 -c Release -m:1`，仅用两次 `--source` 指定本地源。设置 `DisableUnsupportedError=true`、`PublishAotUsingRuntimePack=true`、`IlcSingleThreaded=true`、`NuGetAudit=false`。用 `llvm-readelf -hlWd` 核 AArch64、解释器 `/system/bin/linker64` 和依赖 `libdl.so`、`libm.so`、`libc.so`。
4. 用 javac、D8 的 release 模式、aapt2 和 zipalign 组装未签名包，最低 API 31，目标 API 36。清单回读为 `debuggable=false`、`extractNativeLibs=true`。可执行文件置于 `lib/arm64-v8a/libdmsh_xlate.so`，配方和摘要表置于资产目录。

【实，仅电脑】编译有 IL2026、IL3050 各 8 条警告。试验子程序的 LOAD 对齐为 4096 字节。未验 16 KiB 页设备。按任意偏移连续 32 字节原文核对，清洁检查未通过。甲的独立样包未签名、未装机。甲乙合包仅限自用机试验，使用独立的一次性签名，签后重扫仍未通过。应用进程内的翻译和配方套用均未实测。

## 安装调试包和启动

【静】多台设备连接时，先列出已授权目标，再在同一 PowerShell 里指定。使用 `pjd.adb` 中填的目录。指定的设备不在线时停止。只连一台已授权设备时可跳过这两条命令。

```powershell
& "[platform-tools 目录]/adb.exe" devices
$env:ANDROID_SERIAL = "[目标序列号]"
```

【实】在已授权测试机上增量生成、构建、安装和推送，再启动游戏。要求 API 31 或更新、支持 `arm64-v8a`、骁龙 8 系。启动命令确认游戏进程存在，选曲和进歌另验。

```powershell
python -B tools/build.py run
```

【实】先准备好上面的 28 份镜像。工具在动手机文件前检查剩余空间，按 APK 摘要决定是否覆盖安装。首次运行由应用自己建外部目录。先传本体和含《Yellow》的 DLC 7，再传其余镜像。每份写到临时文件，手机上核对整份 SHA-256 和[镜像清单](formats/dmromfs1.md)一致才改名。大文件按 64 MiB 分片。断线后再次执行同一命令，续传前复核已有前缀，已完成且摘要正确的镜像会跳过。

【静】推送阶段限 45 分钟。热状态达到 3 或电池达到 42 °C 时暂停，降温时间单独计算。某步超时会收集本应用的诊断信息到 `private/logs/B12/` 并结束本应用。

## 专用验收机

【静】以下是 Mate X3 无人值守测试记录。普通安装无需改变锁屏密码或系统保护设置。

1. 开发者选项：打开“USB 调试”和“仅充电模式下允许 ADB 调试”，关掉“监控 ADB 安装应用”，打开“充电时屏幕不休眠”。
2. 第一次连接时，勾“始终允许使用这台计算机进行调试”。
3. 刷新率按各场次需要选择。

无人值守测试另见[演奏测试](formats/play.md)。
