# 安装说明

在 Windows x64 上搭环境。【实】已验证工具检查和 Gradle 的 help 任务，应用模块由 B2 接入。

【实】2026-12-27 直接检查已安装的工具。没有安装包时只记录实测版本。分发包摘要取自固定提交的 Wrapper 配置。

## 现在就能跑的

要 Python 3.12 和 Git。

```powershell
python -B -m pip install --user --only-binary=:all: -r requirements.txt
python -B tools/doctor.py
python -B tools/gate.py check index delta diff py doctor
```

先按下文建立 `local.properties`。`doctor` 列出工具版本和配置路径，缺项或版本不对时退出码为 1。`diff` 要先有一次提交。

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
| MSVC 和 Windows SDK | VS 生成工具 2022 | Swift 在 Windows 上编译 | 有，MSVC 14.44、SDK 10.0.26100 | 已装，未核摘要 |
| Swift | 6.4.4，不用更低的 | MOD 内核 | **没有** | S1 |
| NDK r30 | 和 Swift 6.4.4 配套 | 只编 MOD 内核 | **没有** | S1 |
| WSL2 和 Ubuntu 24.04 | 大概率要装 | 在电脑上跑内核用例；Swift 在 Windows 上编不过时也用它编 | **没有** | S1 |

- 两份 NDK 并存。运行层用 r27c，Swift 内核用 r30，互不替换。
- 【实】r27c 同时传 `-Wl,-z,max-page-size=16384` 和 `-Wl,-z,common-page-size=16384`。只传前者，样品的 LOAD 均已对齐，但 GNU_RELRO 末尾落在 `0x9000`。[检查函数](../pjd/elf.py) 还核对 Android note 的修订名和构建号。
- NDK r27c、.NET、platform-tools 在 `%APPDATA%\nx2android\toolchains`。
- Android SDK 在 `%LOCALAPPDATA%\Android\Sdk`，JDK 在 `%LOCALAPPDATA%\PJDAndroid\jdk-21`。清理旧工程的本地工具目录前，先把 JDK 移走并更新 `pjd.jdk`。
- 新装的放 `%LOCALAPPDATA%\PJD_FOR_ANDROID`。
- [版本表](../android/gradle/libs.versions.toml) 固定 AGP 8.10.1、Kotlin 2.2.0 和 Compose BOM 2025.05.01。Wrapper JAR 的实测 SHA-256 为 `2db75c40782f5e8ba1fc278a5574bab070adccb2d21ca5a6e5ed840888448046`。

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
| MSVC、Windows SDK | [Visual Studio Build Tools](https://visualstudio.microsoft.com/downloads/)、[Windows SDK](https://developer.microsoft.com/windows/downloads/windows-sdk/) | |
| .NET SDK 10 | [Microsoft](https://dotnet.microsoft.com/download/dotnet/10.0) | |
| JDK 21 | [Adoptium](https://adoptium.net/temurin/releases/?version=21) | |
| Swift 6.4.4 | [swift.org](https://www.swift.org/install/windows/) | 约 2.1 GB |

## Swift：Windows 和 WSL2

- 【网】官方教程只写了 macOS 和 Linux，但 Windows 安装包里带着安卓 SDK。没找到别人在 Windows 上完整跑通的记录，S1 来试。
- 安装时要勾上安卓 arm64。不要用 `swift sdk install`，那份下载包不支持 Windows。
- 编译目标 `aarch64-unknown-linux-android31`。
- 就算 Windows 能编出安卓库，内核用例多半跑不了：代码直接用了 `lstat`、`mmap` 这类 Windows 没有的接口【静】。所以大概率要装 WSL2，最好开工前就装好。
- 装 WSL2 要管理员确认，可能要重启，还可能影响 VMware 的运行方式，由用户来点。
- S1 定下用 WSL2 的话，**从源码构建的人也要装 WSL2**，README 和这一页都要写明。

## 本机设置

根目录建 `local.properties`，不入库：

```properties
pjd.gameRoot=<解开的日版所在文件夹>
pjd.mods=<Steam 版的 mods 文件夹>
```

可选 `pjd.oldImages` 指向已有的镜像目录。用 `pjd.<工具名>` 覆盖工具根目录，名字见[工具表](../pjd/toolchain.py)，运行层 NDK 叫 `ndkRuntime`。相对路径从项目根目录算。签名键留给正式构建，不在检查结果中显示。

验证 Gradle 时将 `JAVA_HOME` 设为上述 JDK 根目录，执行以下命令。已装好分发包时可加 `--offline`。

```powershell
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

## 测试机

在手机上设一次：

1. 开发者选项：打开“USB 调试”和“仅充电模式下允许 ADB 调试”，关掉“监控 ADB 安装应用”，打开“充电时屏幕不休眠”。
2. 第一次连接时，勾“始终允许使用这台计算机进行调试”。
3. 关掉纯净模式，去掉锁屏密码。
4. 屏幕刷新率设成“高”。

## 还没有写的

| 内容 | 哪张卡补 |
| --- | --- |
| 编译内核 | S1、S2 |
| 编译、安装、推送、启动 | B2、B12、B3 |
| 无人值守测试 | B8 |
| 从零构建的完整说明 | D5 |
