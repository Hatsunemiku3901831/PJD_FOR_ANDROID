"""在项目的 WSL2 环境下运行内核用例，或者构建 pjdmod。"""

import argparse
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pjd import base, config, modkit


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    commands = cli.add_subparsers(dest="command", required=True)
    commands.add_parser("test", help="运行内核用例")
    commands.add_parser("ids", help="核对身份固定向量、登记、回收和超额歌曲")
    commands.add_parser("base", help="从本体和已核对的全部 DLC 镜像生成原版底")
    build = commands.add_parser("build", help="编译命令行或动态库")
    build.add_argument("--library", action="store_true", help="编译内核 C 接口动态库")
    build.add_argument("--android", action="store_true", help="目标为安卓 arm64，默认 Linux 主机")
    build.add_argument("--release", action="store_true", help="使用优化构建，默认调试构建")
    args = cli.parse_args()
    cfg = config.load()
    if args.command == "base":
        base.run(args)
    elif args.command in ("test", "ids"):
        modkit.test(cfg, ids=args.command == "ids")
    else:
        print(modkit.build(cfg, args.android, args.release, "PJDKit" if args.library else "pjdmod"))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        main()
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        raise SystemExit(str(error))
