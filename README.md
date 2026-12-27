# PJD for Android

把 Nintendo Switch 日版《初音ミク Project DIVA MEGA39's》1.0.9 移植到安卓的离线自用工程。运行层来自 [NX2Android](https://github.com/shirai91/nx2android)，MOD 内核和功能插件来自 PJDIOS。

> A personal, offline Android port of the Japanese Nintendo Switch release of *Hatsune Miku: Project DIVA MEGA39's* v1.0.9. This repository holds build tools, host code and configuration only. No game data, keys or songs are included; you must supply your own.

【实】可在 Windows x64 上核对日版输入和制作镜像。Swift 内核使用 WSL2 的 Ubuntu 24.04 构建。调试包已在 Mate X3 上进入选曲和演奏。环境和命令见[安装说明](docs/SETUP.md)。

## 打算做成什么样

- 点图标进游戏，原版玩法不变。
- 单独的 MOD 管理器：导入 DivaModLoader 格式的歌曲、场景、衣装和资源包，开关、排序、多套方案。
- 720p，面向骁龙 8 系手机。

设计从[规格](docs/SPEC.md)看起。

## 许可

本仓库自己的代码用 [MIT](LICENSE)。第三方代码见 [THIRD-PARTY.md](THIRD-PARTY.md)。
