"""K5 独立验收。只按先行期望表和公开格式读库，不调用内核的判断代码。"""

import argparse
import ctypes
import hashlib
import itertools
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import tomllib
import unicodedata
import unittest
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from pjd import config

TABLES = ["tables/roster.tsv", "tables/names.tsv", "tables/font.tsv"]
FORMAT = "pjdfa-result/1"
MAX_SIZE = (1 << 63) - 1


def require(ok, message):
    if not ok:
        raise ValueError(message)


def verify(folder: Path, base: str, packs: list[str]):
    """独立核验一个 applied/<n>，返回游戏路径到实物与字节数的有序映射。"""
    folder = folder.absolute()
    meta = folder / "result.json"
    require(folder.parent.name == "applied" and re.fullmatch("[0-9]+", folder.name), f"{meta} 结果位置有误")
    root = folder.parents[1].resolve()
    folder = folder.resolve()
    require(folder.parent == root / "applied", f"{meta} 结果目录越界")
    require(meta.resolve().parent == folder, f"{meta} 清单越界")
    result = _read_json(meta)
    wanted = dict(format=FORMAT, base=base, packs=packs, map="files.map" if packs else None, tables=TABLES)
    for key, value in wanted.items():
        require(key in result and result[key] == value, f"{meta} 字段 {key} 不符")
    require(len(packs) == len(set(packs)), f"{meta} 包身份重复")
    rows = _read_map(folder) if packs else {}
    expected = {folder / name for name in TABLES}
    if packs:
        expected.add(folder / "files.map")
        expected.update(target for target, _ in rows.values())
    _inventory(folder, result, expected)
    _check_tables(folder, packs)
    return rows


def _read_json(file):
    def unique(pairs):
        data = dict(pairs)
        require(len(data) == len(pairs), f"{file} 重复字段")
        return data

    try:
        data = json.loads(file.read_text("utf-8"), object_pairs_hook=unique)
    except (OSError, UnicodeError, json.JSONDecodeError) as error:
        raise ValueError(f"{file} 无法读取 JSON") from error
    require(isinstance(data, dict), f"{file} 应为对象")
    return data


def _actual(folder, name, where):
    # 先按表目录逐段归一化。不能越界后再走回来，out/../../../files 则正好退两级。
    require(name and not name.startswith("/") and not re.search(r"[\\:\x00-\x1f\x7f]", name),
            f"{where} 非法相对路径 {name!r}")
    path = folder
    for part in name.split("/"):
        if part == "..":
            require(path != folder.parents[1], f"{where} 越界 {name}")
            path = path.parent
        elif part not in ("", "."):
            path /= part
            require(len(path.as_posix().encode("utf-8")) <= 1023, f"{where} 路径过长 {name}")
    try:
        resolved = path.resolve()
        require(resolved.is_relative_to(folder.parents[1]), f"{where} 实物越界 {name}")
        require(resolved.is_file(), f"{where} 实物缺失或不是文件 {name}")
        with resolved.open("rb") as stream:
            return resolved, os.fstat(stream.fileno()).st_size
    except OSError as error:
        raise ValueError(f"{where} 无法打开 {name}") from error


def _lines(file):
    with file.open("rb") as stream:
        for number, line in enumerate(stream, 1):
            where = f"{file.name}:{number}"
            require(line.endswith(b"\n") and not line.startswith(b"\xef\xbb\xbf"), f"{where} BOM 或缺行尾 LF")
            try:
                fields = line[:-1].decode("utf-8").split("\t")
            except UnicodeDecodeError as error:
                raise ValueError(f"{where} 非 UTF-8") from error
            require(all(value and not re.search(r"[\x00-\x1f\x7f-\x9f]", value) for value in fields),
                    f"{where} 含空字段或控制字符")
            yield where, fields


def _decimal(value, where, maximum, minimum=0):
    require(re.fullmatch(r"0|[1-9][0-9]{0,18}", value) and minimum <= int(value) <= maximum,
            f"{where} 字段 {value!r} 不在 {minimum} 至 {maximum} 间")
    return int(value)


def _read_map(folder):
    table, _ = _actual(folder, "files.map", "result.json")
    rows = {}
    previous = b""
    for where, fields in _lines(table):
        require(len(fields) == 3, f"{where} 应有三列")
        game, physical, raw = fields
        encoded = game.encode()
        parts = game[1:].split("/")
        require(game.startswith("/") and len(encoded) <= 768 and "\\" not in game
                and all(p not in ("", ".", "..") for p in parts), f"{where} 非法游戏路径 {game}")
        require(previous < encoded, f"{where} 重复或乱序 {game}")
        previous = encoded
        require(not any(game[:i] in rows for i, c in enumerate(game) if i and c == "/"),
                f"{where} 父路径已是文件 {game}")
        size = _decimal(raw, where, MAX_SIZE)
        target, actual = _actual(folder, physical, f"{where} {game}")
        require(actual == size, f"{where} {game} 的 {physical} 应为 {size} 字节，实有 {actual}")
        rows[game] = (target, size)
    return rows


def _inventory(folder, result, expected):
    files = result.get("files")
    require(isinstance(files, dict), "result.json 缺文件大小表")
    seen = set()
    for name, size in files.items():
        require(type(size) is int and 0 <= size <= MAX_SIZE, f"result.json 大小字段不合法 {name}")
        path, actual = _actual(folder, name, "result.json")
        require(path not in seen and path in expected, f"result.json 重复或多余记录 {name}")
        seen.add(path)
        require(size == actual, f"result.json {name} 应为 {size} 字节，实有 {actual}")
    require(seen == expected, f"result.json 遗漏文件 {expected - seen}")
    published = {p for p in folder.rglob("*") if not p.is_dir()}
    wanted = {p for p in seen if p.is_relative_to(folder)} | {folder / "result.json"}
    require(published == wanted, f"result.json 与发布目录不符 {published ^ wanted}")


def _check_tables(folder, packs):
    roster, names, font = [folder / name for name in TABLES]
    if not packs:
        require(all(p.stat().st_size == 0 for p in (roster, names, font)), "空方案的三张表都应为空")
    pool = _read_json(config.PROFILE / "modkit.json")["pools"]["SONG"]
    seen = set(pool["reserved"])
    for low, high in pool["occupied"]:
        seen.update(range(low, high + 1))
    keys = set()
    for where, fields in _lines(roster):
        require(len(fields) == 4, f"{where} 歌单应有四列")
        slot, key, revision, mask = fields
        number = _decimal(slot, where, pool["max"], pool["min"])
        require(number not in seen, f"{where} 重复号、官方号或保留号")
        require(key not in keys and re.fullmatch("[a-z0-9_-]+/pv-[0-9]+", key), f"{where} 成绩键重复或不合法")
        require(re.fullmatch("[0-9a-f]{64}", revision) and mask in ("0", "1", "2", "3"), f"{where} 修订或掩码错误")
        seen.add(number)
        keys.add(key)
    used = set()
    for where, fields in _lines(names):
        require(len(fields) == 3 and fields[0] in ("1", "2"), f"{where} 名字表格式错误")
        category = fields[0]
        slot = _decimal(fields[1], where, 1023, 1) if category == "1" else _decimal(fields[1], where, 1535)
        require((category, slot) not in used, f"{where} 同类运行号重复")
        used.add((category, slot))
    extra = False
    for where, fields in _lines(font):
        if fields[0] == "cell":
            require(not extra and len(fields) == 5, f"{where} 字格顺序或列数有误")
            require(all(_decimal(v, where, 4056) % 4 == 0 for v in fields[1:]), f"{where} 字格未按 4 对齐")
        else:
            require(len(fields) == 2 and fields[0] == "extra" and re.fullmatch("[0-9a-f]{1,4}", fields[1]),
                    f"{where} 补字格式错误")
            extra = True


def zip_name(raw, utf8):
    if utf8:
        return raw.decode("utf-8")
    try:
        japanese = raw.decode("cp932")
    except UnicodeDecodeError:
        return raw.decode("gbk")
    if re.search("[\uff61-\uff9f\ue000-\uf8ff]", japanese):
        try:
            return raw.decode("gbk")
        except UnicodeDecodeError:
            pass
    return japanese


def winners(order, enabled, available):
    """每个原号只看自上而下第一份已启用的有效记录。"""
    picked = {}
    for name in order:
        if name in enabled:
            for original in available[name]:
                picked.setdefault(original, name)
    return picked


def order_cases():
    valid = {"甲": (820, 821), "乙": (820, 822), "丙": (821, 822, 823)}
    for names in itertools.permutations(valid):
        for mask in range(8):
            enabled = "".join(k for i, k in enumerate(valid) if mask >> i & 1)
            picked = winners(names, enabled, valid)
            yield "".join(names), enabled, {n: picked.get(n) for n in range(820, 824)}


def percentile(samples):
    require(len(samples) == 20 and all(type(v) in (int, float) and math.isfinite(v) and v >= 0 for v in samples),
            "应有 20 个有效的毫秒数")
    p95 = sorted(samples)[18]
    require(p95 <= 300, f"300 个包从开关到列表 p95 为 {p95:.3f} ms，超过 300 ms")
    return p95


SOURCES = {
    # 原号、谱面、影片、DLL、photo_print 文件数。另按 R08 对全量相对路径逐项比对。
    "For The Sky mod": (1, 4, 1, 0, 0),
    "Hyperbole Song Pack": (6, 6, 6, 0, 0),
    "Restore Cut Songs": (3, 12, 0, 1, 3),
}


def _digest(path):
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def _identity(folder):
    doc = tomllib.loads((folder / "config.toml").read_text("utf-8-sig"))
    require(doc.get("include") == ["."] and doc.get("enabled") is not False, "样本的根或初始开关已变")
    name = doc.get("name") or unicodedata.normalize("NFC", folder.name)
    text = str(doc.get("id") or f"{name}\0{doc.get('author') or ''}")
    prefix = "-".join(re.findall("[a-z0-9]+", text.lower()))[:32] or "pack"
    return "mods-" + prefix + "-" + hashlib.sha256(text.encode()).hexdigest()[:8]


def _charts(folder, pack):
    # 三份指定样本都只有一个普通根。只取表中指向原谱的行，不向内核询问如何选歌。
    lines = (folder / "rom/mod_pv_db.txt").read_text("utf-8-sig")
    fields = dict(re.findall(r"^pv_([^=\n]+)=(.*)$", lines, re.M))
    grouped = {}
    for field, source in fields.items():
        match = re.fullmatch(r"(\d+)\.difficulty\.(easy|normal|hard|extreme)\.[0-9]+\.script_file_name", field)
        if not match:
            continue
        require(re.fullmatch(r"rom/script/[^/\\:]+\.dsc", source), "样本谱面路径不合约定")
        edition = int(fields[field.removesuffix("script_file_name") + "edition"])
        require(edition in (0, 1), "样本谱面版次已变")
        grouped.setdefault(int(match[1]), []).append([match[2], edition, _digest(folder / source)])
    expected = {}
    for original, charts in grouped.items():
        canonical = json.dumps(sorted(charts), separators=(",", ":"))
        key = f"{pack}-{original}/pv-{original}"
        mask = sum(1 << version for level, version, _ in charts if level == "extreme")
        expected[original] = (key, hashlib.sha256(canonical.encode()).hexdigest(), str(mask))
    return expected, sum(map(len, grouped.values()))


def _files(folder):
    return {p.relative_to(folder).as_posix(): p for p in folder.rglob("*") if p.is_file()}


def _omitted(path):
    parts = path.lower().split("/")
    return parts[-1].endswith(".dll") or bool(set(parts[:-1]) & {"osage_play_data", "photo_print", "logs"})


def originals(library, source, pack):
    """按来源原相对路径核对 R08 记录、原件、换封装成品和每项空间。"""
    doc = _read_json(library / "Packs" / pack / "pack.json")
    require(re.fullmatch("[0-9a-f]{64}", doc["input"]), "包记录缺输入摘要")
    payload = library / "files" / doc["input"]
    index = payload / "index.json"
    entries = _read_json(index)
    require(hashlib.sha256(index.read_bytes().removesuffix(b"\n")).hexdigest() == doc["input"], "原件索引摘要不符")
    before, after = _files(source), _files(payload / "data")
    omitted = {path for path in before if _omitted(path)}
    require(set(before) - omitted == entries.keys() == after.keys(), "原件、文件索引和库内数据不一致")
    require(set(doc["omitted"]) == omitted, "未收项目清单不符")
    total = movies = 0
    for i, (name, entry) in enumerate(entries.items(), 1):
        actual = after[name]
        size, digest = actual.stat().st_size, _digest(actual)
        require(entry["bytes"] == size and entry["sha256"] == digest, f"库内第 {i} 件的字节数或摘要不符")
        old_size, old_hash = before[name].stat().st_size, _digest(before[name])
        if actual.suffix.lower() in (".mp4", ".usm"):
            movies += 1
            require(entry.get("originalBytes") == old_size and entry.get("originalSha256") == old_hash,
                    f"第 {i} 件影片的原件记录不符")
            require(("movie" in entry) != ("movieError" in entry), f"第 {i} 件影片没有明确的处理结果")
            if "movie" in entry:
                require(size > 0, "换封装影片为空")
                if actual.suffix.lower() == ".usm":
                    require(old_hash != digest, "影片换封装后仍为原件")
        if "movie" not in entry:
            require((old_size, old_hash) == (size, digest), f"第 {i} 件原始内容被修改")
        total += max(old_size, size)
    require(doc["bytes"] == total, "原件与影片空间总量不符")
    return len(entries), movies, omitted


class DeviceError(ValueError):
    """仅记设备错误码和已知的格式分类，不输出包内文本。"""

    def __init__(self, operation, error):
        names = ("封面图的格式不认识", "unobserved header", "TARGET geometry outside observed range",
                 "TARGET_FLYING_TIME outside observed range")
        matched = [name for name in names if name in error["message"]]
        super().__init__(f"{operation} 内核报错 {error['code']}，{'、'.join(matched) or '其他原因'}")


class Kit:
    """Linux 进程内保持同一个已编译内核，每次操作仍重读磁盘上的库。"""

    def __init__(self):
        lib = config.ROOT / "private/build/modkit/linux/release/libPJDKit.so"
        self.lib = ctypes.CDLL(str(lib))
        self.lib.pjd_call.argtypes = [ctypes.c_char_p, ctypes.c_char_p] + [ctypes.c_void_p] * 3
        self.lib.pjd_call.restype = ctypes.c_void_p
        self.lib.pjd_free.argtypes = [ctypes.c_void_p]
        self.lib.pjd_free.restype = None
        self.lib.pjd_kit_version.restype = ctypes.c_char_p
        self.version = self.lib.pjd_kit_version().decode("ascii")
        # Ubuntu 的 python3 不是 PIE，主线程的堆在低地址，Swift 6.4.4 处理超过 64 字节的非 ASCII 串会越界。
        # 新线程的堆在高地址，内核都在同一个线程里调用。
        self.thread = ThreadPoolExecutor(1)

    def call(self, operation, **request):
        payload = json.dumps(request, default=os.fspath, ensure_ascii=False).encode()
        response = self.thread.submit(self._answer, operation, payload).result()
        if set(response) != {"ok"}:
            # 真实来源的异常消息可能含包内原文或机器路径，不写入测试报告。
            raise DeviceError(operation, response["error"])
        return response["ok"]

    def _answer(self, operation, payload):
        result = self.lib.pjd_call(f"device-{operation}".encode(), payload, None, None, None)
        require(result, f"{operation} 内核没有返回应答")
        try:
            return json.loads(ctypes.string_at(result))
        finally:
            self.lib.pjd_free(result)


def _perform(call, source, work):
    options = dict(source=source, imported="2026-01-01T00:00:00Z",
                   available=shutil.disk_usage(work).free, media=work / "media")
    return call("import", **options)


def benchmark(call, work, base):
    # 只从底取可替换目录的路径名。300 件内容全自制，均可生效，预览须处理每一件。
    files = _read_json(base / "files/assets.json")["files"]
    names = sorted(p for p in files if re.fullmatch(r"light_param/[a-zA-Z0-9_-]+\.txt", p, re.I))[:300]
    require(len(set(names)) == 300, "找不到 300 个不同的可替换目标")
    ids = []
    for start, stop in ((0, 65), (65, 300)):
        source = work / f"自制-{stop}"
        for index in range(start, stop):
            folder = source / f"demo-{index:03d}"
            folder.mkdir(parents=True)
            (folder / "config.toml").write_text(f'name="demo {index}"\ninclude=["."]\n', "utf-8")
            target = folder / "rom" / names[index]
            target.parent.mkdir(parents=True)
            target.write_text(f"demo={index}\n", "utf-8")
            ids.append(_identity(folder))
        answer = _perform(call, source, work)
        require(len(answer["packs"]) == stop - start and all(p["result"] == "imported" for p in answer["packs"]),
                f"第 {stop} 份前有包未导入")
        packs = call("list")["packs"]
        require([p["id"] for p in packs] == ids and all(p["enabled"] for p in packs), f"{stop} 份初始列表不符")
        require(all(len(p["resources"]) == 1 for p in packs)
                and [p["resources"][0]["path"] for p in packs] == names[:stop], f"没有依次收下 {stop} 份自制资源")
        if stop == 65:
            folder = _published(call, work / "mods", base, ids)
            rows = _read_map(folder)
            require(len(rows) == 65, "65 份资源没有全部进入单一结果")
            for index, pack in enumerate(packs):
                name = names[index]
                path, _ = rows["/rom_switch_dlc/dlc_patch/rom/" + name]
                original = work / "mods/files" / pack["input"] / "data/rom" / name
                require(path == original and path.read_bytes() == f"demo={index}\n".encode(),
                        f"第 {index + 1} 份自制资源路径或字节错误")
            print("65 个可用包一次应用，单一结果、65 条映射、原件路径和字节全部通过", flush=True)
    samples = []
    for i in range(20):
        enabled = i % 2 == 1
        start = time.perf_counter_ns()
        call("enable" if enabled else "disable", id=ids[149])
        current = call("list")["packs"]
        samples.append((time.perf_counter_ns() - start) / 1e6)
        require([p["id"] for p in current] == ids and
                all(p["enabled"] is (enabled if j == 149 else True) for j, p in enumerate(current)),
                f"第 {i + 1} 次切换后列表不符")
    fs = subprocess.check_output(["findmnt", "-n", "-o", "FSTYPE", "-T", work], text=True).strip()
    print(f"仅电脑，WSL Linux 优化库，文件系统 {fs}，20 次毫秒 {samples}", flush=True)
    print(f"300 包开关到取得列表 p95 {percentile(samples):.3f} 毫秒")
    return samples


def _pack(call, name, enabled):
    rows = call("list")["packs"]
    require(len(rows) == 1 and rows[0]["id"] == name and rows[0]["enabled"] is enabled, "包名单或开关不符")
    return rows[0]


def _published(call, library, base, selected):
    result = call("apply", mounted=[])
    path = result.get("result")
    require(isinstance(path, str) and re.fullmatch(r"applied/[0-9]+/result\.json", path),
            "应用应答未指定本次 result.json")
    require(_read_json(library / "current")["result"] == path, "应用应答与当前结果不一致")
    folder = (library / path).parent
    verify(folder, base.name, selected)
    require(call("list")["pending"] is False, "刚应用完仍有待用更改")
    return folder


def _result_bytes(library):
    return {(library / "current").name: _digest(library / "current"),
            **{name: _digest(file) for name, file in _files(library / "applied").items()}}


def real_case(call, source, work, base, import_only):
    """独立空库。成功应答、列表、原件和发布结果分别检查。"""
    library = work / "mods"
    pack = _identity(source)
    expected, count = _charts(source, pack)
    require(not call("list")["packs"], "初始库应为空")
    if not import_only:
        prior = _published(call, library, base, [])
        before = _result_bytes(library)
    answer = _perform(call, source, work)
    reports = answer["packs"]
    require(answer.get("rejected") is None and len(reports) == 1 and reports[0]["result"] == "imported"
            and reports[0]["id"] == pack, "输入没有成为预期的独立包")
    current = _pack(call, pack, True)
    songs = current["songs"]
    require(len(songs) == len(expected) and {s["original"] for s in songs} == expected.keys(),
            f"原号数不符，预期 {len(expected)}，实际 {len(songs)}")
    for row in songs:
        key, revision, _ = expected[row["original"]]
        require(row["status"] == "ok" and key.startswith(row["id"] + "/") and row["revision"] == revision,
                "样本中有歌曲未收下，或身份、原始谱面修订不符")
    retained, movies, omitted = originals(library, source, pack)
    dlls = sum(path.lower().endswith(".dll") for path in omitted)
    photos = sum("photo_print" in path.lower().split("/")[:-1] for path in omitted)
    require((len(songs), count, movies, dlls, photos) == SOURCES[source.name], "样本原号、谱、影片或排除数已变")
    if import_only:
        require(not (library / "applied").exists(), "首次导入已经发布应用结果")
    else:
        require(_result_bytes(library) == before, "导入改变了上次应用的内容")
    print(f"{source.name} 核对 {len(songs)} 首、{count} 谱、保留 {retained} 件、影片 {movies}、"
          f"排除 {len(omitted)}", flush=True)
    published, failure = None, None
    if not import_only:
        try:
            published = _published(call, library, base, [pack])
            roster = {tuple(row[1:]) for _, row in _lines(published / TABLES[0])}
            require(roster == set(expected.values()), "实际歌单的身份、整曲修订或极限掩码不符")
        except DeviceError as error:
            # 仍检查失败后能否停用和删除，但原始应用失败必须保留为失败。
            failure = error
            print(f"{source.name} 首次带包应用失败，{error}", flush=True)
            require(_result_bytes(library) == before and call("list")["pending"] is True,
                    "失败后上次结果被改变或待用状态丢失")
            verify(prior, base.name, [])
            print("上次结果、当前指针和未应用状态均保留", flush=True)
        require(originals(library, source, pack) == (retained, movies, omitted), "应用后原件或索引改变")
    call("disable", id=pack)
    _pack(call, pack, False)
    if not import_only:
        if published:
            verify(published, base.name, [pack])
        off = _published(call, library, base, [])
        disabled = _result_bytes(library)
        empty = {name: path.read_bytes() for name, path in _files(off).items()}
    else:
        call("enable", id=pack)
        _pack(call, pack, True)
    call("delete", id=pack)
    require(not call("list")["packs"], "删除后名单仍有包")
    if not import_only:
        require(_result_bytes(library) == disabled, "删除改变了上次应用的内容")
        removed = _published(call, library, base, [])
        require(empty == {name: path.read_bytes() for name, path in _files(removed).items()},
                "停用与删除后的空方案字节不同")
        print("复核全量原件、停用空应用、删除后空应用和两份空结果实物通过", flush=True)
    if failure:
        raise failure
    print("导入、列包、停用、启用、删除通过" if import_only else "导入、应用、停用、空方案和删除后重应用通过")


def _worker(request):
    kit = Kit()
    require(kit.version == request["kit"], "优化版内核与要验证的源码摘要不同")
    # 数据库放在 Linux 的私有临时目录。启动、做底和导入均不计入开关到列表的时间。
    with tempfile.TemporaryDirectory(prefix="pjdfa-k5-") as temp:
        private = Path(temp) / "private"
        private.mkdir()
        result = kit.call("base", images=request["images"], profile=config.PROFILE, kit=kit.version,
                          selected=request["selected"], out=private)
        base = private / result["key"]
        for case in request["cases"]:
            with tempfile.TemporaryDirectory(dir=private) as path:
                work = Path(path)
                library = work / "mods"
                library.mkdir()
                (work / "media").mkdir()

                def call(operation, **fields):
                    return kit.call(operation, mods=library, base=base, **fields)

                if case == "benchmark":
                    benchmark(call, work, base)
                else:
                    require(case in SOURCES, "未登记的样本")
                    real_case(call, Path(request["mods"]) / case, work, base, request["import_only"])


def kernel_request(cfg, *, with_mods):
    from pjd import inputs, modkit
    from pjd.toolchain import wsl_command

    def linux(path):
        return subprocess.check_output(wsl_command(cfg.tools, "wslpath", "-a", path.as_posix()),
                                       encoding="utf-8", timeout=10).strip()

    selected = [r["name"] for r in inputs.image_rows(cfg.profile) if r["name"] != "romfs"]
    version = modkit.kernel_digest(cfg)
    library = cfg.build / "modkit/linux/release/libPJDKit.so"
    if not library.is_file() or version.encode() + b"\0" not in library.read_bytes():
        modkit.build(cfg, False, True, "PJDKit")
    payload = dict(images=linux(cfg.images), mods=linux(cfg.mods) if with_mods else "", selected=selected, kit=version)
    runtime = cfg.executable("swift").parent.parent / "lib/swift/linux"
    return payload, wsl_command(cfg.tools, "env", f"LD_LIBRARY_PATH={runtime}", "python3", "-B", "-m")


def kernel_check(cfg, cases, *, import_only=False):
    payload, args = kernel_request(cfg, with_mods=cases != ["benchmark"])
    payload["import_only"] = import_only
    command = [*args, "pjd.library_check", "_worker"]
    failed = []
    for case in cases:
        data = json.dumps(dict(payload, cases=[case])).encode()
        if subprocess.run(command, cwd=cfg.root, input=data, timeout=180).returncode:
            failed.append(case)
    require(not failed, f"库验收失败 {failed}")


def fixtures(directory: Path):
    """直接读 Swift 发布后的自制结果。期望的名称、字节和落点只取自先行用例。"""
    def folder(case):
        return directory / case / "applied/7"

    def verify_bytes(case, selected, entries):
        target = folder(case)
        rows = verify(target, "K", selected)
        require(list(rows) == sorted(entries, key=str.encode), f"{case} 游戏路径与预期不符")
        for game, (relative, content) in entries.items():
            actual, size = rows[game]
            require(actual == (target / relative).resolve() and size == len(content)
                    and actual.read_bytes() == content, f"{case} 目标、大小或字节不同 {game}")

    ids = [f"pack-{i}" for i in range(65)]
    verify_bytes("one", ids, {f"/rom/light_param/m{i}.txt": (f"../../files/{i}/data/key", bytes([i]))
                              for i in range(65)})
    verify_bytes("map", ["甲"], {"/a-b": ("../../files/abc", b"abc"), "/a.b": ("out/a.b", b""),
                                "/a/key": ("out/a/key", b"12345")})
    cached = ("../../cache/one/movie", bytes([7, 8, 9]))
    verify_bytes("relative", ["甲"], {"/rom/字.bin": ("../../files/id/data/字.bin", bytes([3, 4])),
                                     "/rom/C": ("out/rom/C", bytes([6])), "/rom/a": cached, "/rom/b": cached})
    verify_bytes("large", ["甲"], {"/rom/large": ("../../files/id/data/large", b"V" * (8 << 20)),
                                  "/rom/merged": ("out/rom/merged", bytes([1, 2]))})
    verify_bytes("result", ["乙", "甲"], {"/rom/a": ("../../files/a", bytes([3])),
                                        "/rom/b": ("out/rom/b", bytes([5, 6]))})
    demo = (b"1369\tmods-demo-alice-8ce45ac7-1369/pv-1369\t"
            b"e9f272ab37845220ee974babaa9e85006b429b8e1af51acafc7136782e2fa818\t0\n")
    require((folder("result") / TABLES[0]).read_bytes() == demo and
            (folder("result") / TABLES[1]).read_bytes() == "1\t769\t春风\n".encode() and
            (folder("result") / TABLES[2]).read_bytes() == b"", "固定歌单、名字或补字表与预期不同")
    verify_bytes("empty", [], {})
    require((folder("conflict") / "result.json").read_bytes() == b"old", "路径冲突后上次结果改变")
    print("独立核对 6 份 Swift 应用结果、76 条映射和路径冲突前的旧结果通过")


def fixed_cases():
    path = config.ROOT / "tests/LibraryCases.tsv"
    rows = list(_lines(path))
    require(rows and rows[0][1] == ["id", "phase", "shard", "rules", "input", "expected"], "先行期望表头不符")
    names = set()
    shards = Counter()
    for where, fields in rows[1:]:
        require(len(fields) == 6 and fields[0] not in names, f"{where} 缺列或编号重复")
        names.add(fields[0])
        shards[fields[1], fields[2]] += 1
    require(shards == {("甲", "收包"): 44, ("乙", "方案"): 5, ("乙", "次序"): 5,
                       ("乙", "同号"): 4, ("乙", "应用"): 23}, "期望表的 81 项分片不完整")
    suite = unittest.defaultTestLoader.loadTestsFromName("tests.test_library_check")
    require(unittest.TextTestRunner().run(suite).wasSuccessful(), "Python 库验证用例失败")
    print("81 条固定期望，独立模型 48 种次序和开关、192 个原号判断，路径表及结果自制用例通过")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action")
    commands.add_parser("fixtures").add_argument("directory", type=Path)
    check = commands.add_parser("verify")
    check.add_argument("folder", type=Path)
    check.add_argument("--base", required=True)
    check.add_argument("--pack", action="append", default=[])
    real = commands.add_parser("real")
    real.add_argument("--source", choices=SOURCES)
    real.add_argument("--import-only", action="store_true")
    commands.add_parser("benchmark")
    commands.add_parser("_worker", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.action is None:
        fixed_cases()
    elif args.action == "fixtures":
        fixtures(args.directory)
    elif args.action == "verify":
        rows = verify(args.folder, args.base, args.pack)
        print(f"三张表、结果清单和 {len(rows)} 个映射实物通过核对")
    elif args.action == "_worker":
        _worker(json.load(sys.stdin))
    else:
        cfg = config.load()
        if args.action == "benchmark":
            kernel_check(cfg, ["benchmark"])
        else:
            kernel_check(cfg, [args.source] if args.source else list(SOURCES), import_only=args.import_only)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    main()
