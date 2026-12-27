"""独立编译、测试并核验安卓调试包。构建时不读取任何用户游戏文件。"""

import filecmp
import hashlib
import os
import shutil
import subprocess
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

from pjd import config, runtime
from pjd.elf import check_elf
from pjd.toolchain import TOOLS

PACKAGE = "dev.pjdfa.game"
ABI = "arm64-v8a"
NDK = TOOLS["ndkRuntime"].version
WORK_LIBRARIES = {"libPJDKit.so", "libpjdfjni.so"}


def run(args):
    return build(config.load(require_inputs=False))


def build(cfg):
    output = cfg.build / "android"
    assets = runtime.app_assets(cfg.profile)
    prepare(cfg, output, assets)
    gradle(cfg)
    apk = output / "app/outputs/apk/debug/app-debug.apk"
    inspect_apk(cfg, apk, assets)
    print(f"调试包通过核验 {apk}，{apk.stat().st_size} 字节")
    return apk


def prepare(cfg, output, assets):
    from pjd import kit_android

    host = runtime.build_host(cfg, cfg.profile, output / "host", adrenotools=True)
    # 随上游一起核对可选的小库。当前走系统驱动，只打包运行层。
    for library in sorted(host.parent.glob("*.so")):
        if library != host:
            check_elf(library, NDK)
            print(f"附带库 {library.name} 通过 NDK 和 16 KiB 检查")
    jni = output / "jniLibs" / ABI
    copy_changed(host, jni / host.name)
    kit_android.prepare(cfg, jni)
    for name, source in assets.items():
        copy_changed(source, output / "assets" / name)


def copy_changed(source, target):
    if target.is_file() and filecmp.cmp(source, target, shallow=False):
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, target)


def gradle(cfg):
    env = dict(os.environ, JAVA_HOME=str(cfg.tools["jdk"]), ANDROID_HOME=str(cfg.tools["platform"].parents[1]),
               GRADLE_USER_HOME=str(cfg.build / "gradle-home"), ANDROID_USER_HOME=str(cfg.root / "private/android-user"))
    command = [cfg.executable("gradle"), "--console=plain", ":app:assembleDebug", ":app:testDebugUnitTest"]
    subprocess.run(command, cwd=cfg.root / "android", env=env, check=True, timeout=150)


def inspect_apk(cfg, apk, assets):
    tools = cfg.tools["buildTools"]
    aapt = cfg.executable("buildTools")
    xml = subprocess.check_output([aapt, "dump", "xmltree", "--file", "AndroidManifest.xml", apk],
                                  encoding="utf-8", timeout=10)
    check_manifest(xml)
    badging = subprocess.check_output([aapt, "dump", "badging", apk], encoding="utf-8", timeout=10)
    if "application-label:'歌姬计划A'" not in badging.splitlines():
        raise ValueError("APK 的应用名不符")
    print(f"AAPT2 已核对歌姬计划A {PACKAGE}，主进程、:work、:game，SDK 31/36，游戏分类和返回键")
    check_contents(apk, assets, cfg.build / "android/jniLibs" / ABI)
    subprocess.run([tools / "zipalign.exe", "-c", "-P", "16", "4", apk], check=True, timeout=10)
    subprocess.run([cfg.tools["jdk"] / "bin/java.exe", "-jar", tools / "lib/apksigner.jar", "verify", apk],
                   check=True, timeout=15)
    print("APK 按 16 KiB 对齐，调试签名验证通过")


def check_contents(apk, assets, jni=None):
    with zipfile.ZipFile(apk) as archive:
        names = set(archive.namelist())
        libraries = sorted(name for name in names if name.endswith(".so"))
        for lib in sorted(WORK_LIBRARIES | {"libdmhost.so"}):
            if f"lib/{ABI}/{lib}" not in libraries:
                raise ValueError(f"APK 缺少 arm64 库 {lib}")
        for name in libraries:
            if not name.startswith(f"lib/{ABI}/"):
                raise ValueError(f"APK 含有非 {ABI} 的库 {name}")
            lib = Path(name).name
            ndk = TOOLS["ndkSwift"].version if lib in WORK_LIBRARIES else NDK
            check_elf(zipfile.Path(archive, name), ndk)
            if jni and lib in WORK_LIBRARIES:
                with archive.open(name) as packed, (jni / lib).open("rb") as built:
                    if hashlib.file_digest(packed, "sha256").digest() != hashlib.file_digest(built, "sha256").digest():
                        raise ValueError(f"APK 里的 {name} 和编译结果不同")
            print(f"APK 内 {name} 通过 NDK {ndk}、LOAD 和 GNU_RELRO 16 KiB 检查")
        expected = {"assets/" + name for name in assets}
        found = {name for name in names if name.startswith("assets/")}
        if found != expected:
            raise ValueError(f"APK 资源与打包清单不符 {sorted(found ^ expected)}")
        for name in names:
            if "generated" in Path(name).parts or name.endswith((".patched.bin", ".fixups.tsv", ".gates.tsv", ".dmsv")):
                raise ValueError(f"APK 含有游戏产物 {name}")


def check_manifest(dump):
    manifest = xmltree(dump)
    game = f"application/activity[@name='{PACKAGE}.GameActivity']"
    # Android 清单二进制中的枚举值分别为 game=0、singleTask=2、sensorLandscape=6。
    required = {
        ".": {"package": PACKAGE, "compileSdkVersion": "36"},
        "uses-sdk": {"minSdkVersion": "31", "targetSdkVersion": "36"},
        "application": {"appCategory": "0", "enableOnBackInvokedCallback": "false", "debuggable": "true"},
        f"application/activity[@name='{PACKAGE}.MainActivity']": {"exported": "true"},
        "uses-permission[@name='android.permission.FOREGROUND_SERVICE']": {},
        "uses-permission[@name='android.permission.FOREGROUND_SERVICE_DATA_SYNC']": {},
        f"application/service[@name='{PACKAGE}.WorkService']": {
            "process": ":work", "exported": "false", "foregroundServiceType": "0x00000001",
        },
        game: {"process": ":game", "exported": "false", "taskAffinity": PACKAGE + ".game",
               "launchMode": "2", "screenOrientation": "6"},
        game + "/meta-data[@name='android.app.lib_name']": {"value": "dmhost"},
    }
    for path, attributes in required.items():
        element = manifest.find(path)
        if element is None:
            raise ValueError(f"APK 清单缺少 {path}")
        for key, expected in attributes.items():
            if element.get(key) != expected:
                raise ValueError(f"APK 清单 {path} 的 {key} 应为 {expected}，实际为 {element.get(key)}")
    app = manifest.find("application")
    if app.get("process", PACKAGE) != PACKAGE:
        raise ValueError("APK 的默认进程不是主进程")
    for component in app:
        allowed = {PACKAGE, ":work", ":game"} if component.get("name") != PACKAGE + ".MainActivity" else {PACKAGE}
        if component.get("process", PACKAGE) not in allowed:
            raise ValueError(f"APK 清单 {component.get('name')} 进程有误")


def xmltree(dump):
    """保留 AAPT2 输出的节点层次，防止另一项组件的同名属性被误认。"""
    document = ET.Element("document")
    stack = [(-1, document)]
    for line in dump.splitlines():
        item = line.lstrip()
        if item.startswith("E: "):
            indent = len(line) - len(item)
            while stack[-1][0] >= indent:
                stack.pop()
            stack.append((indent, ET.SubElement(stack[-1][1], item.split()[1])))
        elif item.startswith("A: "):
            key, _, value = item[3:].partition("=")
            key = key.partition("(")[0].split(":")[-1]
            stack[-1][1].set(key, value.partition(" (Raw: ")[0].strip('"'))
    manifest = document.find("manifest")
    if manifest is None:
        raise ValueError("AAPT2 没有读到 APK 清单")
    return manifest
