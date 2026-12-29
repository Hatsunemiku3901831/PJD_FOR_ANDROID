"""在调试隔离库里核工作进度、取消及中断。电脑端只用自制进度序列做测试。"""

import argparse
import json
import shutil
import time
from pathlib import Path

from pjd import config, eden_play, manager_compare, play, play_device as dev, sky, stress, work_fixture
from pjd.manager_probe import ROOT
from pjd.work_probe import wait_for
from pjd.work_verify import require


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lab", required=True, type=Path)
    parser.add_argument("--sample", required=True, type=Path)
    args = parser.parse_args()
    stress.check(args.lab)
    cfg = config.load()
    logs = cfg.logs / "D4" / f"interrupt-{time.time_ns()}"
    doc = json.loads((args.sample / "reference.json").read_bytes())
    inputs = args.lab / "samples"
    temp = args.lab / str(time.time_ns())
    temp.mkdir()
    shutil.copyfile(inputs / "good.zip", temp / "pack.zip")
    large = work_fixture.large_pack(temp)
    target = play.verified_target(cfg)
    with sky.isolated(target, logs):
        trial = eden_play.Trial(target, logs, args.sample, doc, True)
        with target.stage("独立底", 1500):
            trial.build()
        with target.stage("坏包与中断", 3000):
            exercise(trial, inputs, large)


def exercise(trial, inputs, large):
    probe = trial.probe
    seed = trial.call("import", source=probe.upload(inputs / "good.zip"))["packs"][0]["id"]
    trial.call("apply")
    before = manager_compare.snapshot(trial.target)
    for row in json.loads((inputs.parent / "input.json").read_bytes())["cases"]:
        if row["result"] != "unchanged":
            continue
        result = trial.call("import", source=probe.upload(inputs / row["path"]))
        require(not result["packs"] and result["rejected"], f"{row['case']} 没拒收")
        manager_compare.compare(trial.logs, row["case"], before, manager_compare.snapshot(trial.target))
    uploaded = probe.upload(large)
    for percent in (30, 70):
        interrupt(trial, "import", percent, "kill-worker", source=uploaded)
    trial.call("disable", id=seed)
    trial.call("import", source=probe.upload(inputs / "overflow/overflow.zip"))
    for control in ("kill-worker", "cancel"):
        interrupt(trial, "apply", 50, control)
        require(trial.call("list")["pending"], "应用未完成却清除了待应用标记")
    trial.call("apply")
    live = trial.call("list")
    live["packs"] = [p for p in live["packs"] if p["enabled"]]
    first = eden_play.current(trial)
    initial = trial.inventory(first, mounted=True)
    trial.call("apply")
    repeat = trial.inventory(eden_play.current(trial), mounted=True)
    stress.overflow(live, initial == repeat)
    good = trial.call("import", source=probe.upload(inputs / "recovery.zip"))
    require(good["packs"][0]["result"] == "imported", "恢复后不能再导入")


def reached(text, stage, percent):
    for line in text.splitlines():
        name, done, total = line.split("\t")
        if name == stage and int(total) > 0 and int(done)*100 >= percent*int(total):
            require(int(done) < int(total), "错过中断位置，本次不能通过")
            return line
    return None


def interrupt(trial, operation, percent, command, **params):
    probe = trial.probe
    label = f"{operation}-{percent}-{command}"
    before = manager_compare.snapshot(trial.target)
    job = probe.send("device-" + operation, **params)
    probe.progress(job)
    path = f"{probe.outbox}/{job}.progress"
    stage = "解包" if operation == "import" else "应用"

    def point():
        require(probe.active(job), "未等到指定进度任务就已结束")
        return reached(trial.target.shell(dev.as_app(f"cat {path}")), stage, percent)

    line = wait_for(point, 300, "等待中断位置")
    control = probe.send(command, target=job)
    require("ok" in probe.result(control), "没能中断本次任务")
    code = "cancelled" if command == "cancel" else "interrupted"
    require(probe.result(job)["error"]["code"] == code, f"{label} 应答错误")
    (trial.logs / (label + ".txt")).write_text(str(line), "utf-8")
    wait_for(lambda: not probe.exists(ROOT + "/test/work-state/active.json"), 20, "等待恢复")
    trial.call("open")
    manager_compare.compare(trial.logs, label, before, manager_compare.snapshot(trial.target))


if __name__ == "__main__":
    main()
