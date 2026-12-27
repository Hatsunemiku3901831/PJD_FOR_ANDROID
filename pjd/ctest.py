"""编译和运行安卓 arm64 宿主用例。"""

import subprocess
import sys

from pjd import config, runtime

REMOTE = "/data/local/tmp/pjdfa-native"
PROGRAMS = ("observe", "menu", "menu-action")


def main():
    cfg = config.load()
    out = cfg.build / "ctest"
    if sys.argv[1:] == ["build"]:
        build(cfg, out)
    elif sys.argv[1:] == ["run"]:
        run([cfg.executable("adb")], out)
    else:
        raise SystemExit("python -B -m pjd.ctest build|run")


def build(cfg, out):
    dm, session = runtime.DM, cfg.root / "tests/session"
    library = runtime.build_host(cfg, config.PROFILE, out)
    generated = out / "gen" / config.PROFILE.name
    cc = [cfg.executable("ndkRuntime"), "--target=aarch64-linux-android31", "-O2", "-ffixed-x18",
          "-D_GNU_SOURCE", "-ffunction-sections", "-fdata-sections", "-Wl,--gc-sections",
          "-I", dm / "android/compat/include", "-I", dm / "host", "-I", generated]
    subprocess.run([*cc, "-I", cfg.root / "native/session", session / "observe.c", session / "observe.S",
                    out / "gen/entry.elf.S", dm / "host/hle.c", dm / "host/hle_bigstack.c",
                    dm / "host/ext_unity.c", "-o", out / "observe"], check=True, timeout=30)
    for name, flags in (("menu", []), ("menu-action", ["-DWITH_ACTION"])):
        subprocess.run([*cc, *flags, "-I", dm / "android", session / "menu.c", "-lm", "-o", out / name],
                       check=True, timeout=30)
    print(f"已构建 {library.name} 和 {len(PROGRAMS)} 个测试程序")


def test_device(devices):
    for line in devices.splitlines():
        fields = line.split()
        if fields[1:2] == ["device"] and "model:ALT_AL00" in fields:
            return fields[0]


def run(adb, out):
    serial = test_device(subprocess.check_output([*adb, "devices", "-l"], text=True, timeout=10))
    if not serial:
        raise SystemExit("没有跑，未连接已授权的 Mate X3（ALT-AL00）")
    adb = [*adb, "-s", serial]
    subprocess.run([*adb, "shell", f"mkdir {REMOTE}"], check=True, timeout=10)
    names = " ".join(PROGRAMS)
    try:
        subprocess.run([*adb, "push", *(out / name for name in PROGRAMS), REMOTE], check=True, timeout=30)
        tests = " && ".join(f"./{name}" for name in PROGRAMS)
        subprocess.run([*adb, "shell", f"cd {REMOTE} && chmod 700 {names} && {tests}"], check=True, timeout=210)
    finally:
        subprocess.run([*adb, "shell", f"cd {REMOTE} && rm -f {names} && cd .. && rmdir {REMOTE}"],
                       check=True, timeout=10)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
