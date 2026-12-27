"""构建命令入口。"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pjd import inputs


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(required=True)
    images = sub.add_parser("inputs", help="核对输入，准备单文件镜像")
    images.add_argument("--check", action="store_true", help="只核对已有镜像")
    images.set_defaults(run=inputs.run)
    args = parser.parse_args()
    try:
        args.run(args)
    except (OSError, ValueError) as error:
        raise SystemExit(str(error)) from error


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    main()
