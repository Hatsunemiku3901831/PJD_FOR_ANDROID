"""构建命令入口。"""

import argparse
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pjd import apk, deploy, generate, inputs


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(required=True)
    images = sub.add_parser("inputs", help="核对输入，准备单文件镜像")
    images.add_argument("--check", action="store_true", help="只核对已有镜像")
    images.set_defaults(run=inputs.run)
    generate_cmd = sub.add_parser("generate", help="从用户的输入准备模块、着色器和清单")
    generate_cmd.add_argument("--check", action="store_true", help="只核对现有清单与产物")
    generate_cmd.set_defaults(run=generate.run)
    sub.add_parser("apk", help="只编译和检查调试包，不读取游戏输入").set_defaults(run=apk.run)
    sub.add_parser("debug", help="准备游戏产物并构建调试包").set_defaults(run=debug, check=False)
    sub.add_parser("run", help="编译并增量部署到已授权的骁龙 8 系测试机").set_defaults(run=deploy.run)
    parser.set_defaults(display="720p", framerate=60)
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
