"""自制曲号、成绩和设备应答。演奏经原假 adb，管理器经真实请求/应答文件解析。"""

import json
import re
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from pjd import phone, score_check, sky
from pjd.sky_play import crc
from pjd.sky_reference import KEY, PACK, expected_row
from tests.test_play import FakeAdb


class Device(FakeAdb):
    doc = dict(charts=dict(revision="a" * 64), reserve="test")
    official = bytes(300 * 0x11F4)
    data = b"a" * 4592

    def __init__(self, root, fault):
        super().__init__(fault)
        self.doc = dict(self.doc, base="base", files={"item": [2, "1" * 64]})
        self.root = root
        self.slot = self.applied = None
        self.pending = self.reserved = self.scored = False
        self.jobs = {}
        self.logs = []
        self.sources = []
        self.locked_for = None
        self.finished = True
        for slot in (983, 984):
            (root / f"{slot}.tsv").write_bytes(expected_row(self.doc, slot))
        score_check.database(root / "blank", [])
        key = "other" if fault == "identity" else KEY
        score_check.database(root / "result", [(key, "a" * 64, score_check.RULES, 0, self.data)])

    def push(self, path, remote, timeout=30):
        if remote.endswith(".json"):
            self.request = json.loads(path.read_bytes())

    def manage(self, step):
        op = self.request["operation"]
        args = self.request["request"]
        result = {}
        if op == "device-import":
            name = args["source"]
            self.sources.append(name)
            if name == "reserve":
                self.reserved = True
            else:
                result = dict(packs=[dict(id=PACK, result="imported")])
        elif op == "device-list":
            result = dict(pending=self.pending, packs=[dict(id=PACK, enabled=False)])
        elif op == "device-open":
            result = dict(state="ready")
        elif op == "device-base":
            result = dict(key="base")
        elif op == "kill-worker":
            self.jobs[args["target"]] = dict(error=dict(code="interrupted"))
        elif op in ("device-disable", "device-delete"):
            self.pending = args["id"] == PACK
        elif op == "device-enable":
            self.pending = False
        elif op == "device-apply":
            self.applied = None if self.pending else 984 if self.reserved else 983
            self.pending = False
        self.jobs[step] = dict(ok=result)
        self.ready = self.now + 1 if op in ("device-import", "device-base") else self.now
        if args.get("source") == "sky.7z" and self.fault == "frozen":
            self.ready = float("inf")
        return "Status: ok"

    def answer(self, cmd):
        if cmd.startswith("mkdir ") or "test.before-" in cmd or "first-mods" in cmd:
            return ""
        if "find . -type f" in cmd:
            applied = self.running and self.applied != self.slot
            changed = applied and self.fault == "mounted"
            result = "2\n" + ("2" if changed else "1") * 64 + "  ./base/item\n"
            if "done < files.map" in cmd:
                changed = applied and self.fault == "chart"
                result += "2\n" + ("4" if changed else "3") * 64 + "  ./../../cache/extreme.dsc\n"
            return result
        if ".building-pjdfa-" in cmd:
            return "stage"
        if "resolve-activity" in cmd:
            return "home"
        if "test ! -e" in cmd:
            return ""
        if "work-state/active.json" in cmd:
            return "busy" if self.fault == "busy" else ""
        if "test -f" in cmd and sky.ROOT in cmd:
            if "active.json" in cmd or (".json" in cmd and self.now < self.ready):
                return ""
            return "ready"
        if cmd.startswith("pidof ") and ":game " in cmd:
            return ""
        if ".LibraryProbeActivity" in cmd:
            return self.manage(int(cmd.rsplit(" ", 1)[1]))
        if sky.AREA + "/probe/" in cmd:
            step = int(re.search(r"/(\d+)\.json", cmd)[1])
            return json.dumps(dict(reply=self.jobs[step], limits={}, elapsedMs=1000))
        if sky.MODS + "/current" in cmd:
            return '{"result":"applied/1/result.json"}'
        if sky.MODS + "/applied/" in cmd:
            if "roster.tsv" in cmd:
                return expected_row(self.doc, self.applied)
            return json.dumps(dict(packs=[PACK] if self.applied else []))
        if sky.AREA + "/mounted" in cmd:
            return "1"
        if cmd.startswith("dumpsys power") and self.sleep_at is not None:
            return "mWakefulness=Asleep"
        if "KEYCODE_WAKEUP" in cmd and self.sleep_at is not None:
            self.locked_for = self.now - self.sleep_at
            self.ready = self.now + 1
        if "--es op resume" in cmd:
            self.reply = re.search(r"--el id (\d+)", cmd)[1] + "\n返回测试"
            return ""
        if "--es op play" in cmd:
            assert "--ez managerLibrary true" in cmd and "--ez scores true" in cmd
            self.slot = None if "--ez withoutMods true" in cmd else self.applied
            self.logs.append(self.slot)
            if self.fault == "official" and len(self.logs) == 2:
                self.official = b"x" + self.official[1:]
            self.extreme = False
            answer = super().answer(cmd)
            self.log += "[scores] songs=" + ("1 db=file\n" if self.slot else "0 db=memory\n")
            self.log += f"[scores] load official={crc(self.official)}\n"
            self.log += f"[scores] commit official={crc(self.official)}\n"
            if self.slot and self.scored:
                pv = 983 if self.fault == "stale" else self.slot
                self.log += f"[scores] load pv={pv} data={crc(self.data)}\n"
            return answer
        if cmd.startswith("echo pid="):
            snapshot = super().answer(cmd)
            if self.phase == "结算" and self.slot:
                self.scored = True
            return (snapshot.replace("135", str(self.slot or 40)).replace("47.0s [nvn]", "170.0s [nvn]"))
        if "records.sqlite3.slots" in cmd:
            return self.official
        if "records.sqlite3" in cmd and "sha256sum" not in cmd:
            return (self.root / ("result" if self.scored else "blank")).read_bytes()
        return super().answer(cmd)


class SkyTests(unittest.TestCase):
    def run_case(self, smoke=False, fault=""):
        lab = Path(self.enterContext(tempfile.TemporaryDirectory()))
        fake = Device(lab, fault)
        target = phone.Phone("fake-adb", "test-serial", None)
        target.push = fake.push
        target.provenance = {}
        logs = lab / "logs"
        with patch("subprocess.run", fake.run), patch("time.sleep", fake.sleep), patch(
                "time.monotonic", lambda: fake.now), patch("pjd.manager_probe.work_probe.Probe") as meter:
            meter.return_value.sample.return_value = 1024
            with sky.isolated(target, logs):
                trial = sky.Trial(target, logs, lab, fake.doc, smoke)
                trial.build()
                trial.run()
            self.assertEqual(meter.called, not smoke)
        return fake

    def test_smoke(self):
        fake = self.run_case(smoke=True)
        self.assertEqual(fake.logs, [983, 983])
        self.assertEqual(fake.sources, ["sky.zip"])
        self.assertFalse(fake.samples)

    def test_all_rows_and_remap(self):
        fake = self.run_case()
        self.assertEqual(fake.logs, [None, 983, 983, 983, None, 983, None, 983, None, 983, 984])
        self.assertEqual(fake.sources, ["For The Sky mod", "sky.zip", "reserve", "sky.7z"])

    def test_old_runtime_number_cannot_pass(self):
        with self.assertRaisesRegex(ValueError, "读档门"):
            self.run_case(fault="stale")

    def test_screen_freeze_resumes_without_reimport(self):
        fake = self.run_case(fault="frozen")
        self.assertEqual(fake.locked_for, 6)
        self.assertEqual(fake.sources.count("sky.7z"), 1)

    def test_identity_cannot_come_from_response(self):
        with self.assertRaisesRegex(ValueError, "唯一对应成绩"):
            self.run_case(smoke=True, fault="identity")

    def test_official_change_even_when_crc_matches_log(self):
        with self.assertRaisesRegex(ValueError, "300 个成绩槽发生变化"):
            self.run_case(smoke=True, fault="official")

    def test_apply_cannot_change_mounted_files(self):
        with self.assertRaisesRegex(ValueError, "mounted.*摘要不同"):
            self.run_case(fault="mounted")

    def test_apply_cannot_change_external_chart(self):
        with self.assertRaisesRegex(ValueError, "mounted.*extreme.dsc"):
            self.run_case(fault="chart")

    def test_busy_journal_prohibits_launch(self):
        with self.assertRaisesRegex(ValueError, "工作进程"):
            self.run_case(smoke=True, fault="busy")
