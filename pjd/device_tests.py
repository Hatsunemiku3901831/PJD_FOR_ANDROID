"""把在电脑通过的 Swift 用例交给官方 Swift Testing 安卓运行器复测。"""

import subprocess
import sys

from pjd import config, device, modkit
from pjd.elf import check_elf
from pjd.toolchain import TOOLS, wsl_command

RUNNER = "PJDModKitTests-test-runner"
REPO_TEST = "MergeTests/shortLyricsDoNotDisableHostFeatures"


def prepare(cfg):
    out = cfg.build / "S2/tests"
    out.mkdir(parents=True, exist_ok=True)
    modkit.swift(cfg, "build", "--build-tests", android=True)
    products = modkit.swift(cfg, "build", "--build-tests", "--show-bin-path", android=True, capture=True)
    # 测试运行器依赖 SDK 的动态 Testing。它和依赖库只在 shell 下运行，不进试验 APK。
    script = """
        set -e
        out="$1"
        products="$2"
        ndk="$3/toolchains/llvm/prebuilt/linux-x86_64"
        sdk="$HOME/.swiftpm/swift-sdks/swift-$4-RELEASE_android.artifactbundle/swift-android/swift-resources/usr/lib/swift-aarch64/android"
        cp "$products/PJDModKitTests-test-runner" "$products/PJDModKitTests.so" "$out/"
        cp "$sdk"/libswift*.so "$sdk"/lib{BlocksRuntime,dispatch,Testing,XCTest,Foundation,FoundationEssentials,FoundationInternationalization,_FoundationICU,_TestingInterop,_Testing_Foundation}.so "$out/"
        cp "$ndk/sysroot/usr/lib/aarch64-linux-android/libc++_shared.so" "$out/"
    """
    subprocess.run(wsl_command(cfg.tools, "bash", "-c", script, "tests", out.relative_to(cfg.root).as_posix(),
                               products, cfg.tools["ndkSwift"], TOOLS["swift"].version),
                   cwd=cfg.root, check=True, timeout=45)
    check_elf(out / RUNNER, TOOLS["ndkSwift"].version)
    check_elf(out / "PJDModKitTests.so", TOOLS["ndkSwift"].version)
    log = cfg.logs / "S2"
    log.mkdir(parents=True, exist_ok=True)
    with (log / "testing-runtime.log").open("w", encoding="utf-8") as report:
        for library in sorted(out.glob("lib*.so")):
            try:
                check_elf(library, TOOLS["ndkSwift"].version)
                print(library.name, "通过", file=report)
            except ValueError as error:
                print("官方测试框架依赖不符合产品打包要求", error, file=report)
    print(f"测试框架只用于手机独立用例，逐库检查记录见 {log / 'testing-runtime.log'}")


def run(cfg, adb):
    logs = cfg.logs / "S2"
    files = cfg.build / "S2/tests"
    host = cfg.build / "modkit/results-swift-testing.xml"
    expected = modkit.passed_cases(host) - {REPO_TEST}
    with device.device_files(adb, device.REMOTE + "/tests", list(files.iterdir())) as remote:
        subprocess.run([*adb, "shell", f"cd {remote} && chmod 700 {RUNNER} && mkdir tmp"], check=True, timeout=10)
        args = ["env", f"LD_LIBRARY_PATH={remote}", f"TMPDIR={remote}/tmp", f"HOME={remote}", f"./{RUNNER}",
                "--testing-library", "swift-testing", "--skip", "|".join([*modkit.SKIP, REPO_TEST]),
                "--xunit-output", f"{remote}/android.xml"]
        result = device.run_cli(adb, remote, args)
        (logs / "android-testing.log").write_bytes(result.stdout + result.stderr)
        xml = logs / "android.xml"
        subprocess.run([*adb, "pull", f"{remote}/android.xml", xml], check=True, timeout=15)
        result.check_returncode()
        actual = modkit.passed_cases(xml)
        if actual != expected:
            raise ValueError(f"安卓用例与电脑不符，缺 {sorted(expected - actual)}，多 {sorted(actual - expected)}")
        print(f"手机通过 {len(actual)} 条，逐项匹配电脑结果，另跳过 {REPO_TEST}")


if __name__ == "__main__":
    cfg = config.load()
    if sys.argv[1:] == ["prepare"]:
        prepare(cfg)
    elif sys.argv[1:] == ["run"]:
        adb = device.test_phone(cfg)
        device.await_cool(adb)
        with device.device_files(adb, device.REMOTE, []):
            run(cfg, adb)
    else:
        raise SystemExit("python -B -m pjd.device_tests prepare|run")
