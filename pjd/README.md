# pjd

电脑端的 Python 代码。由 [config.py](config.py) 定位输入和产物，[toolchain.py](toolchain.py) 记录工具版本和目录，[elf.py](elf.py) 核对安卓动态库。

- 命令入口在 `tools/`，这里只放被调用的模块。
- [generate.py](generate.py) 按[清单](manifest.py)准备模块与[着色器](shaders.py)，[apk.py](apk.py) 另行编译和检查调试、正式两个变体，均用本机调试签名。
- 运行层的 Python 工具只经过一个模块引用，别处不写 `native/runtime` 的路径。
- 镜像、输入、参考的位置只由一个模块从 `local.properties` 读，别处不自己拼。在副本里，它按 `pjd.main` 去主目录找。产物只写进自己这份的 `private/`。
- [phone.py](phone.py) 选择设备和安装调试包，[deploy.py](deploy.py) 校验、推送、启动。真机步骤都要有总时限。卡住就取证、停掉、往下走。
- [memory.py](memory.py) 在 Mate X3 上按秒记录游戏进程的脏页、交换、硬件缓冲、文件驻留和温度。工作进程的内存测试复用同一套分项解析。
- [refresh.py](refresh.py) 复用演奏入口，将整曲帧率、逐音符速度和内存分场核验。
- [play.py](play.py) 按歌单和结果判据执行测试，[play_device.py](play_device.py) 在调试包的测试会话里等待游戏事件、控制手柄、候温和取证。命令见[演奏测试](../docs/formats/play.md)。
- [tour.py](tour.py) 在同一个测试进程中换曲，[tour_report.py](tour_report.py) 从逐秒原文复算分项与增长。命令和校准见[巡检](../docs/formats/tour.md)。
- 遇到不认识的配置行就报错，写明文件和行号，不跳过。

看[工作区卡](../docs/cards/workspace.md)和[安装说明](../docs/SETUP.md)。
