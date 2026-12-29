"""自制应答、清单和假设备，不连接 adb。"""

import json
import tempfile
import unittest
from contextlib import nullcontext
from pathlib import Path
from unittest.mock import Mock, patch

from pjd import manager_probe as probe
from pjd.manager_compare import PACK_A, PACK_B, compare, interrupt, steps


class ManagerProbeTests(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.target = Mock()
        self.target.shell.side_effect = self.shell
        self.marker = True
        self.player = "a"
        self.started = []
        self.target.exec_out.return_value = b'{"reply":{"ok":{}},"elapsedMs":50,"limits":{}}'

    def shell(self, command, **kwargs):
        if "armed" in command:
            return "ready" if self.marker else ""
        if "sha256sum" in command:
            return self.player * 64 + "  save/demo\ncomplete\n"
        if "Thermal Status" in command:
            return "temperature: 365\nThermal Status: 2"
        if command.startswith("mkdir"):
            return ""
        if command.startswith("am start"):
            self.started.append(command)
            return "Status: ok"
        if "test -f" in command:
            return "ready"
        raise AssertionError(command)

    def test_transport(self):
        logs = self.home / "logs"
        device = probe.Probe(self.target, logs)
        source = self.home / "自制.zip"
        source.write_bytes(b"demo")
        reply = device.call("device-import", source=device.upload(source))
        self.assertEqual(reply, {"ok": {}})
        self.assertEqual(self.target.push.call_count, 2)
        self.assertEqual(json.loads((logs / "1.request").read_bytes()),
                         {"operation": "device-import", "request": {"source": "自制.zip"}})
        self.assertIn(".LibraryProbeActivity", self.started[0])
        self.assertNotIn("自制.zip", self.started[0])
        self.assertEqual(json.loads((logs / "1.reply").read_bytes())["elapsedMs"], 50)

    def test_no_marker_no_task(self):
        self.marker = False
        with self.assertRaisesRegex(ValueError, "隔离"):
            probe.Probe(self.target, self.home / "logs").call("device-list")
        self.assertFalse(self.started)
        self.target.push.assert_not_called()

    def test_stop_on_player_change(self):
        device = probe.Probe(self.target, self.home / "logs")
        step = device.send("device-apply")
        self.player = "b"
        with self.assertRaisesRegex(ValueError, "玩家"):
            device.result(step)

    @patch("pjd.manager_probe.time.sleep")
    @patch("pjd.manager_probe.work_probe.Probe")
    def test_worker_sample_and_maximum(self, meter, sleep):
        self.target.stage.return_value = nullcontext()
        device = probe.Probe(self.target, self.home / "logs")
        meter.return_value.pid.return_value = 101
        meter.return_value.sample.side_effect = [512 * 1024, 512 * 1024 + 1]
        device.active = Mock(side_effect=[True, False, True, False])
        self.assertEqual(device.measure(1), {"ok": {}})
        with self.assertRaisesRegex(ValueError, "512"):
            device.measure(2)

    @patch("pjd.manager_probe.time")
    @patch("pjd.manager_probe.work_probe.Probe")
    def test_worker_sample_cannot_make_up_a_missed_second(self, meter, clock):
        self.target.stage.return_value = nullcontext()
        device = probe.Probe(self.target, self.home / "logs")
        meter.return_value.pid.return_value = 81
        device.active = Mock(side_effect=[True, True, False])
        elapsed = [0.0]
        clock.monotonic.side_effect = lambda: elapsed[0]

        def sample(pid, index):
            elapsed[0] += (2.3, 0.1)[index]
            return (120, 140)[index] * 1024

        meter.return_value.sample.side_effect = sample
        with self.assertRaisesRegex(ValueError, "第 1 秒"):
            device.measure(1)
        self.assertEqual(meter.return_value.sample.call_count, 1)

    def test_comparison_checks_every_step_and_file(self):
        actions = list(steps())
        self.assertEqual([name for name, _ in actions], [
            "device-import", "device-import", "device-disable", "device-enable", "device-order",
            "device-plan-copy", "device-plan-switch", "device-delete", "device-apply",
        ])
        self.assertEqual(actions[4][1]["order"], [PACK_B, PACK_A])
        for other in ({"x": "wrong"}, {"x": "abc", "y": "extra"}, {}):
            with self.assertRaisesRegex(ValueError, "摘要"):
                compare(self.home, 2, {"x": "abc"}, other)
        compare(self.home, 3, {"x": "abc"}, {"x": "abc"})

    @patch("pjd.manager_compare.snapshot", return_value={"x": "abc"})
    def test_interruption_during_import(self, snapshot):
        for delay in (5000, 5001):
            device = Mock(logs=self.home)
            device.send.side_effect = range(1, 6)
            device.result.side_effect = [
                {"ok": {}}, {"error": {"code": "cancelled"}}, {"ok": {}},
                {"error": {"code": "interrupted", "message": "刚才的导入没有做完，已收下的还在"}},
            ]
            (self.home / "3.reply").write_text(json.dumps(dict(startMs=50, elapsedMs=delay + 50)))
            (self.home / "4.reply").write_text(json.dumps(dict(startMs=100)))
            device.exists.return_value = False
            a = dict(id=PACK_A, enabled=True)
            b = dict(id=PACK_B, enabled=False)
            previous = {"ok": {"packs": [dict(id=PACK_B, enabled=True)]}}
            device.call.side_effect = [previous, previous, {"ok": {}},
                                       {"ok": {"packs": [b]}}, {"ok": {"packs": [b, a]}}]
            device.measure.return_value = {"ok": {}}
            if delay == 5000:
                interrupt(device, "large.zip")
                self.assertEqual(snapshot.call_count, 3)
                self.assertEqual(device.progress.call_count, 3)
            else:
                with self.assertRaisesRegex(ValueError, "5001"):
                    interrupt(device, "large.zip")
