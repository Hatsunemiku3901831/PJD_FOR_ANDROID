"""成绩版面从随附配置生成。只有复核官方难度时才访问本机输入。"""

import json
import re
from collections import defaultdict

from pjd import config, hooks, inputs


def official(profile):
    path = profile / "official-charts.tsv"
    lines = path.read_text("utf-8").splitlines()
    if not lines or lines[0] != "pv\textreme\textra":
        raise ValueError(f"{path}:1 表头有误")
    charts = {}
    for line, row in enumerate(lines[1:], 2):
        if not re.fullmatch(r"[1-9]\d{0,2}\t[01]\t[01]", row):
            raise ValueError(f"{path}:{line} 应为曲号和两位难度")
        pv, extreme, extra = map(int, row.split("\t"))
        if pv in charts:
            raise ValueError(f"{path}:{line} 重复曲号 {pv}")
        charts[pv] = (extreme, extra)
    if list(charts) != sorted(occupied(profile)):
        raise ValueError(f"{path} 曲号与官方号池或次序不符")
    _, hard, extra = json.loads((profile / "content-lock.json").read_bytes())["charts"]
    if tuple(map(sum, zip(*charts.values()))) != (hard, extra) or any(charts[p] != (0, 0) for p in (700, 701)):
        raise ValueError(f"{path} 官方难度总数或教学曲不符")
    return charts


def occupied(profile):
    pool = json.loads((profile / "modkit.json").read_bytes())["pools"]["SONG"]
    return {pv for low, high in pool["occupied"] for pv in range(low, high + 1)}


def header(profile):
    charts = official(profile)
    maximum = json.loads((profile / "modkit.json").read_bytes())["pools"]["SONG"]["max"]
    build = json.loads((profile / "content-lock.json").read_bytes())["build"]
    address, = (row.offset for row in hooks.rows(profile / "hooks.tsv")
                if row.kind == "data" and row.feature == "song-limit")
    # 0 同时是无极限谱的官方歌和空号的掩码。占号另记，不能只看掩码。
    masks = ",".join(f"[{pv}]={a + 2*b}" for pv, (a, b) in charts.items())
    ids = ",".join(f"[{pv}]=1" for pv in charts)
    return (f'#pragma once\n#define PJD_SCORE_BUILD "{build[:32]}"\n#define PJD_SCORE_OFFSET {address:#x}\n'
            f'#define PJD_PV_MAX {maximum}\n'
            f'static const unsigned char pjd_official[PJD_PV_MAX + 1] = {{{ids}}};\n'
            f'static const unsigned char pjd_editions[PJD_PV_MAX + 1] = {{{masks}}};\n')


def extract(cfg):
    """核对全部日版声明和实物。同一首可能在两表出现，至少一份有谱。"""
    sources = inputs.romfs_sources(cfg, inputs.image_rows(cfg.profile))
    charts, scripts, tables = {}, set(), 0
    for name, root in sources.items():
        pattern = "rom_switch/rom/pv_db.txt" if name == "romfs" else "rom_switch_dlc/*/rom/*_pv_db.txt"
        for path in root.glob(pattern):
            tables += 1
            folders = [path.parents[1]] if name != "romfs" else [root, *root.glob("rom_*")]
            for pv, edition, version, script in declarations(path):
                key = pv, edition
                if charts.setdefault(key, (version, script)) != (version, script):
                    raise ValueError(f"{path} 第 {pv} 首版次 {edition} 冲突")
                if any((folder / script).is_file() for folder in folders):
                    scripts.add(key)
    counts = [tables, *(sum(ed == i for _, ed in scripts) for i in range(2))]
    if scripts != charts.keys() or counts != json.loads((cfg.profile / "content-lock.json").read_bytes())["charts"]:
        raise ValueError(f"官方谱面数 {counts} 或声明不符，缺少 {charts.keys() - scripts}")
    return "pv\textreme\textra\n" + "".join(f"{pv}\t{int((pv, 0) in scripts)}\t{int((pv, 1) in scripts)}\n"
                                             for pv in sorted(occupied(cfg.profile)))


def declarations(path):
    fields = defaultdict(dict)
    for line in path.read_text("utf-8-sig").splitlines():
        m = re.fullmatch(r"pv_(\d+)\.difficulty\.extreme\.(.*?)=(.*)", line)
        if m and int(m[1]) not in (700, 701):
            fields[int(m[1])][m[2]] = m[3]
    for pv, values in fields.items():
        for i in range(int(values["length"])):
            yield pv, int(values[f"{i}.edition"]), values[f"{i}.version"], values[f"{i}.script_file_name"]


if __name__ == "__main__":
    cfg = config.load()
    if extract(cfg).encode() != (cfg.profile / "official-charts.tsv").read_bytes():
        raise SystemExit("官方难度表与实际输入有差异")
    print(f"核对 {len(official(cfg.profile))} 个官方曲号通过")
