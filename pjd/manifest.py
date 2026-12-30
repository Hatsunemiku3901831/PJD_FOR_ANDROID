"""模块和着色器的清单。输入按内容识别，手机只需要知道格式版本。"""

import csv
import hashlib
import json

from pjd import config, features, inputs, recipe, recipe_build, shaders
from pjd.runtime import DM

FORMAT = 1


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def sources(cfg):
    names = [*recipe_build.module_names(cfg.profile), "main.npdm", "rtld"]
    files = {"exefs/" + name: cfg.exefs / name for name in names}
    for name, folder in inputs.romfs_sources(cfg, inputs.image_rows(cfg.profile)).items():
        prefix = "romfs/" if name == "romfs" else f"aoc/{name}/"
        for path in folder.rglob("*.bnsh"):
            files[prefix + path.relative_to(folder).as_posix()] = path
    return files


def generator(cfg):
    """只散列仓库相对路径和文件内容。移动工作树、修改时间不影响生成结果。"""
    result = hashlib.sha256()
    for path in sorted(_generator_files(cfg)):
        if path.is_file() and "__pycache__" not in path.parts:
            result.update(path.relative_to(cfg.root).as_posix().encode() + b"\0")
            result.update(bytes.fromhex(digest(path)))
    return result.hexdigest()


def _generator_files(cfg):
    yield from cfg.profile.rglob("*")
    yield from (cfg.root / "native/shaders").glob("*.cs*")
    plugins = cfg.root / "features"
    names = {"play-events", "autoplay", *features.enabled(cfg.profile)}
    names.update(path.parent.name for path in plugins.glob("*/feature.json"))
    for name in names:
        yield from (plugins / name).rglob("*")
    yield from (cfg.root / "pjd/shim").rglob("*.py")
    yield cfg.root / "requirements.txt"
    for name in ("generate", "manifest", "shaders", "runtime", "recipe", "recipe_build", "recipe_check", "hooks",
                 "features", "config", "inputs", "toolchain"):
        yield cfg.root / "pjd" / f"{name}.py"
    dm = cfg.root / DM.relative_to(config.ROOT)
    for name in ("patch_nso", "sdk_patches", "nso_code", "nso_asm", "ext_hooks", "ext_recipe"):
        yield dm / "tools" / f"{name}.py"
    yield dm / "games/game.py"
    for folder in ("gfx/tools", "android/tools"):
        yield from (dm / folder).glob("*.py")
    for folder in ("gfx/tools/dmsh_xlate", "third_party/ryujinx"):
        project = dm / folder
        for path in project.rglob("*"):
            parts = path.relative_to(project).parts
            if path.suffix in (".cs", ".csproj", ".props", ".targets") and not {"obj", "bin"}.intersection(parts):
                yield path
    for ref in shaders.REFS:
        yield dm / "gfx/tools/dmsh_xlate_bin" / f"{ref}.dll"


def display_preset(profile, name):
    table = profile / "display.tsv"
    with table.open(encoding="utf-8", newline="") as stream:
        for row in csv.DictReader(stream, delimiter="\t"):
            if row["name"] == name:
                if not row["address"]:
                    return None
                return int(row["address"], 0), row["original"], row["replacement"], name
    raise ValueError(f"{table} 没有显示档 {name}")


def files(output, profile):
    expected = {f"mods/{module}.{suffix}" for module in recipe_build.module_names(profile) for suffix in recipe.FILES}
    expected.add("shaders.dmsv")
    paths = {p.relative_to(output).as_posix(): p for p in output.rglob("*") if p.is_file() and p != output / "manifest.json"}
    _names(expected, paths.keys())
    return {name: {"bytes": path.stat().st_size, "sha256": digest(path)} for name, path in paths.items()}


def read(output):
    path = output / "manifest.json"
    try:
        data = json.loads(path.read_text("utf-8"))
    except json.JSONDecodeError as error:
        raise ValueError(f"{path}:{error.lineno} 不是有效的生成清单") from error
    if not isinstance(data, dict) or data.get("format") != FORMAT:
        raise ValueError(f"{path} 清单格式版本不匹配")
    if not isinstance(data.get("display"), str) or data.get("framerate") not in (60, "auto"):
        raise ValueError(f"{path} 显示档或帧率不支持")
    if not isinstance(data.get("generator"), str) or not all(isinstance(data.get(k), dict) for k in ("inputs", "files")):
        raise ValueError(f"{path} 缺少生成器、输入或产物清单")
    for name, record in data["files"].items():
        if not isinstance(record, dict):
            raise ValueError(f"{path} 缺少 {name} 的大小与摘要")
    return data


def check(cfg, output):
    data = read(output)
    display_preset(cfg.profile, data["display"])
    if data["framerate"] != "auto":
        raise ValueError("旧版固定帧率产物，请重新生成")
    if data.get("features") != features.enabled(cfg.profile):
        raise ValueError("插件名单有变化，请重新生成")
    if data["generator"] != generator(cfg):
        raise ValueError("生成器内容有变化，请重新生成")
    current = sources(cfg)
    _names(data["inputs"].keys(), current.keys())
    for name, path in current.items():
        if data["inputs"][name] != digest(path):
            raise ValueError(f"输入 {name} 的 SHA-256 已变化")
    compare(data["files"], files(output, cfg.profile))


def _names(expected, actual):
    if missing := expected - actual:
        raise ValueError(f"缺少文件或清单项 {min(missing)}")
    if extra := actual - expected:
        raise ValueError(f"多余文件或清单项 {min(extra)}")


def compare(expected, actual):
    _names(expected.keys(), actual.keys())
    for name, record in actual.items():
        if expected[name].get("bytes") != record["bytes"]:
            raise ValueError(f"{name} 与清单大小不符")
        if expected[name].get("sha256") != record["sha256"]:
            raise ValueError(f"{name} 与清单 SHA-256 不符")
