"""隔离演奏、菜单与成绩对照。读取的始终是调试游戏一侧的 files/test。"""

import re
import zlib

from pjd import play, play_device as device, refresh, score_check
from pjd.manager_probe import ROOT
from pjd.score_phone import DATABASE
from pjd.sky_reference import KEY, MOVED, SLOT
from pjd.work_verify import require


class LibraryGame(device.Game):
    functional = True

    def worker_busy(self):
        # 只在管理器已应答后启动。服务空闲时会驻留 30 秒，按隔离库的工作日志判定。
        check = f"if test -e {ROOT}/test/work-state/active.json; then echo busy; fi"
        return self.target.shell(device.as_app(check)).strip()

    def rpc(self, operation, args):
        if operation == "play":
            args += " --ez managerLibrary true --ez scores true"
            if self.data["without"]:
                args += " --ez withoutMods true"
        super().rpc(operation, args)


class SkyGame(LibraryGame):
    def cool(self, *, first=False, trigger=None):
        battery, thermal = trigger or self.reading()
        require(not self.overheated(battery, thermal), f"到达功能热停线 {battery} °C，热状态 {thermal}")

    def new_recorder(self):
        return refresh.Temperature(self)

    def inspect(self, slot, official):
        with self.target.stage("启动并核选曲", 180):
            self.launch("judge", 0)
            self.enter()
            difficulty = "Hard" if official else "Extreme"
            self.select(slot or 40, difficulty)
            order, row = device.position(self.log)
            present = set(order).intersection((SLOT, MOVED))
            require(present == ({slot} if slot else set()), f"选曲中实际有 {present}，期望 {slot}")
            self.screenshot("selection.png")
            self.data["order"] = order
            return play.Song(row["pv"], difficulty, 272.18401 if slot else 201.1)

    def complete(self, song):
        # 两首歌曲都超过 180 秒。按首判和中段的上屏时间分步，不顺延整表截止。
        with self.target.stage("首判", 180):
            self.begin_song()
            start = float(re.search(r"([\d.]+)s \[play\] begin\b", self.log)[1])
        with self.target.stage("演奏前半", 180):
            def halfway():
                frames = re.findall(r"([\d.]+)s \[nvn\] on-screen up to frame", self.poll())
                return frames and float(frames[-1]) - start >= song.seconds / 2

            self.wait("演奏中段", 180, halfway, interval=1)
            self.event("中段")
        with self.target.stage("演奏后半", 180):
            result = play.result_fields(self.wait_result(song.seconds / 2), song)
            self.data.update(result)
            require(result["all_cool"], "没有全 COOL")
        with self.target.stage("结算返回", 180):
            self.back()


def crc(data):
    return f"{zlib.crc32(data):08x}"


class Scores:
    def __init__(self, doc):
        self.identity = (KEY, doc["charts"]["revision"], score_check.RULES, 0)
        self.official = self.saved = None

    def check(self, game, slot, official, first):
        log = game.read_log()
        require("CRASH" not in log and "FATAL " not in log, "本局发生异常")
        expected = "1 db=file" if slot else "0 db=memory"
        require(f"[scores] songs={expected}" in log, "游戏实际挂载歌曲数量或成绩库类型错误")
        archived = f"{DATABASE}.slots-{game.started}"
        slots = game.target.exec_out(device.as_app(f"mv {DATABASE}.slots {archived} && cat {archived}"))
        (game.folder / "official.bin").write_bytes(slots)
        history = re.findall(r"\[scores\] (load|commit) official=([a-f0-9]+)", log)
        require(len(slots) == 300 * 0x11F4 and history and history[-1] == ("commit", crc(slots)),
                "缺少本局原版成绩槽或末次提交与槽不同")
        if self.official is None:
            self.official = slots
        else:
            require(slots == self.official, "原版 300 个成绩槽发生变化")
            require(any(k == "load" for k, _ in history) and all(v == crc(slots) for _, v in history),
                    "原版成绩缺少回读或中途改变")
        if official:
            return
        copy = game.folder / "records.sqlite3"
        copy.write_bytes(game.target.exec_out(device.as_app(f"cat {DATABASE}")))
        rows = [row[4] for row in score_check.read_db(copy) if row[:4] == self.identity]
        require(len(rows) == 1 and len(rows[0]) == 4592, "未得到唯一对应成绩")
        loaded = re.findall(rf"\[scores\] load pv={slot} data=([a-f0-9]+)", log)
        if first:
            # 新测试区首局可能还没有 LOAD。核首判前落盘的空槽，重启后必须看到 LOAD。
            require(self.previous != rows[0], "试打前后扩展成绩未变")
            self.saved = rows[0]
        elif slot:
            require(loaded and all(v == crc(self.saved) for v in loaded), "读档门未按本次运行号读回原成绩")
        require(rows[0] == self.saved, "扩展成绩负载已改变")
        game.data.update(score_crc=crc(rows[0]), official_crc=crc(slots))

    def before_song(self, game):
        copy = game.folder / "before.sqlite3"
        copy.write_bytes(game.target.exec_out(device.as_app(f"cat {DATABASE}")))
        self.previous = next((row[4] for row in score_check.read_db(copy) if row[:4] == self.identity), None)
