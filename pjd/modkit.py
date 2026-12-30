"""在 WSL2 中测试 Swift 内核和交叉编译安卓命令行工具。"""

import hashlib
import subprocess
import sys
from pathlib import Path
from xml.etree import ElementTree

from pjd import manifest
from pjd.elf import check_elf
from pjd.toolchain import TOOLS, wsl_command

ANDROID = "aarch64-unknown-linux-android31"

# 取自 PJDIOS 的 248 条 @Test，去掉收件箱 5 条、苹果编解码 3 条、外部 Python 探针 1 条。
PORTABLE = Path(__file__).resolve().parents[1] / "tests/modkit-portable.txt"
REPO_TEST = "MergeTests/shortLyricsDoNotDisableHostFeatures"
IDENTITIES = {
    "AndroidIdentityTests/rawNames", "AndroidIdentityTests/unnamedFolders", "AndroidIdentityTests/configBoundaries",
    "AndroidIdentityTests/endToEnd", "AndroidIdentityTests/exactAuthorAndOriginal",
    "AndroidIdentityTests/mixedNumbers", "AndroidIdentityTests/ledgerAlone",
    "AndroidIdentityTests/reassignedScore", "AndroidIdentityTests/overflowWaits",
    "AndroidIdentityTests/assignmentRoutes", "AndroidIdentityTests/deferredScene",
    "AndroidNumberTests/reclaimPriority", "AndroidNumberTests/invalidOriginals",
    "AndroidNumberTests/reservedAndOverflow", "AndroidNumberTests/ageAfterReassignment",
    "AndroidNumberTests/costumePools", "AndroidNumberLedgerTests/invalidRecords",
    "AndroidNumberLedgerTests/damagedFileSurvives", "AndroidNumberLedgerTests/legacyAndRollback",
    "AndroidIdentityTests/batchFinalSlots", "AndroidIdentityTests/batchRetainsNotice",
    "AndroidNumberTests/implicitPackOrder", "AndroidNumberTests/implicitPackMismatch",
    "AndroidNumberTests/legacySingleIDs",
    "AndroidEdenImportTests/fixedIDsReachRoster", "AndroidEdenImportTests/presetStillNeedsProof",
}

# K5 新增的检查。按先行期望表分片，完整 modkit 门也逐项核对。
LIBRARY = {
    "intake": {
        "AndroidInboxTests/formatParity", "AndroidInboxTests/filenamePages", "AndroidInboxTests/configCase",
        "AndroidInboxTests/omittedBelongsToNearestPack",
        "AndroidSceneRootTests/motionAndField", "AndroidSceneRootTests/stageAndModels",
        "AndroidSceneRootTests/animationAndSheets",
        "AndroidInboxTests/omittedFiles", "AndroidInboxTests/nestedConfigs",
        "AndroidInboxTests/emptyReports", "AndroidInboxTests/rootNames",
        "AndroidInboxTests/cliRoots", "AndroidInboxTests/cliRejectsOldPack",
        "AndroidInboxTests/noticeOrMissingConfig", "AndroidInboxTests/originAndPreview",
        "AndroidInboxTests/rejectsBadHeaders", "AndroidInboxTests/outsideSentinel",
        "AndroidIntakeTests/packedCapacity", "AndroidIntakeTests/abortKeepsPrevious",
        "AndroidIntakeTests/nestedReports", "AndroidOriginalTests/keepsUnknownAndSkipsNested",
        "AndroidOriginalTests/streamingAndCancellation", "AndroidOriginalTests/moviesAndSpace",
        "AndroidRootTests/includeItems", "AndroidRootTests/languageViews",
        "AndroidPartTests/r06OtherMergesTablesInRootOrder", "AndroidPartTests/firstValidCostumeAndAccessoryWin",
        "AndroidPartTests/invalidPartRowsYieldToLaterRegistrations",
        "AndroidPartTests/independentModelTablesKeepTheirOwnMeshAndTextureRows",
        "AndroidPartTests/badKeysDoNotDiscardOtherRowsOfTheSameTable",
        "DeviceScenesTests/emptyHandTableAloneIsInactive", "DeviceScenesTests/handItemTablesKeepEachIndependentName",
    },
    "plans": {
        "AndroidIntakeTests/disabledUpdate", "AndroidIntakeTests/fullReplacement",
        "AndroidPlanTests/copyRenameSwitch", "AndroidPlanTests/newPack",
        "AndroidPlanTests/deletePlan", "AndroidPlanTests/replaceForAll", "AndroidPlanTests/deleteAndReturn",
        "AndroidPlanTests/legacyAndMissing", "AndroidPlanTests/rejectInvalid", "AndroidPlanTests/commands",
    },
    "order": {
        "AndroidRootTests/rootPriority", "AndroidApplicationTests/effectiveOrder", "AndroidPlanTests/mixedOrder",
        "AndroidWinnerTests/orderABC", "AndroidWinnerTests/orderACB", "AndroidWinnerTests/orderBAC",
        "AndroidWinnerTests/orderBCA", "AndroidWinnerTests/orderCAB", "AndroidWinnerTests/orderCBA",
    },
    "songs": {
        "AndroidRootTests/songFirstValid", "AndroidRootTests/songRegistrations", "AndroidIntakeTests/twoVersionsInOneSource",
        "AndroidWinnerTests/wholeSong", "AndroidWinnerTests/identicalCharts",
        "AndroidWinnerTests/rejectsLetThrough", "AndroidWinnerTests/edenTie",
    },
    "apply": {
        "AndroidSceneRegistrationTests/absentSecondRoot", "AndroidSceneRegistrationTests/absentSingleRoot",
        "AndroidSceneRegistrationTests/firstRealMember", "AndroidSceneRegistrationTests/secondRootSlot",
        "AndroidSceneRegistrationTests/singleTableSlot", "AndroidSceneRegistrationTests/wholeGroupSlots",
        "AndroidSceneRegistrationTests/occupiedSlot",
        "AndroidResultTests/first65", "AndroidResultTests/mapOrder", "AndroidResultTests/relativeTargets",
        "AndroidResultTests/conflictingOwners", "AndroidResultTests/uncopiedLargeFile",
        "AndroidResultTests/resultMetadata", "AndroidResultTests/emptySelection",
        "AndroidResultTests/invalidPaths", "AndroidResultTests/duplicateTable",
        "AndroidVideoTests/coversMovies", "AndroidVideoTests/sharedMovie",
        "AndroidVideoTests/checkedOriginals", "AndroidVideoTests/standalone",
        "AndroidApplicationTests/application65", "AndroidApplicationTests/emptyPlan",
        "AndroidApplicationTests/differentBase", "AndroidApplicationTests/abortedWrite",
        "AndroidApplicationTests/roundTrip", "AndroidRegistrationTests/onlyRegistration",
        "AndroidApplicationTests/disabledMissingInput", "DeviceCostumesTests/conflictingGeneratedArchives",
        "AndroidCacheTests/kernelAndInput", "AndroidCacheTests/shortOriginal",
        "AndroidIntakeTests/deferredConversion", "AndroidPartTests/previewOnlyReadsRowsAndLeavesFilesAndNumbersUntouched",
        "AndroidPartTests/disabledResourceScanProducesAnEmptyListAndCanCancel",
        "DeviceScenesTests/recognizedFilesAndUnknownFilesAreReportedSeparately",
    },
}
UPDATE = {
    "ordinary": {
        "AndroidUpdateTests/otherAndPlain", "AndroidUpdateTests/media",
        "AndroidUpdateTests/movieAlternatives",
        "AndroidUpdateTests/replayLedger", "AndroidUpdateTests/replayRepair",
        "AndroidUpdateTests/nestedAndBatch", "DeviceLibraryTests/updatePreservesPartsWithoutTable",
    },
    "tables": {
        "AndroidUpdateTests/full", "AndroidUpdateTests/references",
        "AndroidUpdateTests/repeatedBatch", "AndroidUpdateTests/replayEnabled", "AndroidUpdateTests/replayLate",
        "AndroidUpdateTests/replayMixed", "AndroidUpdateTests/replayOrder", "AndroidUpdateTests/replayRejected",
        "AndroidUpdateTests/replaceAndReselect", "AndroidUpdateTests/shadow",
    },
    "text": {
        "AndroidUpdateTests/rerankAndAppend",
        "AndroidUpdateTests/sharedLanguageRoot",
        "AndroidUpdateTests/replayHidden", "AndroidUpdateTests/replayMetadata",
        "AndroidUpdateTests/emptyAndMissing", "AndroidUpdateTests/textAndBackups",
    },
}
SONGS = {
    "AndroidSongTests/" + name for name in (
        "names", "field", "motions", "plugins", "lines", "required", "date", "format",
        "separate", "bad", "absent", "audio", "common", "normal", "length", "edition",
        "accepted", "broken", "header", "timing", "negative", "reverse", "visual",
        "button", "five", "limit", "updatedTable",
    )
}
VOICES = {
    "media": {"AndroidVoiceTests/" + name for name in (
        "above", "below", "waiting", "official", "invalidCover", "media", "baseChange", "alternates", "updatedAudio",
        "rootOrder", "rootDependency", "officialBgm", "coverLyrics", "removedAudio",
        "oldSelection", "oldBase", "oldRestore", "independentTrack",
    )},
    "lyrics": {"AndroidLyricTests/" + name for name in (
        "lengths", "malformed", "empty", "clear", "zeroText", "tail", "middle", "merge", "overflow",
    )},
}
SCENE_CASES = {
    *{"AndroidSceneRetentionTests/" + case for case in ("retainMixed", "retainSplit", "retainWhole", "retainFull")},
    *{"AndroidSceneSharingTests/" + case for case in ("own", "ownSeparated", "ownLong", "boundary", "shared",
                                                     "localFirst", "officialFirst", "collision", "reuse",
                                                     "mixSource", "borrowLimit", "borrowItem")},
    *{"AndroidSceneTests/" + case for case in ("commands", "templates", "movies", "levels", "plain",
                                               "required", "unsupported", "optional", "complete", "fourDigits",
                                               "brokenMesh", "brokenLayer", "stageReferences", "bareFiles", "handMesh")},
    *{"AndroidMotionTests/" + case for case in ("faults", "missingHeads", "shortOne", "shortTwo",
                                               "shortWhole", "positions", "badPublic")},
    "AndroidSceneLyricTests/sceneLyrics", "AndroidSceneLyricTests/rewriteScene",
    *{"AndroidSceneLyricTests/" + case for case in ("audioRootScene", "priorStage", "difficultyRewrite",
                                                   "difficultyCover", "plainSlash", "droppedStage",
                                                   "shiftedStage", "templateNoBase", "rewriteNoBase",
                                                   "fieldRewrite", "fieldCover", "fieldClash", "fieldOverCover",
                                                   "droppedMissing", "splitList", "rootSlots", "publicStage")},
    "AndroidSceneLimitsTests/brokenLimit",
    "AndroidSceneRangeTests/setRange", "AndroidSceneLimitsTests/adjustable", "AndroidSceneLimitsTests/invalid",
}
ART = {"AndroidCoverTests/" + name for name in ("fullLogo", "rejectBounds", "combinations", "readFailure",
                                                  "splitNames", "independent", "thumbnailCapacity", "thumbnailLifecycle",
                                                  "spriteLimit", "bc5")} | {"ThumbnailSetTests/pages"}
FONTS = {"AndroidFontTests/priority", "AndroidFontTests/emptyAndOverflow", "AndroidFontTests/hostGlyphs"}
MODULES = {
    "costumes": {"AndroidCostumeTests/" + case for case in ("own", "unique", "several", "official", "missing",
                                                             "numbers", "names", "mixed", "collision", "skin", "disabled")},
    "resources": {"AndroidResourceTests/" + case for case in ("sound", "parameters", "archives", "atlas", "managed",
                                                               "music", "absent", "limits", "songOwned", "order")},
}
MOVIES = {
    "AndroidMovieTests/" + name for name in (
        "mp4Tracks", "unsafeMP4", "unsafeUSM", "timestamps", "ownFirst", "borrow", "absent", "stock",
        "fallback", "limits", "size", "advice", "descriptions", "descriptionLimits", "oldMovies", "longClock",
    )
}
EXTRA = {
    "GameImportTests/vectors", "GameImportTests/wholePackages",
    "AndroidManagerTests/list", "AndroidManagerTests/reapply", "AndroidManagerTests/editing",
    *{"AndroidCoreTests/" + case for case in ("mini", "similar", "badPins", "toggle", "remove", "official")},
    *ART, *FONTS, "AndroidArtSamplesTests/covers",
    *MOVIES,
    *{"AndroidSceneCacheTests/" + case for case in ("catalog", "handItemNames", "shiftedNumbers", "privateOrigin",
                                                   "reserveNames", "damagedHead", "registeredWord", "unmarkedLibrary",
                                                   "partialMotion", "faceMotion", "unlistedMember")},
    *set.union(*MODULES.values()), "AndroidModuleSamplesTests/sample",
    *set.union(*VOICES.values()), "AndroidVoiceSamplesTests/realCover", "AndroidVoiceSamplesTests/timelines",
    *SCENE_CASES, "AndroidSceneSamplesTests/convert",
    *SONGS, "AndroidSongSamplesTests/inspectSources",
    *set.union(*UPDATE.values()),
    *set.union(*LIBRARY.values()), *IDENTITIES, "AndroidEdenTests/sourceIdentity",
    "DigestTests/nistSHA256", "DigestTests/fragmentedSHA256",
    "AndroidCodePageTests/cp932", "AndroidCodePageTests/gbk",
    "AndroidArchiveTests/unicodePaths", "AndroidArchiveTests/utf8Flag", "AndroidArchiveTests/bzip2",
    "AndroidStillTests/stillAndMovieHaveSameIdentity", "AndroidStillTests/rejectsInvalidRequirements",
    "AndroidStillTests/scalesDownWithBlackBorders",
    "AndroidPlatformTests/fixedTables", "AndroidPlatformTests/thumbnailCoverage",
    "AndroidBaseTests/sharedThumbnailLayer", "AndroidBaseTests/privateMemberBeforePublish", "AndroidBaseTests/rgbaSheetBounds",
    "AndroidBaseTests/rejectBeforePublishing", "AndroidBaseTests/correctBeforeWidening",
    "AndroidRomImageTests/directoriesAndRanges", "AndroidRomImageTests/corruptIndexNamesFile",
    "AndroidRomImageTests/selectedManifest", "DeviceBaseTests/japaneseParent",
    "AndroidFactsTests/officialNumbersAndInstalledScenes", "AndroidFactsTests/readsOnlyTheDirectory",
    "AndroidKitTests/canonicalResponses", "AndroidKitTests/callbackLifetime",
    "AndroidKitTests/archiveCancellation", "AndroidKitTests/stagedImport",
    "AndroidKitTests/cancelBeforePublish", "AndroidKitTests/chunkCancellation",
    "AndroidKitTests/fixtureBoundaries", "AndroidKitTests/cancelApply",
    "AndroidWorkFixtureTests/exportsWorkFixture", "AndroidKitTests/waitAtImportStage",
    "DeviceMovieTests/cancelMovieWrites", "DeviceMovieTests/cancelMovieParsing",
    "DeviceMovieTests/cancelMovieBackground", "AndroidSpaceTests/fullDuringImport",
}


def test(cfg, *, ids=False):
    subprocess.run([sys.executable, "-B", "tools/make_codepages.py", "--check"], cwd=cfg.root, timeout=8, check=True)
    out = cfg.build / "modkit"
    out.mkdir(parents=True, exist_ok=True)
    directory = subprocess.check_output(wsl_command(cfg.tools, "wslpath", "-a", out.as_posix()),
                                        timeout=10).decode().strip()
    if not ids:
        subprocess.run(wsl_command(cfg.tools, "python3", "-B", "modkit/Tests/Fixtures/game/make.py", f"{directory}/game"),
                       cwd=cfg.root, timeout=15, check=True)
    label = "ids" if ids else "results"
    options = ("--filter", "Android(Identity|Number.*|EdenImport)Tests") if ids else ()
    swift(cfg, "test", "--parallel", *options, "--xunit-output", f"{directory}/{label}.xml", ids=ids)
    report = out / f"{label}-swift-testing.xml"
    if ids:
        check_report(report, len(IDENTITIES), required=IDENTITIES)
        print(f"通过身份、发号和登记用例 {len(IDENTITIES)} 条")
    else:
        check_portable(report, android=False)


def check_portable(path, *, android):
    baseline = set(PORTABLE.read_text("utf-8").splitlines())
    if android:
        baseline.remove(REPO_TEST)
    required = 238 if android else 239
    if len(baseline) != required:
        raise ValueError(f"上游用例清单应有 {required} 条，实际 {len(baseline)} 条")
    check_report(path, required + len(EXTRA), required=baseline | EXTRA)
    print(f"上游逐项通过 {required}/248 条，另外通过 {len(EXTRA)} 条")


def kernel_digest(cfg):
    """只收内核源码和会改变底的版本事实。镜像由 Swift 按实际选择的清单行另算。"""
    root = cfg.root / "modkit"
    files = [root / "Package.swift", cfg.profile / "game.tsv", cfg.profile / "modkit.json"]
    for sub in ("Sources", "Vendor", "include"):
        files.extend(p for p in (root / sub).rglob("*") if p.is_file())
    sha = hashlib.sha256()
    for path in sorted(files, key=lambda p: p.relative_to(cfg.root).as_posix()):
        sha.update(path.relative_to(cfg.root).as_posix().encode() + b"\0")
        sha.update(bytes.fromhex(manifest.digest(path)))
    return sha.hexdigest()


def build(cfg, android, release, product="pjdmod"):
    target = "android" if android else "linux"
    mode = "release" if release else "debug"
    options = ("--product", product, "--configuration", mode)
    if product == "PJDKit":
        version = kernel_digest(cfg)
        exports = cfg.root / "modkit/include/pjd_kit.map"
        script = subprocess.check_output(wsl_command(cfg.tools, "wslpath", "-a", exports.as_posix()),
                                         timeout=10, encoding="utf-8").strip()
        options += ("-Xcc", f"-DPJD_KIT_VERSION={version}", "-Xlinker", f"--version-script={script}")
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


def swift(cfg, action, *args, android=False, capture=False, fixture=None, eden=None, ids=False, library=False,
          songs=False, scenes=False):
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
        if [ -n "$6" ]; then export PJD_WORK_FIXTURE_OUT="$6"; fi
        if [ -n "$7" ]; then export PJD_EDEN_CASE="$7"; fi
        shift 7
        if [ -n "$cxx" ]; then
            mkdir -p "$scratch/link"
            cp "$cxx/libc++.a" "$scratch/link/libc++.so"
            set -- "$@" --static-swift-stdlib -Xlinker "-L$scratch/link"
        fi
        exec timeout -k 3s 285s swift "$action" --package-path modkit --scratch-path "$scratch" "$@"
    """
    # 官方 SDK 只提供动态的 Testing。测试框架和安卓产品分开构建。
    tests = android and "--build-tests" in args
    # 真实镜像门编译优化版，电脑单测编译调试版。分开目录，两个门可同时工作。
    linux = "/linux-release" if "release" in args else "/linux"
    name = workspace + ("/android-tests" if tests else "/android" if android else linux)
    if eden:
        name += "-eden"
    if ids:
        name += "-ids"
    if library:
        name += "-library"
    if songs:
        name += "-songs"
    if scenes:
        name += "-scenes"
    if "PJDKit" in args:
        name += "-kit" + ("-release" if android and "release" in args else "")
    sdk = ("--swift-sdk", ANDROID, "-Xlinker", "-z", "-Xlinker", "common-page-size=16384") if android else ()
    # Swift 6.4.4 以 DeviceCostumes 开始编译分片时误报 JSON 循环引用。固定调试分片。
    if "release" not in args:
        sdk += ("-Xswiftc", "-driver-batch-count", "-Xswiftc", "3" if "-O" in args else "1")
    command = wsl_command(cfg.tools, "sh", "-c", script, "swift", cfg.executable("swift").parent,
                          ndk.parent.parent, name, action, cxx if android and not tests else "", fixture or "", eden or "",
                          *sdk, *args)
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


def check_report(path, expected, required=(REPO_TEST, "DigestTests/nistSHA256")):
    passed = passed_cases(path)
    if missing := set(required) - passed:
        raise ValueError(f"缺少必过用例 {sorted(missing)}")
    if len(passed) != expected:
        raise ValueError(f"应通过 {expected} 条用例，实际通过 {len(passed)} 条")
    return len(passed)
