"""单曲验收。仅 reference 不连接设备。调试包、隔离和核对见 docs/formats/sky.md。"""

import argparse
import json
import re
import sys
import time
from contextlib import contextmanager
from pathlib import Path

from pjd import config, play, play_device as device, sky_reference as ref
from pjd.apk import PACKAGE
from pjd.manager_compare import IMPORTED, compare
from pjd.manager_probe import MODS, ROOT, Probe
from pjd.sky_play import SkyGame, Scores
from pjd.sky_reference import SLOT, MOVED, PACK
from pjd.work_probe import wait_for
from pjd.work_verify import require

AREA = ROOT + "/test"
BASE = AREA + "/base"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["reference", "smoke", "full"])
    parser.add_argument("--sample", type=Path, help="本次 reference 输出的目录")
    args = parser.parse_args()
    cfg = config.load()
    if args.action == "reference":
        lab = cfg.root / "private/lab/D1" / str(time.time_ns())
        print(lab, flush=True)
        return ref.prepare(cfg, lab)
    if not args.sample:
        parser.error("需要 --sample 指向本次电脑参考目录")
    logs = cfg.logs / "D1" / f"{args.action}-{time.time_ns()}"
    print(logs, flush=True)
    doc = json.loads((args.sample / "reference.json").read_bytes())
    for slot in (SLOT, MOVED):
        require((args.sample / f"{slot}.tsv").read_bytes() == ref.expected_row(doc, slot), "电脑歌单不符")
    target = play.verified_target(cfg)
    smoke = args.action == "smoke"
    with isolated(target, logs), target.stage("V1" if smoke else "D1", 1800 if smoke else 3300):
        trial = Trial(target, logs, args.sample, doc, smoke)
        with target.stage("重做原版底", 1500):
            trial.build()
        with target.stage("真包与成绩", 1800 if smoke else 1500):
            trial.run()
    print("脚本核对通过。选曲歌名、成绩数字及系统授权需另核画面。")


@contextmanager
def isolated(target, logs):
    # 将先前试验整份收起。入口和演奏区同进同出，玩家四件始终只读。
    token = time.time_ns()
    before, after = f"files/test.before-{token}", f"files/test.sky-{token}"
    logs.mkdir(parents=True)
    player = device.player_hashes(target)
    play.write_result(logs, dict(before=before, after=after, player=player, **target.provenance))
    require(not target.shell(f"pidof {PACKAGE} {PACKAGE}:game {PACKAGE}:work", check=False).strip(),
            "请先退出本应用全部进程")
    target.shell(device.as_app(f"set -e; test ! -e {ROOT}/armed; "
                               f"if test -d files/test; then mv files/test {before}; fi; "
                               f"mkdir -p {AREA}; touch {ROOT}/armed {ROOT}/local-base"))
    try:
        yield
    finally:
        # 只停止本脚本开始后创建的测试进程。未完成的工作和异常现场整份保留。
        target.shell(f"am force-stop {PACKAGE}")
        wait_for(lambda: not target.shell(f"pidof {PACKAGE} {PACKAGE}:game {PACKAGE}:work",
                                         check=False).strip(), 8, "退出隔离试验")
        target.shell(device.as_app(f"set -e; mv files/test {after}; "
                                   f"if test -d {before}; then mv {before} files/test; fi"))
        final = device.player_hashes(target)
        (logs / "after.json").write_text(json.dumps(final), "utf-8")
        require(player == final, "玩家文件发生变化，立即停止")


class Trial:
    def __init__(self, target, logs, lab, doc, smoke):
        self.target, self.logs, self.lab, self.doc, self.smoke = target, logs, lab, doc, smoke
        self.probe = Probe(target, logs / "manager")
        require(self.probe.exists(ROOT + "/local-base"), "缺少独立底")
        self.scores = Scores(doc)

    def run(self):
        if self.smoke:
            self.receive(ref.ZIP)
        else:
            self.visit("official", None, perform=True, during=lambda game: self.receive(ref.FOLDER, game))
        self.apply(SLOT)
        self.visit("extreme", SLOT, perform=True)
        self.visit("restart", SLOT)
        if self.smoke:
            return
        self.call("disable", id=PACK)
        report = self.call("list")
        require(report["pending"] and not report["packs"][0]["enabled"], "停用后未标待应用")
        self.verify_layer(SLOT)
        self.visit("pending", SLOT, during=self.unmount)
        require(self.call("open")["state"] == "ready", "上局结束后未能开库清理")
        self.target.shell(device.as_app(f"test ! -e {self.previous_layer}"))
        self.visit("disabled", None)
        self.call("enable", id=PACK)
        self.apply(SLOT)
        self.visit("enabled", SLOT)
        self.call("delete", id=PACK)
        self.apply(None)
        self.visit("deleted", None)
        self.receive(ref.ZIP)
        self.apply(SLOT)
        self.visit("again", SLOT)
        self.visit("without", None, without=True)
        self.visit("normal", SLOT)
        # 正常删包保留登记。另用一个空库，不能伪改原库的登记或运行号。
        self.target.shell(device.as_app(f"mv {MODS} {AREA}/first-mods"))
        self.receive(ref.RESERVE)
        self.call("disable", id=self.doc["reserve"])
        self.receive(ref.SEVEN)
        self.apply(MOVED)
        self.visit("moved", MOVED)
        self.call("finish")

    def build(self):
        if not self.smoke:
            job = self.probe.send("device-base")
            self.probe.progress(job)
            staged = f"ls -d {BASE}/.building-pjdfa-* 2>/dev/null || :"
            wait_for(lambda: self.target.shell(device.as_app(staged)).strip(), 120, "做底进入暂存")
            require("ok" in self.probe.call("kill-worker", target=job), "未能中断本次做底")
            result = self.probe.result(job)
            require(result.get("error", {}).get("code") == "interrupted", "做底未按预期中断")
            self.target.shell(device.as_app(f"test ! -e {BASE}/{self.doc['base']}"))
            wait_for(lambda: not self.probe.exists(f"{AREA}/work-state/active.json"), 20, "做底中断核对")
        job = self.probe.send("device-base")
        reply = self.probe.result(job, timeout=1500) if self.smoke else self.probe.measure(job, timeout=1500)
        require(reply.get("ok", {}).get("key") == self.doc["base"], "设备底键不同")
        info = json.loads((self.probe.logs / f"{job}.reply").read_bytes())
        print(f"设备做底 {info['elapsedMs']} ms", flush=True)
        expected = {self.doc["base"] + "/" + n: row for n, row in self.doc["files"].items()}
        compare(self.logs, "base", expected, self.inventory(BASE))

    def inventory(self, root, *, mounted=False):
        command = ('set -e; cd ' + root + '; record() { stat -c %s "$1"; sha256sum "$1"; }; '
                   'find . -type f | while IFS= read -r f; do record "$f"; done')
        if mounted:
            # 影片、谱和音轨可以留在库和缓存里，目录清单本身覆盖不到。
            command += ('; while IFS="\t" read -r virtual file size; do '
                        'record "./$file"; done < files.map')
        lines = self.target.shell(device.as_app(command), timeout=60).splitlines()
        result = {}
        for size, digest in zip(lines[::2], lines[1::2], strict=True):
            sha, path = digest.split(maxsplit=1)
            result[path.removeprefix("./")] = [int(size), sha]
        require(result, "文件清单为空")
        return result

    def call(self, operation, **params):
        with self.target.stage(operation, 180):
            op = operation if operation == "finish" else "device-" + operation
            result = self.probe.call(op, **params)
            require("ok" in result, f"{operation} 失败，{result.get('error')}")
            return result["ok"]

    def receive(self, name, game=None):
        with self.target.stage(f"导入 {name}", 180):
            source = self.probe.upload(self.lab / name)
            job = self.probe.send("device-import", source=source, imported=IMPORTED)
            if self.smoke:
                reply = self.probe.result(job)
            elif name == ref.RESERVE:
                reply = self.probe.measure(job)
            else:
                asleep = False

                def wake():
                    nonlocal asleep
                    self.target.shell("input keyevent KEYCODE_WAKEUP; wm dismiss-keyguard")
                    asleep = False

                def intervene(second):
                    nonlocal asleep
                    # 华为可能在熄屏约五秒后冻结导入，亮屏后仍须由原工作进程完成。
                    if asleep and second == 6:
                        wake()
                    if second:
                        return
                    require(self.probe.active(job), "干预前工作已经结束")
                    if game:
                        game.rpc("resume", "")
                        require(self.target.shell(device.FOCUS).strip(), "没有返回开着的游戏")
                    elif name == ref.ZIP:
                        self.target.shell("input keyevent KEYCODE_HOME")
                        shell = ('home=$(cmd package resolve-activity --brief -a android.intent.action.MAIN '
                                 '-c android.intent.category.HOME | tail -1 | cut -d/ -f1); '
                                 'dumpsys window | grep mCurrentFocus | grep -Fq "$home/" && echo home')
                        require(self.target.shell(shell).strip() == "home", "没有切到桌面应用")
                    else:
                        self.target.shell("input keyevent KEYCODE_SLEEP")
                        asleep = True
                        require("Asleep" in self.target.shell("dumpsys power | grep mWakefulness="), "未能锁屏")
                    require(self.probe.active(job), "切换前台时导入已经结束")

                try:
                    reply = self.probe.measure(job, intervene=intervene)
                finally:
                    if asleep:
                        wake()
            require("ok" in reply, f"未能导入 {name}，{reply.get('error')}")
            if name != ref.RESERVE:
                ref.accepted(reply["ok"])

    def apply(self, slot):
        self.call("apply")
        self.verify_layer(slot)

    def verify_layer(self, slot):
        current = json.loads(self.target.shell(device.as_app(f"cat {MODS}/current")))["result"]
        require(re.fullmatch(r"applied/[0-9]+/result\.json", current), "结果路径无效")
        result = json.loads(self.target.shell(device.as_app(f"cat {MODS}/{current}")))
        require(result["packs"] == ([PACK] if slot else []), "应用的包不对")
        if slot:
            layer = current.removesuffix("/result.json")
            roster = self.target.exec_out(device.as_app(f"cat {MODS}/{layer}/tables/roster.tsv"))
            (self.logs / f"{self.probe.sequence}-roster.tsv").write_bytes(roster)
            require(roster == (self.lab / f"{slot}.tsv").read_bytes(), "手机和电脑的歌单不同")

    def unmount(self, game):
        current = self.target.shell(device.as_app(f"cat {AREA}/mounted")).strip()
        require(current.isdecimal(), "运行中的游戏未登记挂载编号")
        path = self.previous_layer = f"{MODS}/applied/{current}"
        before = self.inventory(path, mounted=True)
        self.apply(None)
        compare(self.logs, "mounted", before, self.inventory(path, mounted=True))
        game.rpc("resume", "")

    def visit(self, label, slot, *, perform=False, without=False, during=None):
        folder = self.logs / label
        folder.mkdir()
        data = dict(mode="judge", delay_ms=0, without=without, slot=slot)
        game = SkyGame(self.target, folder, data, self.target.active_now() + 720)
        official = label == "official"
        try:
            song = game.inspect(slot, official)
            if label == "extreme":
                self.scores.before_song(game)
            if perform:
                game.complete(song)
            if during:
                game.sampling = False
                with self.target.stage("游戏开着时操作管理器", 180):
                    during(game)
                    game.wait("原进程回到菜单", 12, lambda: game.poll() and game.state == "menu")
            game.quit()
            self.scores.check(game, slot, official, label == "extreme")
        except play.ERRORS as error:
            game.failure(error)
            raise
        finally:
            play.write_result(folder, data)
            require(device.player_hashes(self.target) == self.probe.player, "玩家文件发生变化，立即停止")
        print(f"{label} 通过，PID {game.pid}", flush=True)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
