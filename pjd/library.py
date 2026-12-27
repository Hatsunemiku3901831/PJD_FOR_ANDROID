"""K5 库验收。可单独运行收包、方案、次序、同号、应用任一分片。"""

import argparse
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from xml.etree.ElementTree import ParseError

from pjd import config, library_check, modkit
from pjd.toolchain import wsl_command

LABELS = {"intake": "收包", "plans": "方案", "order": "次序", "songs": "同号", "apply": "应用",
          "ordinary": "普通文件", "tables": "歌曲表", "text": "文字表"}

# 每片包含对应的新增固定用例和需要重验的原有用例。
SHARDS = {
    "intake": {
        *modkit.LIBRARY["intake"],
        "AndroidSpaceTests/fullDuringImport", "DeviceLibraryTests/insufficientSpace",
        "DeviceLibraryTests/mixedArchive", "DeviceLibraryTests/partialImport", "DeviceLibraryTests/keepsDLLPack",
        "DeviceLibraryTests/emptyPacksAreRejected", "DeviceLibraryTests/cancelBetweenSongs",
        "DeviceLibraryTests/failedStoreRollsBack", "DeviceLibraryTests/importsCostumePack",
        "DeviceScenesTests/importsBareEffect", "DeviceScenesTests/rejectsUnusedBareEffect",
        "DeviceScenesTests/emptyItemTableKeepsResources", "DeviceSongFieldsTests/rejectsSongWithoutPlayableCharts",
    },
    "plans": {
        *modkit.LIBRARY["plans"],
        "DeviceLibraryTests/deletedSlotsStayReserved", "DeviceLibraryTests/interruptedImportStillLists",
        "DeviceLibraryTests/missingScenePartStillLists", "DeviceScenesTests/deleteRemovesScenes",
    },
    "order": {
        *modkit.LIBRARY["order"],
        "DeviceLibraryTests/storeOrder", "DeviceLibraryTests/resourceOrder", "DeviceLibraryTests/costumesInUse",
        "DeviceLibraryTests/setOrderTakesEveryResourcePack", "DevicePackFilesTests/fileOrder",
    },
    "songs": {
        *modkit.LIBRARY["songs"],
        "DeviceLibraryTests/duplicateAcrossPacks", "DeviceLibraryTests/updateReplacesSong",
        "DeviceLibraryTests/updateReplacesParts", "AndroidIdentityTests/batchFinalSlots",
    },
    "apply": {
        *modkit.LIBRARY["apply"],
        "DeviceLibraryTests/applyEnabledSongs", "DeviceLibraryTests/failedComposeKeepsLayer",
        "DeviceLibraryTests/failedOverlayRollsBack", "DeviceLibraryTests/rebuildsOnlyChangedLayers",
        "DeviceLibraryTests/cancelDuringCostumes", "DeviceLibraryTests/songsAndCostumes",
        "DeviceScenesTests/cancelBetweenAssets", "DeviceScenesTests/brokenMotionKeepsSong",
        "AndroidStillTests/stillAndMovieHaveSameIdentity", "DeviceChartsTests/loadsRelaxedPack",
    },
}


def shard(cfg, runner, name):
    start = time.monotonic()
    cases = (SHARDS | modkit.UPDATE)[name]
    label = LABELS[name]
    folder = None
    if name == "apply":
        folder = cfg.logs / "library" / f"results-{time.time_ns()}"
        folder.mkdir(parents=True)
    report = cfg.build / "modkit/library" / f"{name}.xml"
    report.parent.mkdir(parents=True, exist_ok=True)
    report.unlink(missing_ok=True)
    match = r"^PJDModKitTests\.(?:" + "|".join(map(re.escape, sorted(cases))) + r")\("
    # 直接运行编好的 Swift Testing 程序，各片不争 SwiftPM 的目录锁。
    env = ("env", "PJD_LIBRARY_RESULTS=" + folder.relative_to(cfg.root).as_posix()) if folder else ()
    command = wsl_command(cfg.tools, "timeout", "-k", "1s", "59s", *env, runner,
                          "--testing-library", "swift-testing", "--filter", match,
                          "--xunit-output", report.relative_to(cfg.root).as_posix())
    try:
        subprocess.run(command, cwd=cfg.root, check=True, timeout=60, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as error:
        if error.stdout:
            print(error.stdout.decode("utf-8", "replace"))
        if isinstance(error, subprocess.TimeoutExpired) or error.returncode == 124:
            raise ValueError(f"{label}分片触发 60 秒时限") from error
        raise ValueError(f"{label}用例失败，退出码 {error.returncode}") from error
    count = modkit.check_report(report, len(cases), required=cases)
    if folder:
        library_check.fixtures(folder)
    elapsed = time.monotonic() - start
    if elapsed > 60:
        raise ValueError(f"{label}分片触发 60 秒时限")
    return f"{label}通过 {count} 项，耗时 {elapsed:.1f} 秒"


def run(cfg, selected=None):
    library_check.fixed_cases()
    run_shards(cfg, SHARDS, selected)


def run_shards(cfg, groups, selected=None):
    targets = (selected,) if selected else tuple(groups)
    # 保留 DEBUG 的自制底和中断用例。优化后六种排列的 48 次实际应用能在同一片内跑完。
    args = ("--build-tests", "--jobs", "6", "-Xswiftc", "-O")
    modkit.swift(cfg, "build", *args, library=True)
    folder = modkit.swift(cfg, "build", *args, "--show-bin-path", library=True, capture=True)
    runner = f"{folder}/PJDModKitTests-test-runner"
    failures = []
    with ThreadPoolExecutor(max_workers=len(targets)) as pool:
        jobs = [pool.submit(shard, cfg, runner, name) for name in targets]
        for job in jobs:
            try:
                print(job.result(), flush=True)
            except (OSError, ValueError, ParseError) as error:
                failures.append(str(error))
    if failures:
        raise ValueError("\n".join(failures))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("shard", nargs="?", choices=SHARDS)
    args = parser.parse_args()
    run(config.load(), args.shard)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    try:
        main()
    except (OSError, ValueError, ParseError, subprocess.SubprocessError) as error:
        raise SystemExit(str(error))
