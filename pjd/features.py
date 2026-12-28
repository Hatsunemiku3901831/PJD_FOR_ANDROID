"""按安卓名单调用仓库里的插件。只把有出处的改写和观察门交给同一个改写器。"""

import inspect
import json
import re
import runpy
import sys
import traceback
from collections import defaultdict
from contextlib import contextmanager
from pathlib import Path
from typing import NamedTuple

from pjd import hooks, recipe, recipe_check
from pjd.runtime import DM

INTERFACES = {"cut": "cuts", "observe": "observers"}
APPLE_ONLY = {"content", "check", "host_sources"}
FRAME_PAIR = {"high-frame-rate", "motion-step"}


class Plan(NamedTuple):
    cuts: list
    observers: list[hooks.Row]
    sources: dict
    data: list[hooks.Row]


def prepare(cfg, work, raw, patches):
    """沿用 B1 的独立观察门和 S3 的 CUTS 接口，私有中间表不进入发布目录。"""
    build = raw[64:80].hex()
    text_end = int.from_bytes(raw[20:24], "little") + int.from_bytes(raw[24:28], "little")
    occupied = []
    with _imports(DM / "tools", "nso_asm"):
        for path in patches:
            for offset, before, _, reason in runpy.run_path(str(path)).get("CUTS", {}).get(build, ()):
                _reserve(occupied, offset, len(before) // 2, f"{path.name} {reason}")
    plan = arm(cfg, recipe.unpack_nso(raw), text_end=text_end, occupied=occupied)
    table = cfg.profile / "hooks-android.tsv"
    events = [r for r in plan.observers if r.feature == "play-events"]
    if sorted(r.number for r in events) != [279, 535, 791]:
        where = events[0].source if events else f"{table}:1 play-events"
        raise ValueError(f"{where} 演奏事件应为 279、535、791")
    work.mkdir(parents=True, exist_ok=True)
    observers = work / "hooks.json"
    hooks.write_hooks(observers, build, (row.observation() for row in plan.observers))
    path = work / "features.py"
    cuts, sources = {build: plan.cuts}, {build: plan.sources}
    path.write_text(f"CUTS = {cuts!r}\nRECIPE_SOURCES = {sources!r}\n",
                    encoding="utf-8", newline="\n")
    return path, observers


def arm(cfg, image, *, text_end=None, occupied=()):
    """插件只读通过核验的 main 代码段，字面来源检查覆盖整个模块。"""
    text = image[:text_end]
    path = cfg.profile / "features.json"
    options = _selection(path)
    available = {p.parent.name: p for p in (cfg.root / "features").glob("*/feature.json")}
    settings = {name: options.get("params", {}).get(name, {}) for name in sorted(options["enabled"])}
    active = _active(cfg.profile, available, settings)
    groups = _tables(cfg.profile, available, active)
    copies = _copies(path, options.get("copies", []), groups)
    plan = Plan([], [], {}, [r for name in active for r in groups.get(("data", name), ())])
    spans = list(occupied)
    numbers, literals = {}, []
    for row in _load(available, active, settings, groups, text):
        _verify_site(row, text, spans)
        if row.kind == "observe":
            _gate(numbers, row, active[row.feature])
            plan.observers.append(row)
        else:
            parts = _sources(row, copies.get((row.feature, row.offset), ()), text, literals)
            plan.sources[row.offset] = parts
            plan.cuts.append((row.offset, row.a, row.b, f"{row.source} {row.note}"))
    recipe_check.check_literals(image, literals)
    plan.observers.sort(key=lambda row: active[row.feature].get("order", 100))
    return plan


def _load(available, active, settings, groups, text):
    rows = []
    with _imports(Path(__file__).parent / "shim", "pjdios"):
        from pjdios import common

        common._rows = groups
        for name, doc in active.items():
            rows.extend(_invoke(available[name].with_name("hooks.py"), doc, settings, groups, text))
    return rows


def enabled(profile):
    return sorted(_selection(profile / "features.json")["enabled"])


def _read(path, name):
    try:
        doc = json.loads(path.read_text("utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"{path}:{exc.lineno} {name} 无效 JSON，{exc.msg}") from exc
    if not isinstance(doc, dict):
        raise ValueError(f"{path}:1 {name} 需要 JSON 对象")
    return doc


def _where(path, name, field=None):
    key = json.dumps(field or name)
    lines = path.read_text("utf-8").splitlines()
    line = next((i for i, text in enumerate(lines, 1) if key in text), 1)
    return f"{path}:{line} {name}"


def _selection(path):
    options = _read(path, "插件名单")
    names = options.get("enabled")
    if not isinstance(names, list):
        raise ValueError(f"{path}:1 enabled 应为插件名列表")
    for name in names:
        if not isinstance(name, str) or not re.fullmatch("[a-z][a-z0-9-]*", name) or names.count(name) != 1:
            raise ValueError(f"{_where(path, name)} 插件名无效或重复")
    params = options.get("params", {})
    if not isinstance(params, dict) or not params.keys() <= set(names):
        raise ValueError(f"{_where(path, 'params')} 参数只能给已启用的插件")
    return options


def _active(profile, available, settings):
    path = profile / "features.json"
    version = next(line.split("\t")[2] for line in (profile / "game.tsv").read_text("utf-8").splitlines()
                   if line.startswith(f"build\t{profile.parent.name}\t"))
    active, gates = {}, {}
    for name, values in settings.items():
        if name not in available:
            raise ValueError(f"{_where(path, name)} 未知插件")
        source = available[name]
        doc = _read(source, name)
        _declaration(doc, name, source, profile.name, version, gates)
        missing = set(doc["requires"]) - settings.keys()
        conflicts = set(doc["conflicts"]) & settings.keys()
        if missing:
            raise ValueError(f"{_where(source, name, 'requires')} 缺依赖 {sorted(missing)}")
        if conflicts:
            raise ValueError(f"{_where(source, name, 'conflicts')} 与 {sorted(conflicts)} 冲突")
        schema = doc.get("params", {})
        if not isinstance(values, dict) or values.keys() != schema.keys():
            raise ValueError(f"{_where(path, name)} 需要参数 {sorted(schema)}")
        for key, value in values.items():
            if not any(type(v) is type(value) and v == value for v in schema[key]):
                raise ValueError(f"{_where(path, name, key)} {key} 参数无效，需要 {schema[key]}")
        active[name] = doc
    if FRAME_PAIR.intersection(active) and not FRAME_PAIR <= active.keys():
        raise ValueError(f"{_where(path, 'high-frame-rate')} 必须和 motion-step 一起启用")
    return active


def _declaration(doc, name, path, title, version, gates):
    if doc.get("id") != name:
        raise ValueError(f"{_where(path, name, 'id')} 插件名与目录不符")
    target = doc.get("target")
    if target is not None and (not isinstance(target, dict) or target.get("title") != title
                               or version not in target.get("versions", [])):
        raise ValueError(f"{_where(path, name, 'target')} 不支持 {title} {version}")
    for key in ("requires", "conflicts"):
        if not isinstance(doc.get(key), list) or any(not isinstance(v, str) for v in doc[key]):
            raise ValueError(f"{_where(path, name, key)} {key} 应为插件名列表")
    if type(doc.get("order", 100)) is not int:
        raise ValueError(f"{_where(path, name, 'order')} order 应为整数")
    schema = doc.get("params", {})
    if not isinstance(schema, dict) or any(not isinstance(v, list) or not v for v in schema.values()):
        raise ValueError(f"{_where(path, name, 'params')} params 应为参数名和可选值列表")
    if not isinstance(doc.get("gates"), list) or any(type(n) is not int or not 0 <= n <= 65535 for n in doc["gates"]):
        raise ValueError(f"{_where(path, name, 'gates')} gates 应为 0 至 65535 的整数列表")
    for number in doc["gates"]:
        if number in gates:
            raise ValueError(f"{_where(path, name, 'gates')} 重复登记 {number}，已在 {gates[number]} 声明")
        gates[number] = name


def _tables(profile, available, active):
    groups = defaultdict(list)
    for table in ("hooks.tsv", "hooks-android.tsv"):
        for row in hooks.rows(profile / table):
            if row.feature not in available:
                raise ValueError(f"{row.source} 找不到 features/{row.feature}/feature.json")
            if row.feature == "play-events" and table != "hooks-android.tsv":
                raise ValueError(f"{row.source} 演奏事件应登记在 hooks-android.tsv")
            groups[row.kind, row.feature].append(row)
    for name in sorted(available.keys() - active.keys()):
        print(f"没开：{name}")
    return groups


@contextmanager
def _imports(directory, module):
    """暂时换入指定的包，执行结束后恢复解释器原来的导入环境。"""
    def detach():
        names = [n for n in sys.modules if n == module or n.startswith(module + ".")]
        return {n: sys.modules.pop(n) for n in names}

    saved = detach()
    sys.path.insert(0, str(directory))
    try:
        yield
    finally:
        sys.path.pop(0)
        detach()
        sys.modules.update(saved)


def _invoke(path, doc, settings, groups, text):
    name = doc["id"]
    ctx = dict(role="main", feature=doc, device=True, params=settings[name], settings=settings)
    try:
        funcs = _interfaces(path, name) if path.is_file() else {}
        for kind, interface in INTERFACES.items():
            expected = groups.get((kind, name), [])
            if name == "play-events" and kind == "observe":
                yield from expected
                continue
            if interface not in funcs:
                if expected:
                    raise ValueError(f"{expected[0].source} 缺少 {path.name} 的 {interface}")
                continue
            fn = funcs[interface]
            result = list(fn(text, ctx))
            if kind == "cut" and name in FRAME_PAIR and settings["high-frame-rate"]["framerate"] == 60:
                expected = []
            for i, fields in enumerate(result):
                if i >= len(expected) or fields[0] != expected[i].offset:
                    raise ValueError(f"{path}:{fn.__code__.co_firstlineno} {name} {interface} 行未登记或次序变化")
                row = expected[i]
                if fields != (row.offset, fields[1] if row.a == "" else row.a, row.b, row.note):
                    raise ValueError(f"{row.source} {interface} 与登记不符")
                yield row._replace(a=fields[1])
            if len(result) < len(expected):
                raise ValueError(f"{expected[len(result)].source} {interface} 漏掉登记行")
    except Exception as exc:
        line = next((frame.lineno for frame in reversed(traceback.extract_tb(exc.__traceback__))
                     if Path(frame.filename) == path), getattr(exc, "lineno", None))
        if line is None:
            raise
        raise ValueError(f"{path}:{line} {name} {exc}") from exc


def _interfaces(path, name):
    module = "pjd_feature_" + name
    functions = {}
    for key, fn in runpy.run_path(str(path), run_name=module).items():
        if not inspect.isfunction(fn) or fn.__module__ != module:
            continue
        args = list(inspect.signature(fn).parameters.values())
        if (key not in APPLE_ONLY and key not in INTERFACES.values()) or len(args) != 2 or any(
                arg.kind not in (arg.POSITIONAL_ONLY, arg.POSITIONAL_OR_KEYWORD) for arg in args):
            raise ValueError(f"{path}:{fn.__code__.co_firstlineno} {name} 未知接口或参数不符 {key}")
        functions[key] = fn
    return functions


def _verify_site(row, text, spans):
    size = len(row.b) // 2
    _reserve(spans, row.offset, size, row.source)
    actual = text[row.offset:row.offset + size]
    before = bytes.fromhex(row.a) if row.kind == "cut" else int(row.b, 16).to_bytes(4, "little")
    if len(before) != size or before != actual:
        raise ValueError(f"{row.source} main +{row.offset:#x} 需要 {size} 字节的原字节 {before.hex()}，实际 {actual.hex()}")


def _reserve(spans, offset, size, where):
    end = offset + size
    for low, high, source in spans:
        if low < end and offset < high:
            raise ValueError(f"{where} main +{max(low, offset):#x} 与 {source} 重叠")
    spans.append((offset, end, where))


def _gate(numbers, row, doc):
    number = row.a
    if not 0 <= number <= 65535 or (number not in doc["gates"] and number & 255 not in doc["gates"]):
        raise ValueError(f"{row.source} 编号 {number} 越界或未在 feature.json 登记")
    if number in numbers:
        raise ValueError(f"{row.source} 编号 {number} 重复，已在 {numbers[number]} 登记")
    numbers[number] = row.source


def _copies(path, marks, groups):
    """坐标随版本登记。停用的插件保留来源，不能悬空指向一条已经删掉的改写。"""
    copies = defaultdict(list)
    if not isinstance(marks, list):
        raise ValueError(f"{_where(path, 'copies')} 照抄登记应为列表")
    for mark in marks:
        if not isinstance(mark, dict) or not isinstance(mark.get("feature"), str):
            raise ValueError(f"{_where(path, 'copies')} 照抄登记缺插件名")
        name = mark["feature"]
        try:
            offset, start = int(mark["cut"], 0), mark["start"]
            source, size = int(mark["source"], 0), mark["size"]
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError(f"{_where(path, name, mark.get('cut'))} 照抄登记缺字段或地址错误") from exc
        row = next((r for r in groups.get(("cut", name), ()) if r.offset == offset), None)
        parts = copies[name, offset]
        if (row is None or type(start) is not int or type(size) is not int
                or min(start, source) < 0 or size <= 0 or (start | source | size) % 4
                or start + size > len(row.b) // 2 or (parts and start < parts[-1][0] + parts[-1][1])):
            raise ValueError(f"{_where(path, name, mark['cut'])} {offset:#x} 照抄位置或长度无效")
        parts.append((start, size, source))
    return copies


def _sources(row, copies, text, literals):
    code = bytes.fromhex(row.b)
    parts = []
    cursor = 0
    for start, size, source in [*copies, (len(code), 0, None)]:
        if cursor < start:
            parts.append((start - cursor, None))
            literals.append((row.source, row.offset + cursor, code[cursor:start]))
        if source is not None:
            if code[start:start + size] != text[source:source + size]:
                raise ValueError(f"{row.source} main +{row.offset + start:#x} 照抄来源 {source:#x} 不符")
            parts.append((size, source))
        cursor = start + size
    return parts
