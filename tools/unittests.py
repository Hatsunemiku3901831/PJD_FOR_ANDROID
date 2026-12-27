"""Run every test class of tests/ in its own process, side by side."""

import os
import subprocess
import sys
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    # Windows 管道默认用本地代码页，父子进程统一用 UTF-8 保存用例输出。
    sys.stdout.reconfigure(encoding="utf-8")
    os.environ["PYTHONIOENCODING"] = "utf-8"
    os.chdir(ROOT)
    sys.path.insert(0, str(ROOT))
    classes = sorted({name(case) for case in cases(unittest.defaultTestLoader.discover("tests", top_level_dir="."))})
    if not classes:
        raise SystemExit("no tests found")
    with ThreadPoolExecutor(min(8, os.cpu_count() or 1)) as pool:
        results = list(pool.map(run, classes))
    for done in results:
        print(done.stdout.decode(errors="replace"), end="")
    failed = [target for target, done in zip(classes, results) if done.returncode]
    raise SystemExit("FAILED " + " ".join(failed) if failed else None)


def cases(suite):
    for item in suite:
        yield from cases(item) if isinstance(item, unittest.TestSuite) else [item]


def name(case):
    # A module that cannot be imported arrives as a _FailedTest whose id names the module.
    return case.id().removeprefix("unittest.loader._FailedTest.") if type(case).__name__ == "_FailedTest" \
        else f"{type(case).__module__}.{type(case).__qualname__}"


def run(target):
    return subprocess.run([sys.executable, "-B", "-m", "unittest", target], stdout=subprocess.PIPE, stderr=subprocess.STDOUT)


if __name__ == "__main__":
    main()
