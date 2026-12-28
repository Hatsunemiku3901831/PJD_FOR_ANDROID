"""只对应用调试包发自制请求。原始应答和过程证据留在本机。"""

import json
import shlex
import time
from contextlib import contextmanager

from pjd import work_verify as verify
from pjd.apk import PACKAGE
from pjd.manifest import digest
from pjd.work_verify import require

ROOT = "files/work-probe"
MODS = "files/mods"
MARKER = MODS + "/tmp/debug-stage"


def private(command):
    return f"run-as {PACKAGE} sh -c {shlex.quote(command)}"


def wait_for(condition, timeout, description):
    end = time.monotonic() + timeout
    while not (value := condition()):
        if time.monotonic() >= end:
            raise TimeoutError(f"等待{description}超过 {timeout} 秒")
        time.sleep(0.15)
    return value


class Probe:
    def __init__(self, target, logs, version):
        self.target = target
        self.logs = logs
        self.version = version
        self.sequence = 0
        self.owner = None
        self.logs.mkdir(parents=True, exist_ok=True)

    def pid(self, suffix=":work"):
        value = self.target.shell(f"pidof {PACKAGE}{suffix}", check=False).strip()
        return int(value) if value else None

    def app(self, command):
        return self.target.shell(private(command)).strip()

    @contextmanager
    def session(self, archive):
        require(not self.pid(), "工作进程仍在运行，保留现场")
        paths = f"{ROOT} {MODS} files/work-state"
        occupied = self.app(f'for p in {paths}; do if [ -e "$p" ]; then echo "$p"; fi; done')
        require(not occupied, f"{occupied} 已存在，保留现场")
        self.app(f"mkdir -p files && mkdir {paths}")
        try:
            self._upload(archive)
            yield
            # 完成后应主动结束工作进程，不能靠门清理才结束。
            start = time.monotonic()
            wait_for(lambda: not self.pid(), 37, "工作进程空闲退出")
            print(f"确认工作进程已退出，末次核对后等待 {time.monotonic() - start:.1f} 秒")
        finally:
            if self.pid():
                self.stop_worker()
            if self.owner and self.pid("") == self.owner:
                self.send("finish")
            # 只回收上面独占新建的三个固定试验目录。
            self.app(f"rm -rf {paths}")

    def _upload(self, archive):
        temp = f"/data/local/tmp/pjdfa-work-{time.time_ns()}.tgz"
        try:
            self.target.push(archive, temp)
            self.target.shell(f"cat {temp} | " + private(f"cd {ROOT} && tar -xzf - && mkdir media"), timeout=75)
        finally:
            self.target.shell(f"rm -f {temp}")

    def send(self, operation, **args):
        self.sequence += 1
        number = self.sequence
        request = json.dumps(dict(id=number, operation=operation, **args))
        (self.logs / f"{number}.request").write_text(request, encoding="utf-8")
        self.app(f"printf %s {shlex.quote(request)} > {ROOT}/request.json")
        result = self.target.shell(f"am start -W -n {PACKAGE}/.WorkProbeActivity")
        require("Error:" not in result, f"无法启动调试入口 {result}")
        wait_for(lambda: not self.app(f"if [ -f {ROOT}/request.json ]; then echo pending; fi"),
                 5, "调试入口接收请求")
        if self.owner is None:
            self.owner = self.pid("")
        return number

    def ready(self, number):
        return self.app(f"if [ -f {ROOT}/{number}.json ]; then echo yes; fi") == "yes"

    def stage(self, name):
        return self.app(f"if [ -f {MARKER} ]; then cat {MARKER}; fi") == name

    def pause(self, stage, seconds=45):
        number = self.send("debug-wait", stage=stage, seconds=seconds)
        wait_for(lambda: self.stage(stage), 25, f"进入{stage}")
        print(f"{number} 进入{stage}，工作进程 PID {self.pid()}", flush=True)
        return number

    def stop_worker(self):
        pid = self.pid()
        require(pid, "工作进程已提前退出")
        self.send("kill-worker")
        wait_for(lambda: not self.pid(), 5, "工作进程退出")
        print(f"已向工作进程 {pid} 发送 SIGKILL", flush=True)

    def result(self, number, expected="ok", *, timeout=35):
        wait_for(lambda: self.ready(number), timeout, f"第 {number} 项应答")
        raw = self.target.exec_out(private(f"cat {ROOT}/{number}.reply"))
        meta = self.app(f"cat {ROOT}/{number}.json")
        (self.logs / f"{number}.reply").write_bytes(raw)
        (self.logs / f"{number}.json").write_text(meta, encoding="utf-8")
        info = json.loads(meta)
        response = verify.reply(raw, expected)
        require(info["viaFile"] == (len(raw) > 256 * 1024), "Binder 应答传递方式不符")
        if expected == "ok":
            require(info["version"] == self.version, "手机内核版本与工作树不同")
        require(self.owner == info["owner"], "主进程意外重启")
        print(f"{number} {expected}，PID {info['pid']}，{len(raw)} 字节，"
              f"进度 {len(info['events'])} 次，耗时 {info['elapsedNs']/1e9:.3f} 秒", flush=True)
        return response, info, raw

    def pack_inode(self):
        # 自制库只有一个包。原包保留至提交结束，新清单会换 inode。
        return self.app(f"if [ ! -e files/work-state/active.json ] && [ ! -e {MARKER} ]; "
                        f"then stat -c %i {MODS}/Packs/*/pack.json; fi")

    def snapshot(self, label):
        # 大包收下的 1 GiB 填充件也须完整回读。只压缩传输，电脑仍按原始字节逐件算摘要。
        raw = self.target.exec_out(private(f"cd {MODS} && tar -cf - . | gzip -1"))
        files = verify.library(raw)
        text = json.dumps(files, ensure_ascii=False, sort_keys=True, indent=2)
        (self.logs / f"{label}-library.json").write_text(text, encoding="utf-8")
        return files

    def unchanged(self, before):
        after = self.snapshot(self.sequence)
        changes = sorted(name for name in before.keys() | after.keys() if before.get(name) != after.get(name))
        require(not changes, f"自制库已变动 {changes[:4]}")

    def maps(self, apk, worker):
        installed = self.target.shell(f"pm path {PACKAGE}").splitlines()[0].removeprefix("package:")
        checksum = self.target.shell(f"sha256sum {shlex.quote(installed)}").split()[0]
        require(checksum == digest(apk), "安装的 APK 与本地不一致，无法按偏移核对内核映射")
        ranges = verify.library_ranges(apk)
        require(worker == self.pid() and self.owner == self.pid(""), "进程身份不符")
        for process, pid in (("main", self.owner), ("work", worker), ("game", self.pid(":game"))):
            if not pid:
                print(":game 未运行，游戏进程映射另验")
                continue
            maps = self.app(f"cat /proc/{pid}/maps")
            found = verify.mapped(maps, installed, ranges)
            (self.logs / f"{process}-{pid}.maps").write_text(maps, encoding="utf-8")
            require(found == (set(ranges) if process == "work" else set()), f"{process} 映射异常 {found}")
            print(f"{process} PID {pid} 内核与 JNI 映射 {sorted(found)}")

    def sample(self, pid, index):
        command = f"dumpsys meminfo {pid}; echo ---FDINFO---; "
        command += private(f"cat /proc/{pid}/fdinfo/* 2>/dev/null || :")
        data = self.target.shell(command)
        (self.logs / f"memory-{index}.log").write_text(data, encoding="utf-8")
        record = verify.memory(*data.split("---FDINFO---\n", 1))
        print(f"内存采样 {index}，KiB {record}", flush=True)
        return record["total"]
