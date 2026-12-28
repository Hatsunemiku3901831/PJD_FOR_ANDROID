"""运行上游改写器，按生成处的来源记录编制配方，并同直接输出逐字节比较。"""

import json
import os
import struct
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256

from pjd import config, inputs, recipe
from pjd.hooks import observations, write_hooks
from pjd.runtime import DM


def rewrite(path, work, *, patches=(), hooks=None):
    """每个模块独立工作目录。只使用调用方明确传入的改写和观察门。"""
    work.mkdir(parents=True, exist_ok=True)
    origins = work / "origins.json"
    env = dict(os.environ, DM_TARGET="android", PYTHONUTF8="1", EXT_RECIPE=str(origins),
               EXT_HOOKS=str(hooks or ""), DM_PATCHES_EXTRA=os.pathsep.join(map(str, patches)))
    command = [sys.executable, "-B", DM / "tools/patch_nso.py", path, work, path.name]
    result = subprocess.run(command, env=env, capture_output=True, timeout=120)
    if result.returncode:
        raise ValueError(f"{path.name} 改写失败，{result.stderr.decode('utf-8', 'replace').strip()}")
    raw = path.read_bytes()
    files = tuple((work / f"{path.name}.{name}").read_bytes() for name in recipe.FILES)
    trace = json.loads(origins.read_text("utf-8"))
    data = encode(raw, files, trace)
    for name, actual, expected in zip(recipe.FILES, recipe.apply(raw, data), files):
        if actual != expected:
            raise ValueError(f"{path.name}.{name} 套用结果与改写器输出不一致")
    return data


def encode(raw, files, origins):
    source = recipe.unpack_nso(raw)
    patched = files[0]
    contents = bytearray(recipe.HEADER.pack(recipe.MAGIC, recipe.VERSION, sha256(raw).digest(), raw[64:80]))
    _section(contents, patched, _records(source, patched, *origins))
    for table in files[1:]:
        _section(contents, table, [_literal(table)] if table else [])
    return bytes(contents)


def _section(contents, output, records):
    blocks = list(records)
    contents.extend(recipe.SECTION.pack(len(output), len(blocks), sha256(output).digest()))
    contents.extend(b"".join(blocks))


def _literal(value):
    return recipe.RECORD.pack(recipe.LITERAL, len(value)) + value


def _from_source(source, start, value):
    original = source[start:start + len(value)]
    if original == value:
        return struct.pack("<BII", recipe.COPY, len(value), start)
    if len(value) != 4 or len(original) != 4:
        raise ValueError(f"来源 {start:#x} 长 {len(value)} 的片段与原文不同，异或只允许一个字")
    word = int.from_bytes(original, "little")
    mask = word ^ int.from_bytes(value, "little")
    recipe.verify_xor(word, mask, start)
    return struct.pack("<BIII", recipe.XOR, 4, start, mask)


def _records(source, patched, direct, moved, patch_size):
    # 原位改写之间的字节来自原段。空洞、补零和 emit 生成的字属于字面数据。
    cursor = 0
    for target, size, start in direct:
        if target < cursor or target + size > len(source):
            raise ValueError(f"原位改写 {target:#x} 覆盖其他记录或越界")
        if cursor < target:
            yield struct.pack("<BII", recipe.COPY, target - cursor, cursor)
        value = patched[target:target + size]
        yield _literal(value) if start is None else _from_source(source, start, value)
        cursor = target + size
    if cursor < len(source):
        yield struct.pack("<BII", recipe.COPY, len(source) - cursor, cursor)
    cursor = len(source)
    base = len(patched) - patch_size
    if base < cursor or any(patched[cursor:base]):
        raise ValueError(f"改写区前 {cursor:#x} 到 {base:#x} 存在未登记内容")
    for offset, start in moved:
        target = base + offset
        if not cursor <= target <= len(patched) - 4:
            raise ValueError(f"搬移位置 {target:#x} 重叠或越界")
        if cursor < target:
            yield _literal(patched[cursor:target])
        yield _from_source(source, start, patched[target:target + 4])
        cursor = target + 4
    if cursor < len(patched):
        yield _literal(patched[cursor:])


def module_names(profile):
    lines = (profile / "game.tsv").read_text("utf-8").splitlines()
    return next(line.split("\t")[1].split() for line in lines if line.startswith("modules\t"))


def generate(cfg, work, *, extra_patches=(), hooks=None, repeat=False):
    """按配置并行生成五个模块。全部核对成功以后才让上层发布。"""
    inputs.verify_exefs(cfg.exefs, cfg.profile)
    if hooks is None:
        work.mkdir(parents=True, exist_ok=True)
        hooks = work / "hooks.json"
        table = cfg.profile / "hooks-android.tsv"
        events = list(observations(table, {"play-events"}))
        if sorted(row.number for row in events) != [279, 535, 791]:
            raise ValueError(f"{table} 演奏事件应为 279、535、791")
        write_hooks(hooks, (cfg.exefs / "main").read_bytes()[64:80].hex(), events)
    names = module_names(cfg.profile)
    patches = [cfg.profile / "patches.py", *extra_patches]

    def module(name):
        path = cfg.exefs / name
        data = rewrite(path, work / name, patches=patches, hooks=hooks)
        if repeat and data != rewrite(path, work / "repeat" / name, patches=patches, hooks=hooks):
            raise ValueError(f"{name} 两次生成的配方不一致")
        return name, (path.read_bytes(), data)

    with ThreadPoolExecutor(max_workers=len(names)) as pool:
        return dict(pool.map(module, names))


def main():
    from pjd.recipe_check import audit

    cfg = config.load()
    out = cfg.build / "recipe"
    results = generate(cfg, out / "direct", repeat=True)
    pairs = audit(results)
    for name, (raw, data) in results.items():
        (out / f"{name}.recipe").write_bytes(data)
        binary, _, _ = recipe.apply(raw, data)
        counts = [[0, 0] for _ in range(3)]
        for _, _, blocks in recipe.parse(data):
            for kind, size, _, _ in blocks:
                counts[kind-1][0] += 1
                counts[kind-1][1] += size
        print(name, "记录数和字节数", counts, "配方", len(data), "输出", len(binary), sha256(binary).hexdigest())
    print(f"两字巧合共 {len(pairs)} 处")
    for name, offset, other, source in pairs:
        print(f"{name}+{offset:#x} 和 {other}+{source:#x}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    main()
