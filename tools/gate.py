"""Run named gates: python -B tools/gate.py <task> <gate>...

A gate is one command that exits 0 when it passes. Cards add rows to GATES. Logs go to private/logs/<task>/.
Gates of one call run side by side, except those in ALONE, which share the phone or a build directory.
"""

import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from pjd import config

PYTHON = [sys.executable, "-B"]
GATES = {
    "release": [*PYTHON, "tools/check_release.py"],
    "index": [*PYTHON, "tools/check_index.py"],
    "delta": [*PYTHON, "tools/upstream.py", "delta"],
    "diff": ["git", "diff", "--check", "HEAD", "--", ".", ":!native/runtime", ":!modkit", ":!features"],
    "py": [*PYTHON, "tools/unittests.py"],
    "doctor": [*PYTHON, "tools/doctor.py"],
    "inputs": [*PYTHON, "tools/build.py", "inputs", "--check"],
    "recipe": [*PYTHON, "-m", "pjd.recipe_build"],
    "modkit": [*PYTHON, "tools/modkit.py", "test"],
    "modkit-phone": [*PYTHON, "-m", "pjd.device_tests", "phone"],
    "native-build": [*PYTHON, "-m", "pjd.ctest", "build"],
    "native": [*PYTHON, "-m", "pjd.ctest", "run"],
    "generated": [*PYTHON, "-m", "pjd.generate", "--verify"],
    "base": [*PYTHON, "-m", "pjd.base_check"],
    "ids": [*PYTHON, "tools/modkit.py", "ids"],
    "eden": [*PYTHON, "-m", "pjd.eden"],
    "library": [*PYTHON, "-m", "pjd.library"],
    "update": [*PYTHON, "-m", "pjd.update"],
    "cuts": [*PYTHON, "-m", "pjd.cuts"],
    "songs": [*PYTHON, "-m", "pjd.songs"],
    "voices": [*PYTHON, "-m", "pjd.voices"],
    "art": [*PYTHON, "-m", "pjd.art"],
    "packs": [*PYTHON, "tools/packs.py"],
    "scenes": [*PYTHON, "-m", "pjd.scenes"],
    "core": [*PYTHON, "-m", "pjd.core"],
    "costumes": [*PYTHON, "-m", "pjd.modules", "costumes"],
    "resources": [*PYTHON, "-m", "pjd.modules", "resources"],
    "movies": [*PYTHON, "-m", "pjd.movies"],
    "kit": [*PYTHON, "-m", "pjd.kit_check"],
    "work": [*PYTHON, "-m", "pjd.work"],
    "android": [*PYTHON, "tools/build.py", "apk"],
}
# core 和 scenes 的首次运行会向同一个底和场景缓存目录发布。
ALONE = {"native", "modkit-phone", "work", "core", "packs"}


def main():
    task, names = (sys.argv[1:2] or [""])[0], sys.argv[2:]
    if not names or set(names) - set(GATES):
        raise SystemExit(f"{__doc__}\ngates: {' '.join(GATES)}")
    if "native" in names and "native-build" not in names:
        names.insert(0, "native-build")
    logs = config.logs() / task
    logs.mkdir(parents=True, exist_ok=True)
    together = [name for name in names if name not in ALONE]
    with ThreadPoolExecutor() as pool:
        results = dict(zip(together, pool.map(lambda name: passes(name, logs), together)))
    for name in names:
        if name not in ALONE:
            continue
        if name == "native" and not results["native-build"]:
            (logs / "native.log").write_text("没有跑，native-build 失败。\n", "utf-8")
            results[name] = False
        else:
            results[name] = passes(name, logs)
    failed = [name for name in names if not results[name]]
    print("FAILED " + " ".join(failed) if failed else "ALL PASS")
    raise SystemExit(bool(failed))


def passes(name, logs):
    log, start = logs / f"{name}.log", time.monotonic()
    with log.open("wb") as out:
        limit = {"modkit": 300, "modkit-phone": 300, "recipe": 180, "generated": 120, "android": 180,
                 "base": 240, "kit": 300, "work": 720, "ids": 60, "eden": 60, "library": 180,
                 "update": 180, "cuts": 300, "songs": 180, "voices": 180, "art": 180,
                 "scenes": 420, "core": 420, "movies": 180, "costumes": 180, "resources": 180}.get(name)
        try:
            code = subprocess.run(GATES[name], cwd=ROOT, stdout=out, stderr=subprocess.STDOUT, timeout=limit).returncode
        except subprocess.TimeoutExpired:
            out.write(f"{name} 超过 {limit} 秒\n".encode())
            code = 1
    print(f"{'ok  ' if code == 0 else 'FAIL'} {name} {time.monotonic() - start:.0f}s {log.relative_to(ROOT).as_posix()}",
          flush=True)
    return code == 0


if __name__ == "__main__":
    main()
