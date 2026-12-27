"""检查本机的编译、部署工具和路径。"""

import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pjd import config, toolchain


def main(root=config.ROOT):
    try:
        paths = config.load(root)
    except ValueError as error:
        print(error)
        ok = False
        tools = config.locations(root, {})
    else:
        tools = paths.tools
        python = paths.executable("python")
        if root == config.ROOT and python.is_file() and not python.samefile(sys.executable):
            return subprocess.call([python, "-B", __file__])
        ok = True
        for name in ("images", "inputs", "reference", "build", "logs"):
            print(f"路径 {name}  {getattr(paths, name)}")
    for passed, message in toolchain.checks(root, tools):
        print(message)
        ok &= passed
    return 0 if ok else 1


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
