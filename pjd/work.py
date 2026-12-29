"""自制包验收。python -B -m pjd.work [check|cancel]，不传子项就按顺序全跑。"""

import argparse
import json
import sys
import tarfile
import tempfile
import time
from pathlib import Path

from pjd import config, kit_check, modkit, phone, work_fixture
from pjd.apk import PACKAGE
from pjd.work_probe import MODS, ROOT, Probe, wait_for
from pjd.work_verify import reply, require

STAGES = ("解包", "转制", "入库")
PARTS = ("check", "cancel")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("part", nargs="?", choices=PARTS)
    part = parser.parse_args().part
    parts = [part] if part else PARTS
    cfg = config.load(require_inputs=False)
    cfg.build.mkdir(parents=True, exist_ok=True)
    logs = cfg.logs / "K2" / f"work-{time.time_ns()}"
    print(f"工作进程验收 {parts}，证据 {logs}", flush=True)
    with tempfile.TemporaryDirectory(dir=cfg.build) as tmp:
        root = Path(tmp)
        reference = prepare(cfg, root, "check" in parts)
        target = phone.connect(cfg)
        probe = Probe(target, logs, modkit.kernel_digest(cfg))
        with target.stage("工作进程验收", 720):
            target.cool()
            awake = screen_on(target)
            try:
                wake(target)
                with probe.session(root / "input.tgz"):
                    if reference:
                        check(probe, cfg, root, reference)
                    else:
                        imported(probe.result(probe.send("device-import"))[0], "imported")
                    if "cancel" in parts:
                        target.cool()
                        cancel(probe)
            finally:
                if not awake:
                    target.shell("input keyevent KEYCODE_SLEEP")
    print("工作进程验收通过", *parts, flush=True)


def prepare(cfg, root, full):
    work_fixture.prepare(cfg, root)
    files = [root / "base", root / "pack.zip"]
    if full:
        files.extend([work_fixture.large_reply(root), work_fixture.large_pack(root)])
    # 仅压缩传输。手机收到的 ZIP 仍含单个不压缩的 1 GiB 文件。
    with tarfile.open(root / "input.tgz", "w:gz", compresslevel=1, format=tarfile.USTAR_FORMAT) as archive:
        for path in files:
            archive.add(path, arcname=path.name)
    if full:
        cli = modkit.build(cfg, False, False)
        for name in ("media", "mods"):
            (root / name).mkdir()
        paths = {key: (root / name).relative_to(cfg.root).as_posix()
                 for key, name in (("media", "media"), ("mods", "mods"), ("base", "base"), ("source", "pack.zip"))}
        body = json.dumps(dict(paths, available=8 << 30, imported="2026-12-27T00:00:00Z")).encode()
        raw = kit_check.invoke(cfg, [cli.relative_to(cfg.root).as_posix(), "call", "device-import"], body)
        imported(reply(raw, "ok"), "imported")
        return raw


def imported(result, expected):
    require(result["rejected"] is None and len(result["packs"]) == 1, "未导入自制包")
    pack = result["packs"][0]
    require(pack["name"] == "Sample" and pack["result"] == expected, f"预期 {expected}，实际 {pack['result']}")
    require([(s["original"], s["status"]) for s in pack["songs"]] == [(101, "ok")], "自制单曲未收下")


def check(probe, cfg, root, reference):
    probe.result(probe.send("device-import", noSpace=True), "space")
    probe.app(f"cp {ROOT}/reply-mods/boot-error.txt {MODS}/boot-error.txt")
    large, info, _ = probe.result(probe.send("device-list"))
    require(info["viaFile"] and large["bootError"].encode() == (root / "reply-mods/boot-error.txt").read_bytes(),
            "长应答未完整通过临时文件传回")
    probe.app(f"rm {MODS}/boot-error.txt")
    result, info, raw = probe.result(probe.send("device-import"))
    imported(result, "imported")
    (probe.logs / "computer.reply").write_bytes(reference)
    require(raw == reference, "同一自制包，电脑命令行与手机 JNI 应答不同")
    apk = cfg.build / "android/app/outputs/apk/debug/app-debug.apk"
    probe.maps(apk, info["pid"])
    measure(probe)


def measure(probe):
    number = probe.send("device-import", large=True)
    pid = wait_for(probe.pid, 5, "工作进程启动")
    samples = []
    start = time.monotonic()
    with probe.target.stage("导入大包", 135):
        while not probe.ready(number):
            samples.append(probe.sample(pid, len(samples)))
            time.sleep(max(0, start + len(samples) - time.monotonic()))
    result, info, _ = probe.result(number)
    imported(result, "updated")
    require(samples and info["pid"] == pid, "没有在导入期间量到正确进程")
    peak = max(samples) / 1024
    print(f"大包导入内存峰值 {peak:.2f} MiB，共 {len(samples)} 次采样", flush=True)
    require(peak <= 512, f"工作进程峰值 {peak:.2f} MiB 超过 512 MiB")


def cancel(probe):
    for stage in STAGES:
        number = probe.pause(stage)
        if stage == "解包":
            service = probe.target.shell(f"dumpsys activity services {PACKAGE}/.WorkService")
            (probe.logs / "service.log").write_text(service, encoding="utf-8")
            require("isForeground=true" in service, "工作服务未进入前台")
            queued = probe.send("device-import", noSpace=True)
            result, _, _ = probe.result(probe.send("device-list"), timeout=10)
            require(result["packs"] and not probe.ready(queued) and not probe.ready(number),
                    "短任务未及时完成或第二个长任务未排队")
        probe.send("cancel", target=number)
        _, info, _ = probe.result(number, "cancelled", timeout=5)
        elapsed = info["cancelNs"] / 1e9
        print(f"{stage}取消延迟 {elapsed:.3f} 秒")
        require(elapsed <= 2, f"{stage}取消超过 2 秒")
        if stage == "解包":
            probe.result(queued, "space")
        leftovers = probe.app(f"if [ -d {MODS}/tmp ]; then ls -A {MODS}/tmp; fi")
        require(not leftovers, f"取消后有暂存残留 {leftovers}")


def screen_on(target):
    state = target.shell("dumpsys power | grep 'mWakefulness='")
    return "mWakefulness=Awake" in state


def wake(target):
    target.shell("input keyevent KEYCODE_WAKEUP; wm dismiss-keyguard")
    check = "dumpsys window policy | grep -E 'showing=true|mShowingLockscreen=true'"
    wait_for(lambda: screen_on(target) and not target.shell(check, check=False).strip(), 8, "恢复亮屏")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
