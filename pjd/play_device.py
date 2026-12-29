"""调试包的演奏控制。所有等待按事件和截止时间推进，取证完成后才允许停进程。"""

import json
import re
import shlex
import time

from pjd import memory, phone
from pjd.apk import PACKAGE

GAME = memory.GAME
LOG = phone.ROOT + "/log.txt"
CONTROL = "files/test/play.ctl"
LEVELS = ("Easy", "Normal", "Hard", "Extreme", "ExExtreme")
THERMAL = "dumpsys battery | grep temperature; dumpsys thermalservice | grep 'Thermal Status:'"
FOCUS = (memory.WINDOW_FOCUS + " | "
         rf"grep -E '[[:space:]]{re.escape(PACKAGE)}/({re.escape(PACKAGE)})?\.GameActivity([[:space:]}}]|$)'")
BASELINE = "[memory] lazy=2 image_blocks=0 compact=1 sets=512"
EVENTS = (r"\[play\] |\[scores\] |\[memory\] lazy=|DM_CTL: (press |peek |env PJD_)|fs mount savedata:|save commit #[13]:|three plain renames|"
          r"\[movie\] (Stop|AVC: output)|\[nvn\] on-screen up to frame |FATAL |CRASH sig=")
SESSION = "files/test/session"
ERRORS = (OSError, ValueError)


class Locked(ValueError):
    """还没有本曲极限，先打通同曲困难。"""


class InterruptedByHeat(ValueError):
    """本场不可接续，降温后从头再打。"""


class StopSegment(ValueError):
    """本段不再起下一场，保留所有取证。"""


def fields(line):
    return {k: int(v, 16 if k == "kinds" else 10) for k, v in re.findall(r"(\w+)=(-?[\da-f]+)", line)}


def level(row):
    return row["difficulty"] + (row["difficulty"] == 3 and row["edition"] == 1)


def position(log):
    _, has_order, order = log.rpartition("[play] order ")
    _, has_row, selected = log.rpartition("[play] select ")
    if not has_order or not has_row:
        raise ValueError("选曲事件缺少列表或当前行")
    songs = list(map(int, order.partition("\n")[0].split(",")))
    row = fields(selected.partition("\n")[0])
    if not {"pv", "difficulty", "edition", "index", "total", "sort"} <= row.keys():
        raise ValueError("选曲事件字段不完整")
    if len(songs) != row["total"] or not 0 <= row["index"] < len(songs) or songs[row["index"]] != row["pv"]:
        raise ValueError("选曲下标、曲号与列表不符")
    return songs, row


def distance(order, index, pv):
    if pv not in order:
        raise ValueError(f"当前难度没有曲号 {pv}")
    steps = (order.index(pv) - index) % len(order)
    return steps if steps <= len(order) / 2 else steps - len(order)


def as_app(script):
    return f"run-as {PACKAGE} sh -c {shlex.quote(script)}"


def player_hashes(target):
    script = ('cd files || exit 1; for n in save save.work records.sqlite3 records.sqlite3-* session session.new '
              'session.play; do if [ -e "$n" ]; then find "$n" -type f -exec sha256sum {} \\; || exit 1; fi; done; '
              'echo complete')
    rows = target.shell(as_app(script), timeout=8).splitlines()
    if not rows or rows.pop() != "complete":
        raise ValueError("未取得玩家区完整的摘要清单")
    hashes = {}
    for row in rows:
        digest, name = row.split(maxsplit=1)
        if not re.fullmatch(r"[a-f0-9]{64}", digest) or name in hashes:
            raise ValueError("玩家区摘要格式有误")
        hashes[name] = digest
    return hashes


def temperature(text):
    battery = re.search(r"temperature:\s*(-?\d+)", text)
    state = re.search(r"Thermal Status:\s*(\d+)", text)
    if not battery or not state:
        raise ValueError("缺少电池温度或热状态")
    return int(battery[1]) / 10, int(state[1])


def hot(battery, thermal):
    return battery >= 42 or thermal >= 3


class Game:
    functional = False

    def overheated(self, battery, thermal):
        return (battery >= 42 or thermal > 3) if self.functional else hot(battery, thermal)

    def ready(self, battery, thermal):
        return not self.overheated(battery, thermal) if self.functional else battery <= 38 and thermal <= 1

    def __init__(self, target, folder, data, deadline, *, keep_process=False):
        self.target, self.folder, self.data = target, folder, data
        self.now = target.active_now
        self.keep_process = keep_process
        self.deadline = deadline
        self.pid = self.started = None
        self.reader = f"cat {LOG}"
        self.selection = ""
        self.owned = False
        self.asleep = False
        self.log = self.state = ""
        self.phase = "启动"
        self.next_temperature = self.now() + 1
        self.recorder = None
        self.sampling = False
        self.data["cooling"] = []

    def event(self, name, **values):
        with (self.folder / "steps.jsonl").open("a", encoding="utf-8", newline="\n") as stream:
            row = dict(time_ms=time.time_ns() // 1_000_000, event=name, **values)
            print(json.dumps(row, ensure_ascii=False), file=stream)

    def wait(self, name, seconds, read, interval=.2, *, retry=False):
        end = min(self.deadline, self.now() + seconds)
        while self.now() < end:
            if value := read():
                return value
            remaining = end - self.now()
            if self.sampling:
                remaining = min(remaining, self.next_sample - self.now())
            if remaining > 0:
                time.sleep(min(interval, remaining))
        if not retry or self.now() >= self.deadline:
            raise TimeoutError(f"等待{name}超时")

    def wake(self):
        self.target.shell("input keyevent KEYCODE_WAKEUP; wm dismiss-keyguard", timeout=5)

        def unlocked():
            text = self.target.shell("dumpsys power | grep mWakefulness=; "
                                     "dumpsys window policy | grep -E 'showing=|mShowingLockscreen='", timeout=4)
            return ("mWakefulness=Awake" in text and re.search(r"^\s*showing=false\s*$", text, re.M)
                    and "mShowingLockscreen=true" not in text)

        self.wait("解锁", 10, unlocked)
        self.asleep = False

    def reading(self):
        battery, thermal = temperature(self.target.shell(THERMAL, timeout=6))
        self.event("温度", battery_c=battery, thermal=thermal)
        return battery, thermal

    def cool(self, *, first=False, trigger=None):
        battery, thermal = trigger or self.reading()
        if first:
            self.data.update(start_battery_c=battery, start_thermal=thermal, battery_c=battery, thermal=thermal)
        ready = self.ready(battery, thermal) if first else not self.overheated(battery, thermal)
        if ready:
            return
        if self.pid and not self.target.shell(FOCUS, timeout=4, check=False).strip():
            raise ValueError("候温前游戏不在前台")
        phase = self.state
        entry = dict(phase=self.phase, pid=self.pid, battery_c=battery, thermal=thermal,
                     start_ms=time.time_ns() // 1_000_000)
        self.data["cooling"].append(entry)
        self.event("熄屏候温", **entry)
        start = time.monotonic()
        try:
            with self.target.pause_limits():
                self.asleep = True
                self.target.shell("input keyevent KEYCODE_SLEEP", timeout=5)
                while not self.ready(battery, thermal):
                    left = 1800 - (time.monotonic() - start)
                    if left <= 15:
                        if left > 0:
                            time.sleep(left)
                        break
                    time.sleep(15)
                    battery, thermal = self.reading()
            if not self.ready(battery, thermal):
                # 满 30 分钟再实读一次。最后这条 adb 命令也要受外层有效时限约束。
                battery, thermal = self.reading()
                if self.overheated(battery, thermal) or (not self.functional and battery > 38):
                    raise StopSegment("等待散热 30 分钟后仍未达到起步条件")
        finally:
            entry.update(wall_s=round(time.monotonic() - start, 3), end_battery_c=battery, end_thermal=thermal,
                         end_ms=time.time_ns() // 1_000_000)
            self.event("候温结束", **entry)
        if first:
            self.data.update(start_battery_c=battery, start_thermal=thermal)
        if self.pid:
            self.wake()
            # 恢复时只核会话，不再触发候温。熄屏前的提交可能刚好让启动进入菜单。
            def resumed():
                self.snapshot()
                if self.keep_process and self.phase == "加载" and self.state == "playing" and "[play] begin" in self.log:
                    return True
                if self.keep_process and self.state == "menu" and "[play] return" in self.log:
                    return True
                return self.state == phase or (phase == "starting" and self.state == "menu")

            try:
                self.wait("候温前的游戏阶段", 10, resumed)
            except ERRORS as error:
                raise StopSegment(f"候温后会话未恢复，本轮作废，{error}") from error
            self.event("同进程恢复", pid=self.pid, started=self.started)

    def rpc(self, operation, args):
        token = str(time.time_ns())
        self.target.shell(f"am start -n {PACKAGE}/.GameProbeActivity --es op {operation} --el id {token} {args}",
                          timeout=8)

        def reply():
            line = self.target.shell(as_app("if [ -f files/test/probe ]; then cat files/test/probe; fi"), timeout=4)
            if not line.startswith(token + "\n"):
                return None
            result = line.split("\n", 1)[1]
            if result.startswith("失败"):
                raise ValueError(result)
            return result

        self.event(self.wait("调试入口应答", 18, reply))

    def alive(self):
        return self.target.shell(f"pidof {GAME}", timeout=4, check=False).strip()

    def worker_busy(self):
        return self.target.shell(f"pidof {PACKAGE}:work", timeout=4, check=False).strip()

    def launch(self, mode, delay):
        if self.alive() or self.worker_busy():
            raise ValueError("已有游戏或工作进程，保留现有会话")
        self.cool(first=True)
        self.wake()
        self.owned = True
        self.rpc("play", f"--es autoplay {mode} --ei delay_ms {delay}")
        self.pid = int(self.wait("游戏进程", 12, self.alive))
        self.data["pid"] = self.pid
        self.session = f"[play] session autoplay={mode} delay={delay} test=1 isolated=1 pid={self.pid}"
        self.wait("本局隔离记录", 20, self.poll)
        self.data["started"] = self.started
        self.event("会话", pid=self.pid, started=self.started)
        try:
            self.wait("内存开关日志", 60, lambda: "[memory] lazy=" in self.poll())
        except TimeoutError as error:
            raise StopSegment("未取得内存开关日志，不能验收") from error
        entry = self.log.partition("[memory] lazy=")[2].partition("\n")[0]
        self.data["memory_config"] = "[memory] lazy=" + entry
        if self.data["memory_config"] != BASELINE:
            raise StopSegment(f"内存配置不符，需 {BASELINE}，实测 {self.data['memory_config']}")

    def continue_from(self, previous, mode, delay):
        # 前一场已经回到选曲。保留当前行与次序，只从新位置读事件和回放计数。
        self.phase = "选曲"
        self.pid, self.started = previous.pid, previous.started
        self.owned, previous.owned = True, False
        self.session = previous.session
        self.data.update(pid=self.pid, started=self.started, memory_config=previous.data["memory_config"])
        self.selection = previous.log.rpartition("[play] return")[2]
        self.log = self.selection
        offset = int(self.target.shell(f"stat -c %s {LOG}", timeout=4))
        self.reader = f"tail -c +{offset + 1} {LOG}"
        self.poll()
        if self.state != "menu":
            raise ValueError("接续前不在选曲页")
        self.cool(first=True)
        command = f"env PJD_AUTOPLAY={mode}\nenv PJD_DELAY_MS={delay}\n"
        self.target.shell(as_app(f"printf '%s' {shlex.quote(command)} >> {CONTROL}"), timeout=4)
        self.wait("两项控制命令被读取", 5, lambda: f"DM_CTL: env PJD_AUTOPLAY={mode}" in self.poll()
                  and f"DM_CTL: env PJD_DELAY_MS={delay}" in self.log)
        self.event("同进程接续", pid=self.pid, started=self.started, mode=mode, delay_ms=delay)

    def poll(self):
        self.snapshot()
        now = self.now()
        if self.sampling:
            if now - self.next_sample >= 1:
                raise ValueError(f"采样迟了至少一整秒，错过第 {len(self.recorder.rows)} 秒内存样本")
            if "[play] result " in self.log and not self.keep_process:
                self.event("停止取样", next_due=self.next_sample, observed=now)
                self.sampling = False
                self.phase = "结算"
                self.next_temperature = now
            else:
                if self.keep_process and "[play] result " in self.log:
                    self.phase = "结算"
                elif self.keep_process and self.phase == "加载" and "[play] begin" in self.log:
                    self.phase = "演奏"
                self.sample()
        if not self.sampling and self.phase in ("启动", "结算") and self.started is not None and now >= self.next_temperature:
            self.next_temperature = now + 1
            self.cool()
        return self.log

    def snapshot(self):
        # 只在本次 PID 存活时读会话和本包日志。首轮日志可能还没轮换。
        extra = r"|\[input\] sample " if not self.sampling or self.phase != "演奏" else ""
        if self.keep_process:
            extra += r"|present tick [0-9]+ Hz|graphics (suspended|resumed)|audio (suspended|resumed)|images: [0-9]+ live,"
        query = (f"echo pid=$(pidof {GAME}); run-as {PACKAGE} cat {SESSION}; "
                 f"{self.reader} | grep -E '{EVENTS}{extra}' || true")
        try:
            result = self.target.shell(query, timeout=6)
        except TimeoutError:
            self.event("日志查询超时，重查一次")
            result = self.target.shell(query, timeout=6)
        pid, _, rest = result.partition("\n")
        if pid != f"pid={self.pid}":
            if self.keep_process:
                self.owned = False
            raise ValueError("游戏进程中途退出或 PID 改变")
        status, _, log = rest.partition("\n")
        match = re.fullmatch(r"(\w+)\t(\d+)\t(\d+)\ttest", status)
        if not match or int(match[2]) != self.pid:
            if self.started is None:
                return
            raise ValueError("游戏与测试会话不匹配")
        self.state = match[1]
        if self.started is not None and int(match[3]) != self.started:
            self.owned = False  # PID 已被复用。取证和停止都不能落到新会话上。
            raise StopSegment("测试会话已切换")
        self.started = int(match[3])
        if not self.log and not any(line.endswith(self.session) for line in log.splitlines()):
            return
        self.log = self.selection + self.song_log(log)
        if "three plain renames" in log or "FATAL " in log or "CRASH sig=" in log:
            raise ValueError("游戏日志包含换档或运行异常")

    def press(self, keys, name, done, timeout, hold=.15, *, before_retry=None, final_timeout=None):
        # 先看有无延迟到达的事件，避免刚进入下一页又重按。长按结束必须见到游戏实读的抬起。
        for attempt in range(5):
            if done(self.poll()):
                return
            if attempt and before_retry:
                previous = self.send_key(before_retry, hold, attempt, name)
                self.wait("方向键抬起", 2, lambda: done(self.poll()) or self.released(previous))
                if done(self.log):
                    return
            control = keys[min(attempt, len(keys) - 1)]
            key, duration = control if isinstance(control, tuple) else (control, hold)
            count = self.send_key(key, duration, attempt + 1, name)

            def received():
                log = self.poll()
                return done(log) and ("[play] begin" in log or self.released(count))

            budget = final_timeout if attempt == 4 and final_timeout is not None else timeout
            if self.wait(name, duration + budget, received, retry=True):
                return
        raise TimeoutError(f"按键 5 次仍未收到{name}")

    def send_key(self, key, duration, attempt, name):
        count = self.log.count("DM_CTL: press ")
        self.event("按键", key=key, hold=duration, attempt=attempt, expect=name)
        self.target.shell(as_app(f"echo '{key}~{duration:.2f}' >> {CONTROL}"), timeout=4)
        return count

    def released(self, previous):
        return (self.log.count("DM_CTL: press ") > previous and
                "buttons=0x0 " in self.log.rpartition("DM_CTL: press ")[2])

    def enter(self):
        # 启动片结束以后，等下一段视频真正送出画面。不能用总启动次数猜菜单状态。
        def opening():
            log = self.poll()
            return ("/files/test/save.work " in log and "[movie] Stop" in log
                    and "[movie] AVC: output" in log.partition("[movie] Stop")[2])

        self.wait("开场画面", 90, opening, .5)
        stopped = self.log.count("[movie] Stop")
        self.press(("Plus", "A"), "开场结束", lambda s: s.count("[movie] Stop") > stopped, 2.3)
        self.press(("A",), "菜单首次提交", lambda s: self.state == "menu" and "save commit #1:" in s, 3.8)
        # 新档首次连写三次，提示和街机模式都要确认。教学首判可能迟于最后一次确认。
        fresh = "save commit #3:" in self.log
        keys = ("A",) if fresh else ("A", "A", "A", ("Plus", 1.4), "A")
        self.press(keys, "选曲列表或教学", lambda s: "[play] select " in s or "[play] begin" in s,
                   3.2, final_timeout=45 if fresh else None)
        if "[play] begin" in self.log:
            self.event("首次教学")
            self.press((("Plus", 2.),), "教学返回选曲",
                       lambda s: "[play] return" in s and "[play] select " in s, 5)
            self.data["tutorial"] = True
            self.log = self.song_log(self.log)
        self.phase = "选曲"
        self.event("选曲")
        self.cool()

    def song_log(self, log):
        # 只在解析时排除已退出的教学事件。保留启动、成绩和异常信息，原始日志照存。
        if not self.data.get("tutorial"):
            return log
        intro, _, songs = log.partition("[play] return")
        return re.sub(r"^.*\[play\] (controls |begin\b).*\n", "", intro, flags=re.M) + songs

    def sample(self):
        if self.now() < self.next_sample:
            return
        row = self.recorder.take(len(self.recorder.rows), self.phase)
        self.next_sample += 1
        if self.overheated(row["battery_c"], row["thermal"]):
            if self.phase != "选曲" and not self.keep_process:
                raise InterruptedByHeat(f"{self.phase}热中断，电池 {row['battery_c']} °C，热状态 {row['thermal']}")
            self.sampling = False
            self.cool(trigger=(row["battery_c"], row["thermal"]))
            self.recorder.last_replay = None
            self.next_sample = self.now()
            self.sampling = True

    def new_recorder(self):
        return memory.Recorder(self.target, self.folder / "memory", self.pid)

    def select(self, pv, difficulty):
        self.recorder = self.new_recorder()
        self.next_sample = self.now()
        self.sampling, self.phase = True, "选曲"
        order, row = position(self.poll())
        target = LEVELS.index(difficulty)
        seen = set()
        while level(row) != target:
            previous = level(row)
            if previous in seen:
                raise ValueError(f"难度循环，无法切换到 {difficulty}")
            seen.add(previous)
            key = "Right" if previous < target else "Left"
            try:
                self.press((key,), "难度变化", lambda s: level(position(s)[1]) != previous, .9)
            except TimeoutError as error:
                if previous == 2 and target == 3:
                    raise Locked("无法从困难切换到极限") from error
                raise
            order, row = position(self.log)
            if target == 3 and previous == 2 and level(row) < 2:
                raise Locked("困难之后回卷，极限尚未开放")
        if target == 3 and pv not in order:
            raise Locked(f"极限列表还没有曲号 {pv}")
        seen.clear()
        while row["pv"] != pv:
            old = row["index"]
            if old in seen:
                raise ValueError(f"选曲没有前进，停在曲号 {row['pv']}")
            seen.add(old)
            steps = distance(order, old, pv)
            # 长按跨行后重新按实际下标算距离，最后三行逐键确认。
            hold = .15 if abs(steps) <= 3 else .6 + (min(abs(steps), 20) - 2) * .13
            key = "Down" if steps > 0 else "Up"
            self.press((key,), "选曲变化", lambda s: position(s)[1]["index"] != old, .9, hold)
            order, row = position(self.log)
            if level(row) != target:
                raise ValueError("选曲途中难度发生变化")
        self.data["selection"] = row
        self.event("已选中", **row)

    def begin_song(self):
        self.phase = "加载"
        # 已经进场也可能仍在前奏。最后一次确认后继续采样等首判，不再补发按键。
        self.press(("A",), "首次判定", lambda s: "[play] begin" in s, 1.4, final_timeout=30)
        control = f"[play] controls autoplay={self.data['mode']} delay={self.data['delay_ms']}"
        if not any(line.endswith(control) for line in self.log.splitlines()):
            raise ValueError("本曲实际使用的自动演奏模式或延迟不符")
        self.phase = "演奏"
        self.wait("会话进入演奏", 3, lambda: self.poll() and self.state == "playing")
        self.event("开始")

    def perform(self, seconds):
        self.begin_song()
        return self.wait_result(seconds)

    def wait_result(self, seconds):
        self.wait("结算", seconds + 25, lambda: "[play] result " in self.poll(), interval=1)
        self.phase = "结算"
        self.event("结算")
        return self.log

    def back(self):
        # 等结算数字的动画在上屏计数中走完，再截本应用画面。
        stamp = re.search(r"([\d.]+)s \[play\] result ", self.log)
        if not stamp:
            raise ValueError("结算缺少时间戳")
        result_time = float(stamp[1])

        def visible():
            frames = re.findall(r"([\d.]+)s \[nvn\] on-screen up to frame", self.poll())
            return frames and float(frames[-1]) >= result_time + 1.5

        self.wait("结算画面", 15, visible)
        self.screenshot("result.png")

        # 结算后的菜单默认选中重开。确认翻页后，每次再确认前先下移到返回项。
        def returned(log):
            tail = log.partition("[play] result ")[2]
            if "[play] begin" in tail:
                raise ValueError("结算后误入重开")
            return "[play] return" in tail

        self.press(("A",), "回到选曲", returned, 1.4, before_retry="Down", final_timeout=5)
        self.wait_menu()

    def wait_menu(self):
        self.wait("恢复菜单状态", 4, lambda: self.poll() and self.state == "menu"
                  and "[play] select " in self.log.rpartition("[play] return")[2])
        self.event("回到选曲")

    def quit(self):
        self.rpc("exit", f"--el started {self.started}")
        self.wait("调试会话退出", 10, lambda: not self.alive())
        final = self.target.shell(f"run-as {PACKAGE} cat {SESSION}", timeout=4).strip()
        if final != f"clean\t{self.pid}\t{self.started}\ttest":
            raise ValueError("没有正常退出本次测试会话")
        self.owned = False
        self.event("正常退出")

    def read_log(self):
        return self.song_log(self.save_log("log.txt", self.reader, 6).decode("utf-8", "replace"))

    def save_log(self, name, command, timeout):
        try:
            content = self.target.exec_out(command, timeout=timeout)
        except TimeoutError:
            if self.data.get("failure"):
                raise  # 已在失败取证，留出时间拿截图和线程状态。
            self.event("日志读取超时，重查一次", file=name)
            content = self.target.exec_out(command, timeout=timeout)
        (self.folder / name).write_bytes(content)
        return content

    def screenshot(self, name):
        if not self.target.shell(FOCUS, timeout=4, check=False).strip():
            raise ValueError("游戏未在前台，跳过截屏")
        content = self.target.exec_out("screencap -p", timeout=5)
        if not content.startswith(b"\x89PNG\r\n\x1a\n"):
            raise ValueError("截图不是 PNG")
        (self.folder / name).write_bytes(content)

    def failure(self, error):
        # 每项取证各自有时限。断线时也要把未取得哪项和原因留在本机。
        self.data["failure"] = str(error)
        self.event("失败", detail=str(error))
        issues = self.data["evidence_errors"] = []
        if self.asleep:
            self.deadline = self.now() + 10
            try:
                self.wake()
            except ERRORS as problem:
                issues.append(f"恢复屏幕，{problem}")
        if not self.owned:
            return
        for name, get in (("日志", self.read_log), ("截图", lambda: self.screenshot("failure.png")),
                          ("线程状态", self.threads), ("停止测试", self.stop)):
            try:
                get()
                self.event(name)
            except ERRORS as problem:
                issues.append(f"{name}，{problem}")
                self.event(name, detail=str(problem))

    def threads(self):
        if not self.pid or self.alive() != str(self.pid):
            raise ValueError("原游戏进程不在，无法读取线程状态")
        command = as_app(f"cat /proc/{self.pid}/task/*/stat")
        state = self.target.shell(command, timeout=5)
        (self.folder / "threads.txt").write_text(state, "utf-8")

    def stop(self):
        pid = self.alive()
        if pid and self.pid and pid != str(self.pid):
            raise ValueError("游戏 PID 已变，保留新进程")
        self.target.shell(f"am force-stop {PACKAGE}", timeout=5)
        self.owned = False
