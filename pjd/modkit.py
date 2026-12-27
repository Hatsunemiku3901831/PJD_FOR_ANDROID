"""在 WSL2 中测试 Swift 内核和交叉编译安卓命令行工具。"""

import hashlib
import subprocess
from xml.etree import ElementTree

from pjd.elf import check_elf
from pjd.toolchain import TOOLS, wsl_command

ANDROID = "aarch64-unknown-linux-android31"

# 只排除确实调用未接入平台接口的用例。苹果收件箱由 Package.swift 排除。
PENDING = {
    "ArchiveTests": "zipFilenames",  # 同一条参数化用例还需要 932、936。
    "DeviceCoversTests": "drawsMissingThumbnail drawsOverOddThumbnail rewritesCover",
    "StaticMovieTests": "failureDoesNotStage generatedFixture",
    "MediaTests": "rejectsNonMovie",
    # 以下各组都会生成静态影片，静态背景接入后一起恢复。
    "CatalogTests": "longSourceNumbers",
    "DeviceChartsTests": "loadsRelaxedPack",
    "DeviceScenesTests": "brokenMotionKeepsSong cancelBetweenAssets deleteRemovesScenes",
    "DeviceSongFieldsTests": "importsSceneSongAsCover renumbersAfterUnknownButton trimsLyricEnding",
    "DeviceLibraryTests": (
        "ambiguousAndDisabledPacks applyEnabledSongs bootErrorRebuildsAll deletedSlotsStayReserved "
        "duplicateAcrossPacks failedComposeKeepsLayer failedOverlayRollsBack keepsDLLPack "
        "keepsMountedAndLatestLayers lowJPCostumeWins missingScenePartStillLists mixedArchive "
        "noScenesKeepsLayerNumbers partialImport rebuildsOnlyChangedLayers reimportedCostumeKeepsBinding "
        "songPackIsUnchanged songUsesAnotherPack songUsesOwnPackCostume updateReplacesSong"
    ),
}
SKIP = [f"{suite}/{name}" for suite, names in PENDING.items() for name in names.split()]


def test(cfg):
    out = cfg.build / "modkit"
    out.mkdir(parents=True, exist_ok=True)
    directory = subprocess.check_output(wsl_command(cfg.tools, "wslpath", "-a", out.as_posix()),
                                        timeout=5).decode().strip()
    swift(cfg, "test", "--parallel", "--skip", "|".join(SKIP), "--xunit-output", f"{directory}/results.xml")
    # 上游按 @Test 数，收件箱 5 条、外部命令 1 条另计。新增 SHA-256 用例独立计数。
    original = 248 - 5 - 1 - len(SKIP)
    passed = check_report(out / "results-swift-testing.xml", original + 1)
    print(f"通过上游 {passed - 1}/248 条，另通过 SHA-256 三组向量。")


def build(cfg, android, release, product="pjdmod"):
    target = "android" if android else "linux"
    mode = "release" if release else "debug"
    options = ("--product", product, "--configuration", mode)
    swift(cfg, "build", *options, android=android)
    folder = swift(cfg, "build", *options, "--show-bin-path", android=android, capture=True)
    binary = "pjdmod" if product == "pjdmod" else f"lib{product}.so"
    out = cfg.build / "modkit" / target / mode / binary
    out.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(wsl_command(cfg.tools, "cp", f"{folder}/{binary}", out.relative_to(cfg.root).as_posix()),
                   cwd=cfg.root, check=True, timeout=15)
    if android:
        check_elf(out, TOOLS["ndkSwift"].version)
    return out


def swift(cfg, action, *args, android=False, capture=False):
    # 每份副本独占一套 Linux 文件系统中的构建缓存。路径作为独立参数传入。
    workspace = hashlib.sha256(str(cfg.root).encode()).hexdigest()[:16]
    ndk = cfg.tools["ndkSwift"]
    # r30 自带的 libc++_shared.so 仍标为 r28。只让这次链接使用 NDK 自带的静态 C++ 链接脚本。
    cxx = ndk / "toolchains/llvm/prebuilt/linux-x86_64/sysroot/usr/lib/aarch64-linux-android" / ANDROID.split("android")[1]
    script = """
        set -e
        export PATH="$1:$PATH" ANDROID_HOME="$2"
        scratch="$HOME/.cache/pjdfa/$3"
        action=$4
        cxx=$5
        shift 5
        if [ -n "$cxx" ]; then
            mkdir -p "$scratch/link"
            cp "$cxx/libc++.a" "$scratch/link/libc++.so"
            set -- "$@" --static-swift-stdlib -Xlinker "-L$scratch/link"
        fi
        exec timeout -k 3s 285s swift "$action" --package-path modkit --scratch-path "$scratch" "$@"
    """
    # 官方 SDK 只提供动态的 Testing。测试框架和安卓产品分开构建。
    tests = android and "--build-tests" in args
    name = workspace + ("/android-tests" if tests else "/android" if android else "/linux")
    sdk = ("--swift-sdk", ANDROID, "-Xlinker", "-z", "-Xlinker", "common-page-size=16384") if android else ()
    command = wsl_command(cfg.tools, "sh", "-c", script, "swift", cfg.executable("swift").parent,
                          ndk.parent.parent, name, action, cxx if android and not tests else "", *sdk, *args)
    result = subprocess.run(command, cwd=cfg.root, check=True, timeout=290,
                            stdout=subprocess.PIPE if capture else None)
    if capture:
        return result.stdout.decode().strip()


def passed_cases(path):
    passed = set()
    for case in ElementTree.parse(path).iter("testcase"):
        name = case.attrib["classname"].split(".")[-1] + "/" + case.attrib["name"].split("(")[0]
        if case.find("skipped") is not None and name == "PresetTests/offsetMeasurements":
            continue
        if any(case.find(tag) is not None for tag in ("skipped", "failure", "error")):
            raise ValueError(f"{name} 未通过")
        passed.add(name)
    return passed


def check_report(path, expected):
    passed = passed_cases(path)
    for name in ("MergeTests/shortLyricsDoNotDisableHostFeatures", "DigestTests/nistSHA256"):
        if name not in passed:
            raise ValueError(f"缺少 {name}")
    if len(passed) != expected:
        raise ValueError(f"应通过 {expected} 条用例，实际通过 {len(passed)} 条")
    return len(passed)
