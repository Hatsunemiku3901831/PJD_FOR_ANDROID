"""在构建机上核对正式包或试装包。只报告文件名和失败原因。"""

import argparse
import re
import subprocess
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pjd import config, recipe_build, recipe_check
from tools import check_release

FILES = {
    "AndroidManifest.xml", "resources.arsc", "classes.dex",
    "META-INF/com/android/build/gradle/app-metadata.properties", "META-INF/version-control-info.textproto",
    "kotlin-tooling-metadata.json", "kotlin/kotlin.kotlin_builtins",
    *(f"kotlin/{name}/{Path(name).name}.kotlin_builtins" for name in
      ("annotation", "collections", "concurrent/atomics", "coroutines", "internal", "ranges", "reflect")),
    *(f"lib/arm64-v8a/lib{name}.so" for name in ("PJDKit", "pjdfjni", "dmhost", "pjdf_shaders")),
    *(f"assets/catalog/{name}" for name in ("game.tsv", "images.tsv", "modkit.json")),
    *(f"assets/overlay/{name}" for name in ("theme.tsv", "phone.png", "tablet.png")),
    *(f"assets/font/{name}" for name in ("OFL.txt", "Unicode.txt", "glyphs.bc3", "ui.bin",
      "LICENSES/ark-pixel/OFL.txt", "LICENSES/cubic-11/OFL.txt", "LICENSES/galmuri/LICENSE.txt")),
}
RESOURCES = {"raw/licenses", "xml/shortcuts", *(f"drawable/manager_{name}" for name in
             ("album", "back", "close", "grip", "search", "settings", "wave"))}
# 上游 Swift 运行库的构建服务器路径固定，不能把它当成本机用户名。
LOCAL = re.compile(check_release.DRIVE + rb"[\w. -]+[\\/]|/mnt/[a-z]/|/(?:Users|home)/(?!build-user/source/swift-project/)[^/\s\0]+/", re.I)
TASK_HEADER = b"key\tstage\toffset\tbytes\tconstants\tuint_inputs\tearly_z"


def setup_assets(cfg):
    recipes = {f"setup/{name}.recipe": cfg.build / f"recipe/{name}.recipe"
               for name in recipe_build.module_names(cfg.profile)}
    return recipes | {"setup/manifest.json": cfg.build / "generated/manifest.json",
                      "setup/shader_tasks.tsv": cfg.profile / "shader_tasks.tsv"}


def check(cfg, apk, resources):
    setup = setup_assets(cfg)
    with zipfile.ZipFile(apk) as archive:
        expected = FILES | resource_paths(resources) | {"assets/" + name for name in setup}
        names = archive.namelist()
        if set(names) != expected or len(names) != len(expected):
            raise ValueError(f"APK 有重复文件或与名单不符 {sorted(set(names) ^ expected)}")
        for name in names:
            check_content(name, archive.read(name))
        modules = {name: ((cfg.exefs / name).read_bytes(), archive.read(f"assets/setup/{name}.recipe"))
                   for name in recipe_build.module_names(cfg.profile)}
        recipe_check.audit(modules)
        for name, path in setup.items():
            data = archive.read("assets/" + name)
            if name.endswith(".tsv"):
                check_tasks(data)
            if data != path.read_bytes():
                raise ValueError(f"APK 的 {name} 与构建输入不符")
    print("APK 文件名单、配方指令来源、着色器任务表、密钥和路径检查通过")


def resource_paths(resources):
    # release 的文件名经 AAPT2 缩短，用资源表从固定名称找到本次构建的对应路径。
    matches = re.findall(r"resource \S+ (\S+)\s+\(\) \(file\) (res/\S+)", resources)
    if {key for key, _ in matches} != RESOURCES or len(matches) != len(RESOURCES):
        raise ValueError("APK 的图标、许可或快捷方式资源与名单不符")
    return {path for _, path in matches}


def check_content(name, data):
    reason, _ = check_release.content(name, data)
    if not reason and b"\0" in data and check_release.KEY.search(data.replace(b"\0", b"\n")):
        reason = "密钥赋值"
    if reason:
        raise ValueError(f"APK 的 {name} 含{reason}")
    if LOCAL.search(data):
        raise ValueError(f"APK 的 {name} 含本机路径")


def check_tasks(data):
    header, *rows = data.splitlines()
    if header != TASK_HEADER or not rows or any(not re.fullmatch(rb"[0-9a-f]{16}(?:\t[0-9]+){6}", row) for row in rows):
        raise ValueError("着色器任务表只允许六项数值和编号，禁止带入 c1")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("apk", type=Path)
    args = parser.parse_args()
    try:
        cfg = config.load()
        resources = subprocess.check_output([cfg.executable("buildTools"), "dump", "resources", args.apk],
                                            encoding="utf-8", timeout=10)
        check(cfg, args.apk, resources)
    except (ValueError, OSError, subprocess.SubprocessError, zipfile.BadZipFile) as error:
        raise SystemExit(str(error)) from error
