"""逐次执行同一组管理操作。电脑独立做底、执行 pjdmod、回读两个库并核对文件。"""

import json
import time
from pathlib import Path
from zipfile import ZipFile, ZipInfo

from pjd import base, inputs, kit_check, manifest, play, play_device, work_fixture, work_verify
from pjd.apk import PACKAGE
from pjd.manager_probe import MODS, ROOT, Probe
from pjd.work_probe import wait_for
from pjd.work_verify import require

# 自制包显式 id 分别为 m2a、m2b，尾码按身份文档从原文独立算出。
PACK_A = "mods-m2a-2af50690"
PACK_B = "mods-m2b-540b60dd"
IMPORTED = "2026-12-29T00:00:00Z"


def steps():
    yield "device-import", dict(source="m2a.zip", imported=IMPORTED)
    yield "device-import", dict(source="m2b.zip", imported=IMPORTED)
    yield "device-disable", dict(id=PACK_A)
    yield "device-enable", dict(id=PACK_A)
    yield "device-order", dict(order=[PACK_B, PACK_A])
    yield "device-plan-copy", dict(name="验收")
    yield "device-plan-switch", dict(name="默认")
    yield "device-delete", dict(id=PACK_A)
    yield "device-apply", {}


def prepare(cfg, logs):
    tool = base.prepare(cfg)
    selected = [row["name"] for row in inputs.image_rows(cfg.profile) if row["name"] != "romfs"]
    root, metrics = base.make(cfg, tool, selected, cfg.build / "probe-base")
    print(f"电脑做底 {root.name}，{metrics}", flush=True)
    folder = cfg.build / f"library-{time.time_ns()}"
    for name in ("mods", "media"):
        (folder / name).mkdir(parents=True)
    # 只取可替换的路径名，两份文件内容都是自制文字，不读取原件。
    paths = json.loads((root / "base.json").read_bytes())["romfs"]
    light = next(p for p in paths if p.startswith("rom/light_param/face_") and p.endswith(".txt"))
    for name in ("m2a", "m2b"):
        config = f"id='{name}'\nname='{name}'\ninclude=['.']\n"
        with ZipFile(folder / f"{name}.zip", "w") as archive:
            archive.writestr(ZipInfo("config.toml"), config)
            archive.writestr(ZipInfo(light), f"自制 {name}\n")
    paths = dict(base=root, media=folder / "media", mods=folder / "mods")
    request = {name: path.relative_to(cfg.root).as_posix() for name, path in paths.items()}
    (logs / "reference.json").write_text(json.dumps(request), "utf-8")
    return tool[0], folder, request


def compare(logs, step, expected, actual):
    for label, record in (("pc", expected), ("device", actual)):
        (logs / f"{step}.{label}.json").write_text(json.dumps(record, sort_keys=True, indent=2), "utf-8")
    diff = sorted(n for n in expected.keys() | actual.keys() if expected.get(n) != actual.get(n))
    require(not diff, f"第 {step} 步库摘要不同，{diff[:5]}")


def snapshot(target):
    # 工作进程的通用摘要不含 tmp。这一组只在操作完成后取样，暂存也必须已收干净。
    command = f'cd {MODS} && ( ! test -d tmp || test -z "$(find tmp -type f)" ) && tar -cf - . | gzip -1'
    return work_verify.library(target.exec_out(play_device.as_app(command)))


def run(cfg, logs, mode):
    logs.mkdir(parents=True)
    tool, folder, roots = prepare(cfg, logs)
    probe = None
    if mode != "reference":
        target = play.verified_target(cfg)
        probe = Probe(target, logs)
        require(probe.exists(ROOT + "/local-base"), "请启用专用试验底")
        require(not target.shell(f"pidof {PACKAGE}:game", check=False).strip(), "独立比对要求游戏已退出")
        occupied = target.shell(play_device.as_app(f"if test -d {MODS}; then ls -A {MODS}; fi"))
        require(not occupied.strip(), "隔离库不为空，保留现场")
        made = probe.measure(probe.send("device-base")) if mode == "interrupt" else probe.call("device-base")
        require(made.get("ok", {}).get("key") == Path(roots["base"]).name, "设备和电脑的底键不一致")
        for pack in sorted(folder.glob("*.zip")):
            probe.upload(pack)
    for step, (operation, request) in enumerate(steps(), 1):
        params = dict(roots, available=8 << 30, mounted=[], limits=probe.limits if probe else {}, **request)
        if "source" in params:
            params["source"] = (folder / params["source"]).relative_to(cfg.root).as_posix()
        raw = kit_check.invoke(cfg, [tool, "call", operation], json.dumps(params).encode())
        (logs / f"{step}.reference").write_bytes(raw)
        answer = work_verify.reply(raw, "ok")
        if operation == "device-import":
            accepted = [(p.get("id"), p["result"]) for p in answer["packs"]]
            require(accepted == [(PACK_A if step == 1 else PACK_B, "imported")], f"自制包未收下，{answer}")
        mods = folder / "mods"
        files = {p.relative_to(mods).as_posix(): manifest.digest(p) for p in mods.rglob("*") if p.is_file()}
        if probe:
            response = probe.call(operation, **request)
            require("ok" in response, f"设备执行第 {step} 步失败，{response}")
            compare(logs, step, files, snapshot(target))
        else:
            (logs / f"{step}.pc.json").write_text(json.dumps(files, sort_keys=True), "utf-8")
        print(f"第 {step} 步 {operation}，{len(files)} 个文件", flush=True)
    result = mods / answer["result"]
    require(json.loads(result.read_bytes())["packs"] == [PACK_B], "最终应用的包不对")
    if mode == "interrupt":
        (folder / "m2a.zip").rename(folder / "pack.zip")
        interrupt(probe, probe.upload(work_fixture.large_pack(folder)))
    if probe:
        require("ok" in probe.call("finish"), "入口仍有未完成任务")
    print("逐文件比对通过" if probe else "仅电脑，九步自制库对照已生成")


def interrupt(probe, source):
    before = snapshot(probe.target)
    for command, expected in (("cancel", "cancelled"), ("kill-worker", "interrupted")):
        job = probe.send("device-import", source=source)
        probe.progress(job)
        control = probe.send(command, target=job)
        require("ok" in probe.result(control), f"{command} 没有作用到本次任务")
        answer = probe.result(job, timeout=5)
        error = answer.get("error", {})
        require(error.get("code") == expected, f"{command} 后应答不符，{error}")
        if command == "kill-worker":
            require("刚才的导入没有做完，已收下的还在" in error["message"], "中断说明不符")
            kill = json.loads((probe.logs / f"{control}.reply").read_bytes())
            task = json.loads((probe.logs / f"{job}.reply").read_bytes())
            delay = task["startMs"] + task["elapsedMs"] - kill["startMs"]
            require(0 <= delay <= 5000, f"工作进程退出应答用时 {delay} ms，不在 5 秒内")
            wait_for(lambda: not probe.exists(ROOT + "/test/work-state/active.json"), 20, "中断核对")
        rows = probe.call("device-list")["ok"]["packs"]
        require([row["id"] for row in rows] == [PACK_B], "恢复后列表不符")
        compare(probe.logs, command, before, snapshot(probe.target))
    job = probe.send("device-import", source=source)
    probe.progress(job)
    require("ok" in probe.call("device-disable", id=PACK_B), "导入中未能关闭已有包")
    rows = probe.call("device-list")["ok"]["packs"]
    require(probe.active(job) and [(r["id"], r["enabled"]) for r in rows] == [(PACK_B, False)],
            "导入完成前没有看到开关生效")
    require("ok" in probe.measure(job), "导入没有完成")
    rows = probe.call("device-list")["ok"]["packs"]
    require([(r["id"], r["enabled"]) for r in rows] == [(PACK_B, False), (PACK_A, True)],
            "导入结束时没有保留最新选择")
