"""构建命令入口。"""

import argparse
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pjd import apk, deploy, generate, inputs, memory, play


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(required=True)
    images = sub.add_parser("inputs", help="核对输入，准备单文件镜像")
    images.add_argument("--check", action="store_true", help="只核对已有镜像")
    images.set_defaults(run=inputs.run)
    generate_cmd = sub.add_parser("generate", help="从用户的输入准备模块、着色器和清单")
    generate_cmd.add_argument("--check", action="store_true", help="只核对现有清单与产物")
    generate_cmd.set_defaults(run=generate.run)
    sub.add_parser("debug-key", help="首次创建本机调试身份，已有则保留").set_defaults(run=apk.debug_key)
    package = sub.add_parser("apk", help="用调试签名编译并核对一个变体，不读取游戏输入")
    package.add_argument("--release", action="store_true", help="编译正式变体")
    package.set_defaults(run=apk.run)
    sub.add_parser("debug", help="准备游戏产物并构建调试包").set_defaults(run=debug, check=False, release=False)
    device = sub.add_parser("run", help="编译并增量部署到已授权的骁龙 8 系测试机")
    device.add_argument("--no-launch", action="store_true", help="部署后不打开游戏，供测试会话使用")
    device.set_defaults(run=deploy.run)
    play.commands(sub)
    mem = sub.add_parser("mem", help="记录游戏进程内存、当前界面和温度")
    mem.add_argument("--card", required=True, help="日志所属卡号，如 B4")
    mem.add_argument("--seconds", type=int, required=True, help="采样秒数，每秒一次")
    mem.add_argument("--stage", help="当前阶段，如选曲、加载、演奏。省略时记录当前界面名")
    mem.set_defaults(run=memory.run)
    parser.set_defaults(display="720p")
    args = parser.parse_args()
    try:
        args.run(args)
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        raise SystemExit(str(error)) from error


def debug(args):
    generate.run(args)
    apk.run(args)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    main()
