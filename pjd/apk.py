"""编译、测试和核验 APK。带后缀的试装包与原应用并存。"""

import argparse
import filecmp
import hashlib
import os
import re
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

from pjd import config, modkit, runtime
from pjd.elf import check_elf
from pjd.toolchain import TOOLS

PACKAGE = "dev.pjdfa.game"
ABI = "arm64-v8a"
NDK = TOOLS["ndkRuntime"].version
WORK_LIBRARIES = {"libPJDKit.so", "libpjdfjni.so"}
TRANSLATOR = "libpjdf_shaders.so"


def run(args):
    return build(config.load(require_inputs=args.release), release=args.release)


def debug_key(args):
    cfg = config.load(require_inputs=False)
    store = cfg.main / "private/android-user/debug.keystore"
    if store.exists():
        print("已有调试身份，保留原件")
        return
    store.parent.mkdir(parents=True, exist_ok=True)
    # 只用 Android 公共调试约定。先在同盘生成，成品用不覆盖目标的硬链接发布。
    with tempfile.TemporaryDirectory(dir=store.parent) as folder:
        new = Path(folder) / store.name
        subprocess.run([cfg.tools["jdk"] / "bin/keytool.exe", "-genkeypair", "-storetype", "JKS",
                        "-keystore", new, "-alias", "androiddebugkey", "-keyalg", "RSA", "-keysize", "2048",
                        "-storepass", "android", "-keypass", "android", "-validity", "10000",
                        "-dname", "CN=Android Debug,O=Android,C=US"], check=True, timeout=30)
        store.hardlink_to(new)
    print("已创建本机调试身份，保存在 private/android-user/，仅供本地构建")


def build(cfg, *, release=False, trial=None):
    variant = "trial" if trial is not None else "release" if release else "debug"
    output = cfg.build / "android"
    assets = runtime.app_assets(cfg.profile)
    prepare(cfg, output, assets, "debug" if variant == "debug" else "release")
    gradle(cfg, variant, trial)
    apk = output / "app/outputs/apk" / variant / f"app-{variant}.apk"
    cert = inspect_apk(cfg, apk, assets, variant, trial)
    debug = output / "app/outputs/apk/debug/app-debug.apk"
    if variant != "debug" and debug.is_file():
        local = cfg.root / "local.properties"
        official = variant == "release" and any(line.lstrip().startswith("pjd.releaseStoreFile")
                                                  for line in local.read_text("utf-8-sig").splitlines())
        if not official and certificate(cfg, debug) != cert:
            raise ValueError("本机两个验证包的签名不同，无法覆盖安装")
    print(f"{variant} 通过核验 {apk}，{apk.stat().st_size} 字节")
    return apk


def prepare(cfg, output, assets, variant):
    from pjd import kit_android

    host = runtime.build_host(cfg, cfg.profile, output / "host" / variant,
                              release=variant == "release", adrenotools=True)
    if (b"env.txt:" in host.read_bytes()) != (variant == "debug"):
        raise ValueError(f"{variant} 宿主的外部环境文件入口有误")
    # 随上游一起核对可选的小库。当前走系统驱动，只打包运行层。
    for library in sorted(host.parent.glob("*.so")):
        if library != host:
            check_elf(library, NDK)
            print(f"附带库 {library.name} 通过 NDK 和 16 KiB 检查")
    jni = output / "jni" / variant / ABI
    copy_changed(host, jni / host.name)
    kit_android.prepare(cfg, jni, release=variant == "release")
    for name, source in assets.items():
        copy_changed(source, output / "assets" / name)
    if variant == "release":
        from pjd import shader_android
        from tools.check_apk import setup_assets

        for name, source in setup_assets(cfg).items():
            copy_changed(source, output / "releaseAssets" / name)
            assets[name] = source
        copy_changed(shader_android.build(cfg), jni / TRANSLATOR)
        for library in ("libdmhost.so", "libPJDKit.so"):
            trim_build_paths(cfg.root, jni / library)


def trim_build_paths(root, path):
    # 上游 C 断言的 __FILE__ 在 strip 后仍有构建机目录。仅等长替换打包副本的目录前缀。
    data = path.read_bytes()
    wsl = f"/mnt/{root.drive[0].lower()}/{root.relative_to(root.anchor).as_posix()}"
    for prefix in (str(root), root.as_posix(), wsl):
        original = prefix.encode()
        data = data.replace(original, b"." * len(original))
    path.write_bytes(data)


def copy_changed(source, target):
    if target.is_file() and filecmp.cmp(source, target, shallow=False):
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, target)


def gradle(cfg, variant, trial):
    env = dict(os.environ, JAVA_HOME=str(cfg.tools["jdk"]), ANDROID_HOME=str(cfg.tools["platform"].parents[1]),
               GRADLE_USER_HOME=str(cfg.build / "gradle-home"), ANDROID_USER_HOME=str(cfg.root / "private/android-user"))
    task = variant.capitalize()
    command = [cfg.executable("gradle"), "--console=plain", f"-PpjdKernel={modkit.kernel_digest(cfg)}",
               f":app:assemble{task}", f":app:test{task}UnitTest"]
    if trial is not None:
        command.append(f"-PpjdTrialCode={trial}")
    if cfg.main != cfg.root:
        store = cfg.main / "private/android-user/debug.keystore"
        if not store.is_file():
            raise ValueError("请先在主目录完成调试包构建，副本使用主目录的调试签名")
        command.append(f"-PpjdDebugStore={store}")
    subprocess.run(command, cwd=cfg.root / "android", env=env, check=True, timeout=400)


def inspect_apk(cfg, apk, assets, variant, trial):
    tools = cfg.tools["buildTools"]
    aapt = cfg.executable("buildTools")
    xml = subprocess.check_output([aapt, "dump", "xmltree", "--file", "AndroidManifest.xml", apk],
                                  encoding="utf-8", timeout=10)
    package = PACKAGE + (".trial" if variant == "trial" else "")
    link = check_manifest(xml, release=variant != "debug", package=package)
    resources = subprocess.check_output([aapt, "dump", "resources", apk], encoding="utf-8", timeout=10)
    shortcut = subprocess.check_output([aapt, "dump", "xmltree", "--file", shortcut_path(resources, link), apk],
                                       encoding="utf-8", timeout=10)
    check_shortcut(shortcut, package, resources)
    badging = subprocess.check_output([aapt, "dump", "badging", apk], encoding="utf-8", timeout=10)
    if "application-label:'歌姬计划A'" not in badging.splitlines():
        raise ValueError("APK 的应用名不符")
    code = 200 if trial is None else trial
    if f"versionCode='{code}' versionName='0.2.0'" not in badging:
        raise ValueError("APK 的版本号不符")
    print(f"AAPT2 已核对歌姬计划A {package}，主进程、:work、:game，SDK 31/36，游戏分类和返回键")
    if variant != "debug":
        from tools.check_apk import check
        check(cfg, apk, resources)
    check_contents(apk, assets, cfg.build / "android/jni", "debug" if variant == "debug" else "release")
    subprocess.run([tools / "zipalign.exe", "-c", "-P", "16", "4", apk], check=True, timeout=10)
    cert = certificate(cfg, apk)
    print("APK 对齐和签名验证通过")
    return cert


def certificate(cfg, apk):
    tools = cfg.tools["buildTools"]
    signature = subprocess.check_output([cfg.tools["jdk"] / "bin/java.exe", "-jar", tools / "lib/apksigner.jar",
                                         "verify", "--print-certs", apk], timeout=15)
    cert, = [line for line in signature.splitlines() if b"certificate SHA-256 digest:" in line]
    return cert


def check_contents(apk, assets, jni=None, variant="debug"):
    with zipfile.ZipFile(apk) as archive:
        names = set(archive.namelist())
        libraries = sorted(name for name in names if name.endswith(".so"))
        required = WORK_LIBRARIES | {"libdmhost.so"}
        if variant == "release":
            required.add(TRANSLATOR)
        for lib in sorted(required):
            if f"lib/{ABI}/{lib}" not in libraries:
                raise ValueError(f"APK 缺少 arm64 库 {lib}")
        for name in libraries:
            if not name.startswith(f"lib/{ABI}/"):
                raise ValueError(f"APK 含有非 {ABI} 的库 {name}")
            lib = Path(name).name
            ndk = TOOLS["ndkSwift"].version if lib in WORK_LIBRARIES else NDK
            check_elf(zipfile.Path(archive, name), ndk)
            if jni and lib in required:
                with archive.open(name) as packed, (jni / variant / ABI / lib).open("rb") as built:
                    if hashlib.file_digest(packed, "sha256").digest() != hashlib.file_digest(built, "sha256").digest():
                        raise ValueError(f"APK 里的 {name} 和编译结果不同")
            print(f"APK 内 {name} 通过 NDK {ndk}、LOAD 和 GNU_RELRO 16 KiB 检查")
        expected = {"assets/" + name for name in assets}
        found = {name for name in names if name.startswith("assets/")}
        if found != expected:
            raise ValueError(f"APK 资源与打包清单不符 {sorted(found ^ expected)}")
        for name in names:
            path = Path(name)
            if ("generated" in path.parts or name.endswith((".patched.bin", ".fixups.tsv", ".gates.tsv", ".dmsv"))
                    or path.name.lower() in {"spr_sel_pvtmb.bin", "spr_sel_pvtmb.farc",
                                             "spr_sel_pvtmb_mod.bin", "spr_sel_pvtmb_mod.farc"}):
                raise ValueError(f"APK 含有游戏产物 {name}")


def check_manifest(dump, *, release=False, package=PACKAGE):
    manifest = xmltree(dump)
    game = f"application/activity[@name='{PACKAGE}.GameActivity']"
    main = f"application/activity[@name='{PACKAGE}.MainActivity']"
    # Android 清单二进制中的枚举值分别为 game=0、singleTask=2、sensorLandscape=6。
    required = {
        ".": {"package": package, "compileSdkVersion": "36"},
        "uses-sdk": {"minSdkVersion": "31", "targetSdkVersion": "36"},
        "application": {"appCategory": "0", "enableOnBackInvokedCallback": "false"},
        main: {"exported": "true", "launchMode": "2"},
        main + "/meta-data[@name='android.app.shortcuts']": {},
        "uses-permission[@name='android.permission.FOREGROUND_SERVICE']": {},
        "uses-permission[@name='android.permission.INTERNET']": {},
        "uses-permission[@name='android.permission.FOREGROUND_SERVICE_DATA_SYNC']": {},
        f"application/service[@name='{PACKAGE}.WorkService']": {
            "process": ":work", "exported": "false", "foregroundServiceType": "0x00000001",
        },
        game: {"process": ":game", "exported": "false", "taskAffinity": package + ".game",
               "launchMode": "2", "screenOrientation": "6", "configChanges": "0x50007fff"},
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
    if app.get("extractNativeLibs", "true") != "true":
        raise ValueError("APK 未启用原生库解包")
    if app.get("debuggable", "false") != ("false" if release else "true"):
        raise ValueError("APK 的调试开关有误")
    if release and any(activity.get("name", "").endswith("ProbeActivity") for activity in app.findall("activity")):
        raise ValueError("正式变体含调试入口")
    actions = {"android.intent.action.SEND", "android.intent.action.SEND_MULTIPLE"}
    formats = {"application/zip", "application/x-7z-compressed", "application/vnd.rar"}
    if not any(actions <= {x.get("name") for x in item.findall("action")}
               and formats <= {x.get("mimeType") for x in item.findall("data")}
               and item.find("category[@name='android.intent.category.DEFAULT']") is not None
               for item in manifest.findall(main + "/intent-filter")):
        raise ValueError("APK 缺少压缩包分享入口")
    if not any(item.find("action[@name='android.intent.action.VIEW']") is not None
               and item.find("category[@name='android.intent.category.DEFAULT']") is not None
               and item.find("category[@name='android.intent.category.BROWSABLE']") is not None
               and [data.attrib for data in item.findall("data")] == [{"scheme": "divamodmanager"}]
               for item in manifest.findall(main + "/intent-filter")):
        raise ValueError("APK 缺少一键安装入口")
    if app.get("process", package) != package:
        raise ValueError("APK 的默认进程不是主进程")
    for component in app:
        allowed = {package, ":work", ":game"} if component.get("name") != PACKAGE + ".MainActivity" else {package}
        if component.get("process", package) not in allowed:
            raise ValueError(f"APK 清单 {component.get('name')} 进程有误")
    return manifest.find(main + "/meta-data[@name='android.app.shortcuts']").get("resource", "")


def shortcut_path(resources, link):
    # AAPT2 会在正式变体里缩短文件名。由清单引用的资源编号找真实路径。
    key = re.escape(link.removeprefix("@"))
    match = re.search(rf"resource {key} xml/shortcuts\s+\(\) \(file\) (\S+) type=XML", resources)
    if not match:
        raise ValueError("找不到入口清单指定的快捷方式 XML")
    return match[1]


def check_shortcut(dump, package, resources):
    root = xmltree(dump, "shortcuts")
    shortcut, = root.findall("shortcut")
    intent, = shortcut.findall("intent")
    label = re.escape(shortcut.get("shortcutShortLabel", "").removeprefix("@"))
    if not re.search(rf'resource {label} string/mod_manager\s+\(\) "MOD 管理"', resources):
        raise ValueError("快捷方式的标签不是 MOD 管理")
    if (shortcut.get("shortcutId") != "mod_manager" or intent.get("targetPackage") != package
            or intent.get("targetClass") != PACKAGE + ".MainActivity" or intent.get("action") != PACKAGE + ".MANAGE"):
        raise ValueError("MOD 管理快捷方式没有指向当前安装包的入口")


def xmltree(dump, root="manifest"):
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
    result = document.find(root)
    if result is None:
        raise ValueError(f"AAPT2 没有读到 {root}")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--trial", type=int, required=True, help="试装包版本码")
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        build(config.load(), trial=parser.parse_args().trial)
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        raise SystemExit(str(error)) from error
