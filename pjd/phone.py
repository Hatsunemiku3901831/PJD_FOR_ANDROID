"""调试包的设备选择、安装和启动。只操作已选定设备上的本应用。"""

import os
import re
import shlex
import subprocess
import time
from contextlib import contextmanager

from pjd.apk import ABI, PACKAGE
from pjd.manifest import digest

ROOT = f"/sdcard/Android/data/{PACKAGE}/files"
SOC = re.compile(r"\b(?:SM8\d{3}|SDM8\d\d|Snapdragon[®™]?\s*8(?:s|\d\d)?|骁龙\s*8)(?!\d)", re.I)


def connect(cfg, *, log_card="B12"):
    adb = cfg.executable("adb")
    try:
        listing = subprocess.run([adb, "devices"], capture_output=True, timeout=10)
        if listing.returncode:
            raise ValueError("adb 无法列出设备")
        serial = _select(listing.stdout.decode("utf-8"))
        phone = Phone(adb, serial, cfg.logs / log_card if log_card else None)
        props = "getprop ro.build.version.sdk; getprop ro.product.cpu.abilist; getprop ro.soc.model"
        result = subprocess.run([adb, "-s", serial, "shell", props], capture_output=True, timeout=10)
    except subprocess.TimeoutExpired:
        raise TimeoutError("连接或检查设备超时") from None
    if result.returncode:
        raise ValueError("无法读取设备的 API、ABI 和芯片")
    _check_device(result.stdout.decode("utf-8").splitlines())
    return phone


def _select(listing):
    ready = [row[0] for line in listing.splitlines() if (row := line.split()) and row[1:2] == ["device"]]
    selected = os.environ.get("ANDROID_SERIAL")
    if selected:
        if selected not in ready:
            raise ValueError("ANDROID_SERIAL 指定的设备未连接或未授权")
        return selected
    if not ready:
        raise ValueError("未连接已授权的安卓设备")
    if len(ready) != 1:
        raise ValueError("有多台已授权设备，请用 ANDROID_SERIAL 指定测试机")
    return ready[0]


def _check_device(props):
    if len(props) != 3:
        raise ValueError("未读到完整的 API、ABI 和芯片名称")
    sdk, abis, soc = (value.strip() for value in props)
    if not sdk.isdigit() or int(sdk) < 31:
        raise ValueError(f"设备为 API {sdk}，需要 API 31 或以上")
    if ABI not in abis.split(","):
        raise ValueError(f"设备 ABI 为 {abis}，需要 {ABI}")
    if not SOC.search(soc):
        raise ValueError(f"需要骁龙 8 系，设备报告的芯片是 {soc or '未知'}")
    print(f"设备检查通过，API {sdk}，{ABI}，{soc}")


class Phone:
    def __init__(self, adb, serial, logs):
        self._adb = [adb, "-s", serial]
        self._logs = logs
        self._limits = []
        self._paused = 0.0
        self._uid = None

    def active_now(self):
        """去掉设备候温用时的单调时钟，供单步、单场和整组共用。"""
        return time.monotonic() - self._paused

    @contextmanager
    def pause_limits(self):
        start = time.monotonic()
        limits, self._limits = self._limits, []
        try:
            yield
        finally:
            elapsed = time.monotonic() - start
            self._paused += elapsed
            self._limits = [(name, end + elapsed) for name, end in limits]

    @contextmanager
    def stage(self, name, seconds):
        """按单步和整个阶段中剩余较短的一项计时，允许在总时限中嵌套。"""
        self._limits.append((name, time.monotonic() + seconds))
        try:
            yield
            self._budget(seconds)
        finally:
            self._limits.pop()

    def shell(self, command, timeout=30, check=True):
        return self._run("shell", command, timeout=timeout, check=check).decode("utf-8").replace("\r\n", "\n")

    def exec_out(self, command, timeout=30):
        return self._run("exec-out", command, timeout=timeout)

    def push(self, path, remote, timeout=120):
        self._run("push", "-Z", path, remote, timeout=timeout)

    def available(self):
        fields = self.shell("df -k /data | tail -1").split()
        if len(fields) < 4 or not fields[3].isdigit():
            raise ValueError("无法读取 /data 可用空间")
        return int(fields[3]) * 1024

    def install(self, path, *, probe=False):
        with self.stage("安装调试包", 180):
            if probe and self.shell(f"pidof {PACKAGE}:game {PACKAGE}:work", check=False).strip():
                raise ValueError("已有游戏或工作进程，保留现有会话")
            changed = not self.same_apk(path)
            if changed:
                self._run("install", "-r", path, timeout=120)
                if not self.same_apk(path):
                    raise ValueError("设备上已安装 APK 的 SHA-256 与本地不符")
            else:
                print("设备上的调试包摘要相同，跳过安装")
            self._prepare_files(probe)
            return changed

    def launch(self):
        with self.stage("启动游戏", 60):
            self._open_home()
            while True:
                pid = self.shell(f"pidof {PACKAGE}:game", check=False).strip()
                if pid.isdigit():
                    print(f"已启动 {PACKAGE}:game，PID {pid}")
                    return int(pid)
                time.sleep(0.3)

    def cool(self):
        if not self._hot():
            return 0.0
        print("设备温度过高，暂停并等待降温", flush=True)
        start = time.monotonic()
        with self.pause_limits(), self.stage("等待设备降温", 600):
            while True:
                time.sleep(5)
                if not self._hot():
                    break
        elapsed = time.monotonic() - start
        print(f"已降温，等待 {elapsed:.1f} 秒", flush=True)
        return elapsed

    def _hot(self):
        state = self.shell("dumpsys battery | grep temperature; dumpsys thermalservice | grep 'Thermal Status:'")
        battery = re.search(r"temperature:\s*(-?\d+)", state)
        thermal = re.search(r"Thermal Status:\s*(\d+)", state)
        if not battery or not thermal:
            raise ValueError("无法读取电池温度或热状态")
        return int(battery[1]) >= 420 or int(thermal[1]) >= 3

    def same_apk(self, path):
        found = self.shell(f"pm path {PACKAGE}", check=False)
        base = next((line[8:] for line in found.splitlines() if line.startswith("package:")), None)
        if not base:
            return False
        checksum = self.shell(f"sha256sum {shlex.quote(base)}").split()
        return bool(checksum) and checksum[0] == digest(path)

    def _prepare_files(self, probe):
        identity = self.shell(f"pm list packages -U {PACKAGE}")
        match = re.search(rf"^package:{re.escape(PACKAGE)}\s+uid:(\d+)", identity, re.M)
        if not match:
            raise ValueError(f"未找到 {PACKAGE} 的应用 UID")
        self._uid = match[1]
        stat = f"stat -c %u {ROOT}"
        owner = self.shell(stat, check=False).strip()
        if not owner:
            with self.stage("由应用创建外部目录", 30):
                if probe:
                    self.shell(f"am start -W -n {PACKAGE}/.GameProbeActivity --es op prepare")
                else:
                    self._open_home()
                while not (owner := self.shell(stat, check=False).strip()):
                    time.sleep(0.25)
                if not probe:
                    self.shell(f"am force-stop {PACKAGE}")
        if owner != self._uid:
            raise ValueError(f"{ROOT} 不属于应用，目录 UID {owner}，应用 UID {self._uid}，保留原目录并停止推送")

    def _open_home(self):
        command = ("am start -W -a android.intent.action.MAIN -c android.intent.category.LAUNCHER "
                   f"-n {PACKAGE}/.MainActivity")
        if "Status: ok" not in self.shell(command):
            raise ValueError(f"未能打开 {PACKAGE} 的主页")

    def _budget(self, timeout):
        now = time.monotonic()
        for name, end in self._limits:
            if end <= now:
                self._timeout(name)
            timeout = min(timeout, end - now)
        return timeout

    def _run(self, *args, timeout, check=True):
        limit = self._budget(timeout)
        stage = self._limits[-1][0] if self._limits else "设备操作"
        action = args[0] + (" " + args[1].split()[0] if args[0] in ("shell", "exec-out") else "")
        try:
            result = subprocess.run([*self._adb, *args], capture_output=True, timeout=limit)
        except subprocess.TimeoutExpired:
            self._timeout(f"{stage}（{action}）")
        if check and result.returncode:
            message = (result.stderr or result.stdout).decode("utf-8", "replace").strip()
            raise ValueError(f"{stage}（{action}）失败，{message.replace(self._adb[2], '设备')[-400:]}")
        return result.stdout

    def _timeout(self, step):
        if self._logs is None:
            # 自动演奏要先保存本局画面和线程状态，由它自己的看门狗统一收尾。
            raise TimeoutError(f"{step}超时") from None
        # 阶段已经超时，取证和结束本包各给独立的短时限。
        command = f"tail -n 200 {ROOT}/log.txt 2>/dev/null"
        if self._uid:
            command += f"; logcat -d -b main -b crash --uid={self._uid} -t 200"
        log = self._logs / f"timeout-{time.time_ns()}.log"
        try:
            result = subprocess.run([*self._adb, "shell", command], capture_output=True, timeout=8)
            self._logs.mkdir(parents=True, exist_ok=True)
            log.write_bytes(result.stdout.replace(self._adb[2].encode(), b"[device]"))
            evidence = f"日志已保存到 {log}"
        except (OSError, subprocess.TimeoutExpired):
            evidence = "无法取回本包日志"
        try:
            result = subprocess.run([*self._adb, "shell", f"am force-stop {PACKAGE}"], capture_output=True, timeout=8)
            stopped = result.returncode == 0
        except (OSError, subprocess.TimeoutExpired):
            stopped = False
        status = "已停止本应用" if stopped else "未能确认本应用已停止"
        raise TimeoutError(f"{step}超时，{evidence}，{status}") from None
