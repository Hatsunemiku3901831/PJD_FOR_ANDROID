"""管理器调试入口。命令与验收前置条件见 docs/formats/manager-test.md。"""

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

from pjd import config, phone, play, play_device as device, work_probe
from pjd.apk import PACKAGE
from pjd.work_probe import wait_for
from pjd.work_verify import require

ROOT = "files/test/entry"
MODS = ROOT + "/test/mods"


class Probe:
    def __init__(self, target, logs):
        self.target = target
        self.logs = Path(logs)
        self.logs.mkdir(parents=True, exist_ok=True)
        self.session = time.time_ns()
        self.sequence = 0
        self.inbox = f"{phone.ROOT}/manager-probe/{self.session}"
        self.outbox = f"{ROOT}/test/probe/{self.session}"
        require(self.exists(f"{ROOT}/armed"), "请先启用隔离入口，不能访问玩家库")
        self.player = device.player_hashes(target)
        (self.logs / "player.json").write_text(json.dumps(self.player, sort_keys=True), "utf-8")
        self.target.shell(f"mkdir -p {self.inbox}/input")

    def exists(self, path):
        return self.target.shell(device.as_app(f"if test -f {path}; then echo ready; fi")).strip() == "ready"

    def upload(self, path):
        path = Path(path)
        self.target.push(path, self.inbox + "/input/", timeout=300)
        return path.name

    def check_temperature(self):
        battery, thermal = device.temperature(self.target.shell(device.THERMAL))
        require(battery < 42 and thermal <= 3, "达到功能试验温度线，暂停")

    def send(self, operation, **request):
        self.check_temperature()
        self.sequence += 1
        step = self.sequence
        local = self.logs / f"{step}.request"
        local.write_text(json.dumps(dict(operation=operation, request=request), ensure_ascii=False), "utf-8")
        self.target.push(local, f"{self.inbox}/{step}.json")
        command = f"am start -W -n {PACKAGE}/.LibraryProbeActivity --el session {self.session} --ei step {step}"
        result = self.target.shell(command)
        require("Status: ok" in result, f"无法启动调试入口，{result}")
        return step

    def result(self, step, timeout=300):
        path = f"{self.outbox}/{step}.json"
        due = time.monotonic() + 1

        def finished():
            nonlocal due
            if time.monotonic() >= due:
                self.check_temperature()
                due += 1
            return self.exists(path)

        wait_for(finished, timeout, f"管理器任务 {step}")
        raw = self.target.exec_out(device.as_app(f"cat {path}"))
        (self.logs / f"{step}.reply").write_bytes(raw)
        require(self.player == device.player_hashes(self.target), "玩家文件发生变化，立即停下")
        info = json.loads(raw)
        self.limits = info["limits"]
        return info["reply"]

    def active(self, step):
        return not self.exists(f"{self.outbox}/{step}.json")

    def progress(self, step):
        wait_for(lambda: self.exists(f"{self.outbox}/{step}.progress") or not self.active(step),
                 60, "首次工作进度")
        require(self.active(step), "任务已经结束，未能在处理中干预")

    def measure(self, step, *, intervene=None, timeout=600):
        # 复用工作进程的 KiB 口径，只适用于足够长的操作。
        meter = work_probe.Probe(self.target, self.logs / f"memory-{step}", None)
        pid = wait_for(meter.pid, 5, "工作进程启动")
        samples = []
        start = time.monotonic()
        with self.target.stage("工作进程采样", timeout):
            while self.active(step):
                require(time.monotonic() < start + len(samples) + 1, f"第 {len(samples)} 秒已错过，不能补采")
                samples.append(meter.sample(pid, len(samples)))
                require(samples[-1] <= 512 * 1024, f"工作进程峰值 {samples[-1]} KiB，超过 512 MiB")
                self.check_temperature()
                if intervene:
                    intervene(len(samples) - 1)
                time.sleep(max(0, start + len(samples) - time.monotonic()))
        require(samples and meter.pid() == pid, "工作进程已变或没有采到内存")
        peak = max(samples) / 1024
        print(f":work 峰值 {peak:.2f} MiB，{len(samples)} 次采样")
        return self.result(step)

    def call(self, operation, **request):
        return self.result(self.send(operation, **request))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="mode", required=True)
    call = modes.add_parser("call", help="执行一个隔离库操作")
    call.add_argument("operation")
    call.add_argument("--request", type=Path, help="只含操作参数的 JSON 文件")
    call.add_argument("--source", type=Path, help="本地导入源文件或目录")
    call.add_argument("--measure", action="store_true", help="给长任务的工作进程采样")
    modes.add_parser("compare", help="逐步比对设备库和电脑库")
    modes.add_parser("interrupt", help="比对后在隔离库验导入时改开关、取消和工作进程退出")
    modes.add_parser("reference", help="仅电脑，建立自制库并运行对照操作")
    args = parser.parse_args()
    cfg = config.load()
    logs = cfg.logs / "M2" / f"library-{time.time_ns()}"
    print(f"证据目录 {logs}", flush=True)
    if args.mode != "call":
        from pjd.manager_compare import run
        return run(cfg, logs, args.mode)
    request = json.loads(args.request.read_bytes()) if args.request else {}
    require(isinstance(request, dict), "请求参数必须是 JSON 对象")
    target = play.verified_target(cfg)
    with target.stage("管理器单次操作", 660):
        probe = Probe(target, logs)
        if args.source:
            request["source"] = probe.upload(args.source)
        step = probe.send(args.operation, **request)
        response = probe.measure(step) if args.measure else probe.result(step)
        require("ok" in response, f"操作失败，{response.get('error')}")
        print("操作完成，完整应答见 1.reply")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        main()
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        raise SystemExit(str(error))
