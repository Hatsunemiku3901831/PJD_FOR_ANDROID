"""D4 电脑端生成和回读，库、应答和验收素材仅留 private。"""

import argparse
import json
import subprocess
import time
from pathlib import Path

from pjd import config, modules, scenes, showcase_lab
from pjd.toolchain import wsl_command
from pjd.work_verify import require
from tests import stress_cases
from tools import pack_bad, packs


def prepare(cfg):
    lab = cfg.root / "private/lab/D4" / str(time.time_ns())
    source = lab / "samples"
    source.mkdir(parents=True)
    print(lab, flush=True)
    cases = stress_cases.create(cfg, source)
    tone = pack_bad.fixture(cfg, "MediaTests.swift", "sine")
    for name in ("good", "recovery"):
        stress_cases.write(source / f"{name}.zip", name, tone)
    executable, stock = showcase_lab.original(cfg)
    scratch = packs.workspace(cfg).rsplit("/", 1)[0] + "/D4/" + lab.name
    modules.transfer(cfg, source, scratch)
    request = dict(cases=cases, lab=lab.relative_to(cfg.root).as_posix(), work=scratch + "/work",
                   sources=scratch + "/samples", exe=executable, base=scenes.stage_base(cfg, stock, scratch))
    packs.store(lab / "input.json", request)
    subprocess.run(wsl_command(cfg.tools, "python3", "-B", "-m", "pjd.stress_worker"),
                   cwd=cfg.root, input=json.dumps(request).encode(), check=True, timeout=1500)
    return lab


def check(lab):
    def load(name):
        return json.loads((lab / (name + ".json")).read_bytes())

    for row in load("input")["cases"]:
        if "path" not in row:
            continue
        key = row["case"]
        result, state = load(key + "-import"), load(key + "-state")
        require(not state["outside"] and not state["tmp"], f"{key} 遗留临时文件或写到包外")
        if row["result"] in ("unchanged", "space"):
            require(state["unchanged"] and state["recovered"], f"{key} 原库变化或没法继续导入")
            if key == "small":
                error = result["error"]
                require(error["code"] == "space" and "需要 2102913 字节，可用 1048576 字节" in error["message"],
                        "空间预检没有报告实际字节数")
            else:
                reject = result["ok"]
                detail = "sample.7z.001" if key == "volumes" else row["detail"]
                require(not reject["packs"] and detail in reject["rejected"], f"{key} 拒绝原因不符")
        else:
            item, = result["ok"]["packs"]
            require(item["result"] == "imported", f"{key} 应收包")
            songs = item["songs"]
            if key == "chart":
                song, = songs
                require(song["status"] == "ok" and {c["difficulty"] for c in song["charts"].values()} ==
                        {"easy", "normal", "extreme"} and any("困难" in n and "不完整" in n for n in song["pv"]["charts"]),
                        "坏谱未指出档位、内容，或影响其他档")
            elif key == "audio":
                require([(s["original"], s["status"]) for s in songs] == [(20000, "rejected"), (20001, "ok")]
                        and "主音轨损坏" in songs[0]["reason"], "主音轨拒收范围或说明不符")
            else:
                overflow(load(key + "-manager")["ok"], state["repeat"])
        print(key, "通过", state["seconds"], "秒", state["peak"], "KiB")
    print("以上为电脑命令行结果。加密和分卷的界面提示另核，写满、中断和取消另跑。")


def overflow(listing, repeat):
    from tools.pack_verify import ordinary_slots

    pack, = listing["packs"]
    songs = pack["songs"]
    kept = [s for s in songs if s["status"] == "ok"]
    waiting = [s for s in songs if s["status"] == "deferred"]
    require(len(songs) == 600 and listing["shortage"] == 15 and repeat, "600 首的余量或两次结果不一致")
    require([s["original"] for s in kept] == list(range(20000, 20585))
            and {s["slot"] for s in kept} == ordinary_slots(), "普通号池或发号顺序错误")
    require([s["original"] for s in waiting] == list(range(20585, 20600))
            and all(s["slot"] is None and "曲号用完" in s["reason"] for s in waiting),
            "待用清单、曲号或提示错误")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", type=Path, help="指定上一次的样本目录，仅回读")
    args = parser.parse_args()
    check(args.check or prepare(config.load()))


if __name__ == "__main__":
    main()
