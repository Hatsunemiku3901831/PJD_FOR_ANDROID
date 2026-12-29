"""运行层工具和宿主构建的唯一入口。"""

import hashlib
import os
import re
import subprocess
import sys
from collections import Counter

from pjd.config import ROOT

RUNTIME = ROOT / "native/runtime"
DM = RUNTIME / "nxnative/dm"
PLAY_SOURCES = (ROOT / "features/play-events/native/events.c", ROOT / "features/autoplay/native/autoplay.c",
                ROOT / "native/session/session.c")
SCORE_SOURCES = (ROOT / "features/long-lyrics/native/lyrics.c", ROOT / "features/long-lyrics/native/observer.c",
                 ROOT / "features/song-limit/native/extension.c", ROOT / "native/eden/eden.c")
SQLITE = ROOT / "native/third_party/sqlite"
HOST_SOURCES = (ROOT / "native/ext/hooks.c", ROOT / "native/session/pjd_host.c",
                ROOT / "native/session/keyboard.c", ROOT / "native/session/play_state.c", *PLAY_SOURCES,
                ROOT / "native/session/font.c", *SCORE_SOURCES, ROOT / "native/session/scores.c")


def shader_inventory(path, report):
    sys.path.insert(0, str(DM / "android/tools"))
    try:
        from shader_products import check_bundle
    finally:
        sys.path.pop(0)
    return check_bundle(path, report)


def app_assets(profile):
    # porter.upstream 导入时也会设置工具的搜索路径。
    previous = sys.path[:]
    sys.path.insert(0, str(RUNTIME))
    try:
        from porter.pipeline import ui_font_assets
        from porter.upstream import android_profile
    finally:
        sys.path[:] = previous
    theme = android_profile.theme(profile.name)
    layouts = ["theme.tsv", *(f"{name}.png" for name in android_profile.LAYOUTS)]
    from pjd import glyphs
    rules = {f"catalog/{name}": profile / name for name in ("game.tsv", "images.tsv", "modkit.json")}
    return rules | glyphs.assets() | ui_font_assets() | {f"overlay/{name}": theme / name for name in layouts}


def build_host(config, profile, out, sources=(), *, release=False, adrenotools=False):
    from pjd.generate import input_headers
    input_headers(profile, out / "gen" / profile.name)
    score_headers(profile, out / "gen" / profile.name)
    write_sources(out, profile.name, (*HOST_SOURCES, *sources))
    command = [config.executable("python"), "-B", DM / "android/build.py", "--lib", "--game", profile.name,
               "--ndk", config.tools["ndkRuntime"], "--out", out]
    if release:
        command.append("--release")
    if adrenotools:
        command.append("--adrenotools")
    env = {**os.environ, "DM_GAMES_DIR": str(profile.parent), "PYTHONDONTWRITEBYTECODE": "1"}
    subprocess.run(command, check=True, env=env, timeout=120)
    return out / "libdmhost.so"


def score_headers(profile, out):
    from pjd import scores

    for suffix, expected in (
        ("c", "0ec0baba5c3f7d2a1b50193495f90d4336bf218d7d10ee29af0c7dedf16d3156"),
        ("h", "f821ac60994e722952dafe717d3a6c46cb10092e4d2ae426f96b5012408dcbf2"),
    ):
        source = SQLITE / ("sqlite3." + suffix)
        if hashlib.sha3_256(source.read_bytes()).hexdigest() != expected:
            raise ValueError(f"{source.name} 与 SQLite 官方合并源码不符")
    headers = [SQLITE / "sqlite3.h", SCORE_SOURCES[1].with_suffix(".h"), SCORE_SOURCES[2].with_suffix(".h"),
               SCORE_SOURCES[0].with_suffix(".h")]
    data = {path.name: f'#include "{os.path.relpath(path, out).replace(os.sep, "/")}"\n' for path in headers}
    data["score_layout.h"] = scores.header(profile)
    for name, text in data.items():
        path = out / name
        if not path.exists() or path.read_text("utf-8") != text:
            path.write_text(text, "utf-8", newline="\n")


def write_sources(out, game, files):
    manifest = out / "gen" / game / "ext_sources.h"
    manifest.parent.mkdir(parents=True, exist_ok=True)
    # 只重命名重名的文件级静态函数和变量，避免把头文件中的通用名字一起替换。
    names = [_static_names(path) for path in files]
    counts = Counter(name for group in names for name in group)
    lines = []
    for i, (path, group) in enumerate(zip(files, names)):
        shared = sorted(name for name in group if counts[name] > 1)
        lines.extend(f"#define {name} ext_{i}_{name}" for name in shared)
        if path in SCORE_SOURCES:
            lines.extend(("#define gate_obs_set pjd_gate_set", "#define gate_obs_present pjd_gate_present"))
        lines.append(f'#include "{path.resolve().as_posix()}"')
        if path in SCORE_SOURCES:
            lines.extend(("#undef gate_obs_set", "#undef gate_obs_present"))
        lines.extend(f"#undef {name}" for name in shared)
    if ROOT / "native/session/scores.c" in files:
        lines[:0] = ["#define SQLITE_OMIT_LOAD_EXTENSION 1",
                      f'#include "{(SQLITE / "sqlite3.c").as_posix()}"']
    contents = "\n".join(lines) + "\n"
    if not manifest.is_file() or manifest.read_text("utf-8") != contents:
        manifest.write_text(contents, "utf-8", newline="\n")
        # 首次添加清单时，旧目标的依赖文件里还没有它。
        (out / "obj/host_ext_unity.c.o").unlink(missing_ok=True)
    return manifest


def _static_names(path):
    text = path.read_text("utf-8")
    # 文件级声明独占行首。两个上游观察器既有同名 observe，又有同名 state，
    # 后者一份是指针，一份是匿名结构体实例。
    pattern = r"^static[ \t]+(?:[\w \t*]+?|struct\s*\{[^}]*\})[\s*]+(\w+)[ \t]*(?=[(=;\[])"
    return set(re.findall(pattern, text, re.M))
