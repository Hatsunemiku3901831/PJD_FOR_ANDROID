"""用自制的列表、画面和应答验 D2 的判断，不访问设备。"""

import io
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from PIL import Image

from pjd import phone, play_device, showcase
from pjd.showcase_cases import CASES, REASONS, locate, motion
from pjd.showcase_lab import sample
from tests.test_sky import Device


def listing(pv, kind, notes=()):
    song = dict(original=pv, status="ok", id="曲", slot=964)
    pack = dict(id="包", enabled=True, songs=[song])
    return dict(pending=False, bootError=None, packs=[pack], pv={"曲": dict(shown=kind, notes=notes)})


class ShowcaseTests(unittest.TestCase):
    def test_capture_in_isolated_library(self):
        class Display(Device):
            frames = 0

            def answer(self, cmd):
                if cmd == "screencap -p":
                    if self.phase == "演奏":
                        self.frames += 1
                        if self.frames == 6:
                            self.fault = ""
                    stream = io.BytesIO()
                    Image.new("L", (64, 36), 20).save(stream, format="PNG")
                    return stream.getvalue()
                result = super().answer(cmd)
                if "--es op play" in cmd:
                    self.log += "present tick 60 Hz, interval mode display\nwindow frame rate 60 fps\n"
                    self.log += "display timing: refresh 16.666 ms\n"
                return result

        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        fake = Display(root, "never-finish")
        fake.applied = 983
        target = phone.Phone("fake-adb", "test-serial", None)
        with patch("subprocess.run", fake.run), patch("time.sleep", fake.sleep), patch(
                "time.monotonic", lambda: fake.now):
            probe = SimpleNamespace(player=play_device.player_hashes(target))
            showcase.capture(SimpleNamespace(target=target, probe=probe), root, "still", 983, None, "cover")
        self.assertEqual(fake.frames, 6)
        data = json.loads((root / "result.json").read_bytes())
        self.assertEqual(data["motion"], 0)
        self.assertTrue(data["all_cool"] and data["samples"] > 0)

    def test_ex_only(self):
        doc = listing(133, "movie")
        row = doc["packs"][0]["songs"][0]
        row.update(charts={"谱": dict(difficulty="extreme", edition=1)}, selectedMovie=dict(info=dict(codec="h264")))
        self.assertEqual(locate(CASES["ex"], "包", doc), (964, "movie"))
        row["charts"]["谱"]["edition"] = 0
        with self.assertRaisesRegex(ValueError, "EX EXTREME"):
            locate(CASES["ex"], "包", doc)

    def test_broken_movies_keep_the_song_and_identify_reason(self):
        for pv, reason in REASONS.items():
            with self.subTest(pv=pv):
                data = sample(pv)
                self.assertIn({900: b"mp4a", 901: b"qt  ", 902: b"ctts\x01"}[pv], data)
                state = listing(pv, "cover", [reason])
                self.assertEqual(locate(CASES[str(pv)], "包", state), (964, "cover"))
                state["pv"]["曲"]["notes"] = ["影片放不了"]
                with self.assertRaisesRegex(ValueError, "没有指出"):
                    locate(CASES[str(pv)], "包", state)

    def test_uhd_fallback_requires_a_message(self):
        doc = listing(1298, "cover")
        with self.assertRaisesRegex(ValueError, "退回"):
            locate(CASES["uhd"], "包", doc)
        doc["pv"]["曲"]["notes"] = ["影片尺寸超过上限"]
        self.assertEqual(locate(CASES["uhd"], "包", doc), (964, "cover"))

    def test_core_pair_requires_change(self):
        doc = listing(1216, "3d")
        locate(CASES["core"], "包", doc)
        with self.assertRaisesRegex(ValueError, "1216"):
            locate(CASES["without"], "包", doc)

    def test_motion_needs_six_frames(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        frames = [root / f"{i}.png" for i in range(6)]
        for i, file in enumerate(frames):
            Image.new("L", (128, 72), (i % 2) * 47).save(file)
        self.assertEqual(motion(frames, True), 47)
        self.assertEqual(motion(frames[::2] * 2, False), 0)
        with self.assertRaisesRegex(ValueError, "动静"):
            motion(frames, False)
        with self.assertRaisesRegex(ValueError, "六张"):
            motion(frames[:5], True)

    def test_core_then_disable_in_same_library(self):
        logs = Path(self.enterContext(tempfile.TemporaryDirectory()))
        trial = SimpleNamespace(logs=logs, probe=SimpleNamespace(upload=lambda p: p.name))
        calls = []

        def call(op, **args):
            calls.append((op, args))
            if op == "import":
                return dict(rejected=[], packs=[dict(id=args["source"], songs=[dict(original=1216, id="曲")])])
            if op == "list":
                enabled = not any(name == "disable" for name, _ in calls)
                doc = listing(1216, "3d" if enabled else "cover")
                del doc["packs"][0]["songs"][0]["id"]
                doc["packs"][0]["id"] = CASES["core"].package
                doc["packs"].append(dict(id=showcase.CORE, enabled=enabled))
                return doc

        trial.call = call
        with patch("pjd.showcase.library_check._identity", side_effect=lambda p: p.name), patch(
                "pjd.showcase.capture") as capture:
            showcase.run_cases(SimpleNamespace(mods=logs), trial, ["core", "without"], None, None)
        self.assertEqual([x.args[-1] for x in capture.call_args_list], ["3d", "cover"])
        self.assertEqual([op for op, _ in calls], ["import", "import", "apply", "list", "disable", "apply", "list"])
