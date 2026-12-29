"""在一次隔离会话内逐步重启验收四层。不操作玩家库。"""

import json
import re
import shlex
import time

from pjd import play, play_device as device, refresh, score_check, sky
from pjd.manager_probe import MODS
from pjd.score_phone import DATABASE
from pjd.showcase import ShowcaseGame
from pjd.showcase_changes import changes
from pjd.showcase_packs import LOGO
from pjd.sky_play import crc
from pjd.work_verify import require


def run(cfg, lab, sample, entries):
    doc = json.loads((sample / "reference.json").read_bytes())
    logs = cfg.logs / "D2" / f"changes-{time.time_ns()}"
    target = play.verified_target(cfg)
    with sky.isolated(target, logs):
        trial = sky.Trial(target, logs, sample, doc, True)
        with target.stage("独立底", 1500):
            trial.build()
        session = Session(lab, trial)
        with target.stage("四层六种操作", 3600):
            changes(session.call, entries, session.inspect)
    print(f"请核对衣装、标志声音和实际画面，记录在 {logs}")


class Session:
    def __init__(self, lab, trial):
        self.lab = lab
        self.trial = trial
        self.saved = {}

    def call(self, operation, **params):
        if operation == "import":
            params["source"] = self.trial.probe.upload(self.lab / params["source"])
        return self.trial.call(operation, **params)

    def inspect(self, stage, result, listing):
        require(re.fullmatch(r"applied/[0-9]+/result\.json", result), "应用路径不符")
        folder = self.trial.logs / stage
        folder.mkdir()
        (folder / "list.json").write_text(json.dumps(listing, ensure_ascii=False), "utf-8")
        expected = json.loads((self.lab / (stage + ".json")).read_bytes())
        files = json.loads((self.lab / (stage + "-files.json")).read_bytes())
        live = compare(stage, expected, listing)
        path = MODS + "/" + result.removesuffix("/result.json")
        roster = self.trial.target.exec_out(device.as_app(f"cat {path}/tables/roster.tsv"))
        (folder / "roster.tsv").write_bytes(roster)
        require(roster == files["roster"].encode(), f"{stage} 实机歌单与电脑不一致")
        if live:
            self.logo(path, files["logo"], folder)
        targets = {int(n): (key, rev, score_check.RULES, 0) for n, key, rev, _ in
                   (line.split("\t") for line in files["roster"].splitlines())}
        if not live:
            self.visit(folder / "stock", 40, "Hard", None, False, 0)
        else:
            for original, difficulty in [(133, "ExExtreme"), (27, "Hard")]:
                slot = live[original]
                self.visit(folder / str(original), slot, difficulty, targets[slot],
                           stage in ("old", "other"), len(targets))
        print(stage, "通过", flush=True)

    def logo(self, path, expected, folder):
        table = self.trial.target.exec_out(device.as_app(f"cat {path}/files.map"))
        (folder / "files.map").write_bytes(table)
        rows = [line.split("\t") for line in table.decode().splitlines()]
        matches = [row for row in rows if row[0].endswith("/" + LOGO.name)]
        require(len(matches) == 1, "开场声音映射缺失或重复")
        name, source, _ = matches[0]
        command = f"cd {path} && sha256sum {shlex.quote('./' + source)}"
        digest = self.trial.target.shell(device.as_app(command)).split()[0]
        require({name: digest} == expected, "开场声音没有跟随次序和更新")

    def visit(self, folder, slot, difficulty, identity, perform, count):
        folder.mkdir()
        target = self.trial.target
        data = dict(mode="judge", delay_ms=0, without=False, slot=slot)
        game = ChangeGame(target, folder, data, target.active_now() + 720, refresh.Trial(60, "memory"))
        try:
            game.launch("judge", 0)
            game.enter()
            game.select(slot, difficulty)
            if folder.parent.name == "old" and folder.name == "27":
                game.wear(slot, "緑牡丹")
            game.screenshot("selection.png")
            if perform:
                result = play.result_fields(game.perform(600), play.Song(slot, difficulty, 600))
                require(result["all_cool"], "未打完或未全 COOL")
                data.update(result)
                game.back()
            game.quit()
            log = game.read_log()
            require(f"[scores] songs={count} db={'file' if count else 'memory'}" in log, "成绩库挂载不符")
            require("CRASH" not in log and "FATAL " not in log, "本局发生异常")
            play.summarize_memory(game)
            self.scores(folder, identity, log, slot, perform)
        except play.ERRORS as error:
            data["failure"] = str(error)
            if game.owned:
                game.failure(error)
            raise
        finally:
            play.write_result(folder, data)
            require(device.player_hashes(target) == self.trial.probe.player, "玩家文件发生变化，立即停止")

    def scores(self, folder, identity, log, slot, perform):
        file = folder / "records.sqlite3"
        file.write_bytes(self.trial.target.exec_out(device.as_app(f"cat {DATABASE}")))
        rows = {row[:4]: row[4] for row in score_check.read_db(file)}
        require(all(rows.get(key) == data for key, data in self.saved.items()), "历史成绩被清除或变动")
        if identity is None:
            return
        require(identity in rows and len(rows[identity]) == 4592, "缺少当前成绩")
        if perform:
            self.saved[identity] = rows[identity]
        else:
            require(identity in self.saved and f"[scores] load pv={slot} data={crc(rows[identity])}" in log,
                    "重启后未回读相同的成绩")


class ChangeGame(ShowcaseGame):
    def rpc(self, operation, args):
        if operation == "play":
            args += " --ez fs true"
        super().rpc(operation, args)


def compare(stage, expected, listing):
    require(not listing["pending"] and not listing["bootError"], f"{stage} 仍有待应用或启动错误")
    require([p["id"] for p in listing["packs"]] == [p["id"] for p in expected["packs"]], f"{stage} 顺序不同")
    active = {}
    for want, found in zip(expected["packs"], listing["packs"]):
        require(want["enabled"] == found["enabled"], f"{stage} 开关不同")
        if not want["enabled"]:
            continue
        for section in ("songs", "costumes", "items"):
            field = "slot" if section == "songs" else "id"
            before = [(row["title"], row["status"], row.get(field)) for row in want[section]]
            after = [(row["title"], row["status"], row["slot"]) for row in found[section]]
            require(before == after, f"{stage} 的 {section} 名称、状态或编号不同")
        active.update({r["original"]: r["slot"] for r in found["songs"] if r["status"] == "ok"})
    return active
