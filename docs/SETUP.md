# 安装说明

在 Windows x64 上搭环境。**现在只能跑文档和 Python 的检查，还不能构建应用。**

版本按 2026-12-27 核对的这台开发机写。摘要一栏空着的，由任务卡填：A2 填运行层和安卓的工具，S1 填 Swift 和 NDK r30。没填摘要的工具，不能写进自动安装脚本。

## 现在就能跑的

要 Python 3.12 和 Git。

```powershell
python -B -m pip install --user --only-binary=:all: -r requirements.txt
python -B tools/gate.py check index delta diff py
```

`diff` 要先有一次提交。

## 要装什么

| 工具 | 版本 | 用在 | 这台电脑 | SHA-256 |
| --- | --- | --- | --- | --- |
| Python | 3.12 | 全部电脑端代码 | 有，3.12.10 | A2 |
| Git | 2.38 以上，`upstream.py check` 要用 `merge-tree --write-tree` | 接上游 | 有，2.56.0 | 不用 |
| NDK r27c | 27.2.12479018 | 运行层、`native/` 的 C 代码 | 有 | A2 |
| .NET SDK | 10 | 着色器翻译器 | 有，10.0.405 | A2 |
| platform-tools | 不限 | adb | 有，37.0.4 | A2 |
| JDK | 21 | Gradle | 有，Temurin 21.0.13.1 | A2 |
| Android SDK Platform | 36 | 应用 | 有 | A2 |
| Android Build Tools | 36.0.0 | 应用 | 有 | A2 |
| MSVC 和 Windows SDK | VS 生成工具 2022 | Swift 在 Windows 上编译 | 有，MSVC 14.44、SDK 10.0.26100 | 不用 |
| Swift | 6.4.4，不用更低的 | MOD 内核 | **没有** | S1 |
| NDK r30 | 和 Swift 6.4.4 配套 | 只编 MOD 内核 | **没有** | S1 |
| WSL2 和 Ubuntu 24.04 | 大概率要装 | 在电脑上跑内核用例；Swift 在 Windows 上编不过时也用它编 | **没有** | S1 |

- 两份 NDK 并存。运行层用 r27c，Swift 内核用 r30，互不替换。
- r27c 编的每个 `.so` 要带链接参数 `-Wl,-z,common-page-size=16384`，不然在 16 KB 页的系统上可能装不起来。`android` 门逐个查（B2）。
- NDK r27c、.NET、platform-tools 在 `%APPDATA%\nx2android\toolchains`。
- Android SDK 在 `%LOCALAPPDATA%\Android\Sdk`，JDK 在 `%LOCALAPPDATA%\PJDAndroid\jdk-21`（旧工程装的，沿用）。
- 新装的放 `%LOCALAPPDATA%\PJD_FOR_ANDROID`。
- Gradle、AGP、Kotlin、Compose 的版本由 A2、B2 定，写进 Gradle 的版本表。

Python 依赖：`lz4`、`capstone`、`pillow`、`fonttools`、`pyyaml`、`backports.zstd`，这台电脑都有。版本号由 A2 写死。

## 从哪里下载

只用官方来源。

| 工具 | 来源 | 大小 |
| --- | --- | --- |
| Python | [python.org](https://www.python.org/downloads/) | |
| NDK、Platform、Build Tools、platform-tools | [Android 开发者网站](https://developer.android.com/ndk/downloads)，先看许可 | r30 约 730 MB |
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

路径用正斜杠。每个文件夹里要有什么，见[工作区卡](cards/workspace.md)。

用 `git worktree` 另开一份副本时，把这个文件拷过去，加一行 `pjd.main=<主目录>`。镜像、输入和参考就从主目录读，不用再拷 42 GB。

## 测试机

在手机上设一次：

1. 开发者选项：打开“USB 调试”和“仅充电模式下允许 ADB 调试”，关掉“监控 ADB 安装应用”，打开“充电时屏幕不休眠”。
2. 第一次连接时，勾“始终允许使用这台计算机进行调试”。
3. 关掉纯净模式，去掉锁屏密码。
4. 屏幕刷新率设成“高”。

## 还没有写的

| 内容 | 哪张卡补 |
| --- | --- |
| 检查环境的命令、各工具的摘要 | A2 |
| 导入游戏文件、做镜像 | A3 |
| 编译内核 | S1、S2 |
| 编译、安装、推送、启动 | B2、B12、B3 |
| 无人值守测试 | B8 |
| 从零构建的完整说明 | D5 |
