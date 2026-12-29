# 歌姬计划A · PJD for Android

让自己主机导出的日版《初音ミク Project DIVA MEGA39's》1.0.9 在安卓上运行。运行层来自 [NX2Android](https://github.com/shirai91/nx2android)，MOD 内核和插件来自 PJDIOS。这是独立的自用工程，与官方及 DivaModManager 无隶属关系。

> An unofficial Android port for the Japanese Switch release of Project DIVA MEGA39's v1.0.9. Build it on Windows with your own game data. This repository includes no game, music, keys or ready-to-play APK.

[从源码构建](docs/SETUP.md) · [玩家使用说明](docs/USAGE.md) · [MOD 规则](docs/MODS.md) · [开发入口](Harness.md)

## 开始前

- 安卓 12 或更新、骁龙 8 系、支持 arm64。实测机仅华为 Mate X3 外屏。目标 720p、60 帧。
- Windows x64、WSL2，另备自己的日版游戏文件，解开并合好 1.0.9 更新和配套的 27 份 DLC。仅 28 份镜像就约 39 GiB，电脑和手机都要另留构建或导入空间。
- 使用者自行构建调试包和准备数据。仓库不提供游戏文件、密钥或可直接游玩的安装包。

## 目前验到了哪里

| 功能 | 证据和限制 |
| --- | --- |
| 原版 | 【实】Mate X3 已进选曲、演奏、结算和重开。一次同进程 20 场的游戏内存峰值为 2438.08 MiB。60 帧对照三首均为全 COOL。两项分场测试，尚未在最终包一起验收。 |
| 管理器 | 【实】实机已测隔离库导入、取消和工作进程中断恢复。日常使用先备份存档。列表快滑仍会掉帧，熄屏时导入可能暂停。 |
| MOD | 【实，仅电脑】歌曲、场景、衣装、资源四类共 21 个代表包已回归。全开收下 211 首不同歌曲。实机未完成整组验证，网页一键安装也待实测。 |
| 画面 | 【实】导入影片曾在调试场次完整播放。没有[自备明文](docs/SETUP.md)时，导入歌的小图在首次选中前可能为空。合图仅电脑验证。120 Hz 在测试机上会回落，默认 60。1080p 暂不可选。 |

手机直接导入原始游戏容器、PC 插件 DLL、影片转码均不在当前流程内。干净 Windows 从零构建和完整实机验收仍待完成。范围见[规格](docs/SPEC.md)。

## 许可

本仓库自己的代码用 [MIT](LICENSE)。第三方代码和字体见 [THIRD-PARTY](THIRD-PARTY.md)。代码许可不含游戏、音乐或 MOD 的使用和分发权。
