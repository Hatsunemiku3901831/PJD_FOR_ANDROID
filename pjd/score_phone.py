"""C2 调试局。只读玩家区摘要，坏件替换只在 test 内进行，原件改名保留。"""

import argparse
import json
import re
import sys
import time
import zlib

from pjd import config, play, score_check, song_layer
from pjd.play_device import Game, SESSION, as_app, level, player_hashes, position

DATABASE = "files/test/records.sqlite3"
MODS = "files/test/mods"
ACTIONS = ("official", "song", "resume", "remap", "bad-db", "bad-row")


class ScoreGame(Game):
    def rpc(self, operation, args):
        if operation == "play":
            args += " --ez scores true"
            if self.data["action"] != "official":
                args += " --ez layer true"
            if self.data.get("without"):
                args += " --ez withoutMods true"
        super().rpc(operation, args)

    def poll(self):
        log = super().poll()
        if self.data["action"] == "song" and self.phase == "演奏":
            for name, text in (("long", song_layer.LONG), ("short", song_layer.SHORT)):
                if name not in self.data and f"[scores] lyric bytes={len(text.encode())}\n" in log:
                    self.screenshot(name + ".png")
                    self.data[name] = self.now()
        return log

    def inspect_levels(self):
        for target, expected in ((3, 251), (4, 120)):
            for _ in range(5):
                order, row = position(self.poll())
                previous = level(row)
                if previous == target:
                    break
                self.press(("Right" if previous < target else "Left",), "切换难度",
                           lambda log: level(position(log)[1]) != previous, 1)
            count = len([pv for pv in order if pv > 0])
            self.data[play.LEVELS[target]] = count
            self.screenshot(play.LEVELS[target] + ".png")
            if level(row) != target or count != expected:
                raise ValueError(f"{play.LEVELS[target]} 预期 {expected} 首，见 {row}，实有 {count} 首")


def stack(log, *, lyrics):
    maxima = {}
    for tid, guest, gate, used, free in re.findall(
            r"\[hook-stack\] tid=(\d+) guest=([a-f0-9]+) gate=(\d+) event=\d+ used=(\d+) free=(\d+)", log):
        if int(used) + int(free) != 524288 or int(free) <= 262144:
            raise ValueError(f"线程 {tid} 门 {gate} 的 512 KiB 栈余量 {free} 不足")
        key = f"{tid}/{guest}/{gate}"
        maxima[key] = max(maxima.get(key, 0), int(used))
    gates = {key.split("/")[-1] for key in maxima}
    if not any("/1001/" in key for key in maxima) or "18" not in gates or (lyrics and "17" not in gates):
        raise ValueError(f"缺少主线程或真实回调栈记录 {maxima}")
    return maxima


def record(game, stage):
    path = game.folder / f"{stage}.sqlite3"
    path.write_bytes(game.target.exec_out(as_app(f"cat {DATABASE}")))
    match = [payload for key, rev, rules, mode, payload in score_check.read_db(path)
             if (key, rev, rules, mode) == game.data["identity"]]
    if len(match) != 1 or len(match[0]) != 4592:
        raise ValueError("没有本曲、当前修订、规则及模式对应的唯一成绩")
    return f"{zlib.crc32(match[0]):08x}"


def roster(target, pv):
    relative = json.loads(target.shell(as_app(f"cat {MODS}/current")))["result"]
    if not re.fullmatch(r"applied/[0-9]+/result\.json", relative):
        raise ValueError("隔离试验层的指针无效")
    path = MODS + "/" + relative.removesuffix("result.json") + "tables/roster.tsv"
    line = target.shell(as_app(f"cat {path}")).strip()
    match = re.fullmatch(r"(\d+)\t([a-z0-9-]+-900/pv-900)\t([a-f0-9]{64})\t1", line)
    if not match or (pv and int(match[1]) != pv):
        raise ValueError(f"请挂载匹配的 900 号单曲试验层，当前要求运行号 {pv or '不限'}")
    return path, (match[2], match[3], score_check.RULES, 0)


def positive(game, action):
    data = game.data
    pv = {"official": 40, "song": 900, "resume": 900, "remap": 904}[action]
    if pv != 40:
        _, data["identity"] = roster(game.target, pv)
    if action in ("resume", "remap"):
        data["before_crc"] = record(game, "before")
    game.launch("judge", 0)
    game.enter()
    if action == "official":
        game.inspect_levels()
    game.select(pv, "Extreme")
    game.screenshot("selection.png")
    if action in ("official", "song"):
        song = play.Song(pv, "Extreme", 201.1)
        result = play.result_fields(game.perform(song.seconds), song)
        data.update(result)
        if not result["all_cool"]:
            raise ValueError("判定演奏未全 COOL")
        game.back()
        game.screenshot("return.png")
    log = game.read_log()
    game.quit()
    data["stack"] = stack(log, lyrics=action == "song")
    if pv == 40:
        if "[scores] songs=0 db=memory" not in log:
            raise ValueError("原版没有使用内存库")
        return
    if "[scores] songs=1 db=file" not in log:
        raise ValueError("未连接一首导入歌")
    data["after_crc"] = record(game, "after")
    if action == "song":
        if not data.get("long", 0) < data.get("short", 0) or "long" not in data:
            raise ValueError("缺少长行、短行画面")
    else:
        expected = f"[scores] load pv={pv} data={data['before_crc']}"
        if expected not in log or data["after_crc"] != data["before_crc"]:
            raise ValueError("读档门回读与独立 SQLite 库记录不同")
    data["original"] = re.findall(r"\[scores\] (?:load|commit) official=([a-f0-9]+)", log)
    if len(data["original"]) < 2 or len(set(data["original"])) != 1:
        raise ValueError("原版 300 槽发生变化或缺少回读，需逐项复查")


def negative(game, action):
    target = game.target
    path, _ = roster(target, None)
    bad_db = action == "bad-db"
    if bad_db:
        path = DATABASE
    serial = str(time.time_ns())
    old, failed = f"files/test/original-{serial}", f"files/test/bad-{serial}"
    write = "printf %s bad-sqlite-file" if bad_db else f"sed 's/^[0-9][0-9][0-9]/700/' {old}"
    error = "SQLite" if bad_db else "roster.tsv:1"

    def save():
        return target.shell(as_app("cd files/test/save && find . -type f -exec sha256sum {} \\; | sort"))

    before = save()
    if not before.strip():
        raise ValueError("未取得隔离存档摘要")
    game.cool(first=True)
    game.wake()
    target.shell(as_app(f"test -f {path} && mv {path} {old}"))
    try:
        target.shell(as_app(f"{write} > {path}"))
        initial = target.shell(as_app(f"sha256sum {path}"))
        session = target.shell(as_app(f"cat {SESSION}"))
        game.rpc("play", "--es autoplay judge --ei delay_ms 0")

        def stopped():
            current = target.shell(as_app(f"cat {SESSION}"))
            return current != session and current.startswith("starting\t") and not game.alive()

        game.wait("坏件在打开存档前退出", 45, stopped)
        log = game.read_log()
        if error not in log or "fs mount savedata:" in log or before != save():
            raise ValueError("坏件诊断、存档摘要或启动时机不符")
        if target.shell(as_app(f"sha256sum {path}")) != initial:
            raise ValueError("坏件被改写")
        game.data.update(without=True, save_hashes=before.splitlines())
        game.launch("judge", 0)
        game.enter()
        game.screenshot("without-mods.png")
        game.quit()
        if "[scores] songs=0 db=memory" not in game.log:
            raise ValueError("不带 MOD 启动仍打开了成绩文件")
    finally:
        if game.alive():
            raise ValueError(f"进程仍在，保留现场，隔离原件在 {old}")
        target.shell(as_app(f"if [ -f {path} ]; then mv {path} {failed} || exit 1; fi; mv {old} {path}"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=ACTIONS)
    action = parser.parse_args().action
    cfg = config.load(require_inputs=False)
    target = play.verified_target(cfg)
    folder = cfg.logs / "C2" / f"{action}-{time.time_ns()}"
    folder.mkdir(parents=True)
    print(folder, flush=True)
    data = dict(action=action, mode="judge", delay_ms=0, player_before=player_hashes(target))
    game = ScoreGame(target, folder, data, target.active_now()+400)
    if game.alive():
        raise ValueError("已有游戏进程，保留当前会话")
    try:
        if action.startswith("bad-"):
            negative(game, action)
        else:
            positive(game, action)
    except play.ERRORS as error:
        game.failure(error)
        raise
    finally:
        data["player_after"] = player_hashes(target)
        play.write_result(folder, data)
        if data["player_before"] != data["player_after"]:
            raise ValueError("玩家区摘要变化")
    print(f"{action} 自动检查通过，截图另验")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
