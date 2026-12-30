"""编译和运行安卓 arm64 宿主用例。"""

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from pjd import config, phone, romfs_image, runtime, score_check

REMOTE = "/data/local/tmp/pjdfa-native"
PROGRAMS = ("observe", "menu", "menu-action", "romfs_image", "input", "descriptor_pool", "autoplay", "font",
            "thumb_sets", "stage", "present_phase")
FIXTURES = ("fixture.img", "many.img", "files.map")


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
    gfx = ["-I", dm / "android",
           "-I", dm / "gfx/nvn", "-I", dm / "gfx/nvn/include", "-I", dm / "gfx/tex",
           "-I", dm / "third_party/vulkan-headers/include"]
    subprocess.run([*cc, *gfx, "-I", cfg.root / "native/session", session / "observe.c", session / "observe.S",
                    out / "gen/entry.elf.S", dm / "host/hle.c", dm / "host/hle_bigstack.c",
                    dm / "host/ext_unity.c", "-o", out / "observe"], check=True, timeout=30)
    for name, flags in (("menu", []), ("menu-action", ["-DWITH_ACTION"])):
        subprocess.run([*cc, *flags, "-I", dm / "android", session / "menu.c", "-lm", "-o", out / name],
                       check=True, timeout=30)
    subprocess.run([*cc, "-I", dm / "android", session / "input.c", session / "input_hid.c",
                    cfg.root / "native/session/keyboard.c",
                    "-landroid", "-llog", "-lm",
                    "-o", out / "input"], check=True, timeout=30)
    subprocess.run([*cc, "-I", cfg.root / "native/session", session / "autoplay.c", *runtime.PLAY_SOURCES,
                    "-o", out / "autoplay"], check=True, timeout=30)
    compat, zstd = dm / "android/compat", dm / "third_party/zstd"
    subprocess.run([*cc, "-include", "darwin_compat.h", "-I", zstd, session / "romfs_image.c",
                    compat / "darwin_compat.c", zstd / "zstddeclib.c", "-o", out / "romfs_image"],
                   check=True, timeout=30)
    subprocess.run([*cc, "-DDM_ANDROID=1", "-include", "darwin_compat.h", *gfx, session / "descriptor_pool.c",
                    "-lm", "-o", out / "descriptor_pool"], check=True, timeout=30)
    subprocess.run([*cc, "-DDM_ANDROID=1", "-include", "darwin_compat.h", *gfx, session / "font.c",
                    compat / "sha256.c", "-o", out / "font"], check=True, timeout=30)
    subprocess.run([*cc, session / "thumb_sets.c", "-o", out / "thumb_sets"], check=True, timeout=30)
    subprocess.run([*cc, cfg.root / "tests/devmods/stage.c", "-o", out / "stage"], check=True, timeout=30)
    subprocess.run([*cc, *gfx, session / "present_phase.c", "-o", out / "present_phase"], check=True, timeout=30)
    romfs_fixtures(out)
    scores = out / "scores-test"
    scores.mkdir(exist_ok=True)
    score_check.build(cfg, cc, scores, generated, lambda cmd: subprocess.run(cmd, check=True, timeout=60))
    print(f"已构建 {library.name} 和 {len(PROGRAMS) + len(score_check.PROGRAMS)} 个测试程序")


def romfs_fixtures(out):
    with tempfile.TemporaryDirectory(dir=out) as temp:
        data = Path(temp) / "data"
        (data / "sub").mkdir(parents=True)
        (data / "block").write_bytes(bytes(range(256)) * 17)
        (data / "key").write_bytes(b"base")
        (data / "zero").write_bytes(b"")
        (data / "sub/leaf").write_bytes(b"leaf")
        romfs_image.pack(data.parent, out / "fixture.img")
    # 3000 份单字节文件直接构造索引，避免在 Windows 创建、再清理数千份小文件。
    entries = [(b"", None, True, 1, 1), (b"many", None, True, 2, 3000)]
    entries.extend((f"{i:04}".encode(), None, False, 32 + i, 1) for i in range(3000))
    head, index = romfs_image.layout(entries, 32 + 3000)
    (out / "many.img").write_bytes(head + b"x" * 3000 + index)
    (out / "files.map").write_bytes((config.ROOT / "tests/fixtures/tables/files.map").read_bytes())


def test_device(devices):
    candidates = [line for line in devices.splitlines() if "model:ALT_AL00" in line.split()]
    if not any(line.split()[1:2] == ["device"] for line in candidates):
        return None
    return phone._select("\n".join(candidates))


def run(adb, out):
    serial = test_device(subprocess.check_output([*adb, "devices", "-l"], text=True, timeout=10))
    if not serial:
        raise SystemExit("没有跑，未连接已授权的 Mate X3（ALT-AL00）")
    adb = [*adb, "-s", serial]
    subprocess.run([*adb, "shell", f"mkdir {REMOTE}"], check=True, timeout=10)
    names = " ".join(PROGRAMS)
    try:
        subprocess.run([*adb, "push", *(out / name for name in PROGRAMS + FIXTURES), REMOTE], check=True, timeout=30)
        tests = " && ".join(f"./{name}" for name in PROGRAMS)
        subprocess.run([*adb, "shell", f"cd {REMOTE} && chmod 700 {names} && {tests}"], check=True, timeout=210)
        score_cases(adb, out)
    finally:
        subprocess.run([*adb, "shell", f"cd {REMOTE} && rm -f {names} {' '.join(FIXTURES)} && "
                        f"rm -rf work scores-test && cd .. && rmdir {REMOTE}"],
                       check=True, timeout=10)


def score_cases(adb, out):
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        before = Path(tmp) / "scores-test"
        shutil.copytree(out / "scores-test", before)
        score_check.fixtures(before)
        subprocess.run([*adb, "push", before, REMOTE], check=True, timeout=30)
        subprocess.run([*adb, "shell", f"cd {REMOTE}/scores-test && sh run.sh"], check=True, timeout=60)
        after = Path(tmp) / "readback"
        subprocess.run([*adb, "pull", f"{REMOTE}/scores-test", after], check=True, timeout=30)
        score_check.verify(before, after)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
