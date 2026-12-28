"""工作进程验收判据，用自制数据测试，不连接手机。"""

import gzip
import hashlib
import io
import json
import tarfile
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import MagicMock, call, patch
from zipfile import ZipFile

from pjd import work
from pjd import work_verify as verify
from pjd.apk import ABI
from pjd.work_probe import Probe


class WorkTests(unittest.TestCase):
    def test_memory_total_and_unique_buffers(self):
        mem = """                 Pss  Private  Private  SwapPss      Rss
                               Total    Dirty    Clean    Dirty    Total
                     TOTAL     40000    31000     7500     5000    85000
                 TOTAL PSS:    40000           TOTAL RSS: 85000"""
        fd = "pos:\t0\nino:\t12\nsize:\t4096\nexp_name:\tqcom,system\n"
        other = "pos:\t0\nino:\t15\nsize:\t32768\nexp_name:\tother\n"
        self.assertEqual(verify.memory(mem, fd * 2 + fd.replace("12", "13") + other),
                         dict(dirty=31000, clean=7500, swap=5000, buffers=8, total=36008))
        self.assertEqual(verify.memory(mem, other)["total"], 36000)
        for stat, info in [(mem, ""), (mem, fd.replace("size:", "missing:")), ("TOTAL PSS: 100", fd)]:
            with self.assertRaises(ValueError):
                verify.memory(stat, info)

    def test_native_code_in_apk(self):
        with tempfile.TemporaryDirectory() as directory:
            apk = Path(directory) / "base.apk"
            with ZipFile(apk, "w") as archive:
                for name in ["libdmhost.so", "libPJDKit.so", "libpjdfjni.so"]:
                    archive.writestr(f"lib/{ABI}/{name}", bytes(4096))
            ranges = verify.library_ranges(apk)
            line = "1000-2000 r-xp {:08x} 01:ab 42 /data/app/ours/base.apk\n"
            maps = line.format(ranges["libPJDKit.so"].start) + line.format(20)
            maps += line.format(0).replace("base.apk", "libpjdfjni.so")
            self.assertEqual(verify.mapped(maps, "/data/app/ours/base.apk", ranges), set(ranges))
            self.assertFalse(verify.mapped(maps.replace("r-xp", "r--p"), "/data/app/ours/base.apk", ranges))
            self.assertFalse(verify.mapped(line.format(ranges["libPJDKit.so"].start), "different.apk", ranges))
            with self.assertRaises(ValueError):
                verify.mapped("cat: denied", "/data/app/ours/base.apk", ranges)

    def test_library_excludes_only_root_tmp(self):
        data = io.BytesIO()
        with tarfile.open(fileobj=data, mode="w") as tar:
            for name in ("./tmp/debug-stage", "./tmp/a/b", "./Packs/tmp/song", "./ledger"):
                file = tarfile.TarInfo(name)
                file.size = 4
                tar.addfile(file, io.BytesIO(b"\x00\n\xff!"))
        digest = hashlib.sha256(b"\x00\n\xff!").hexdigest()
        for payload in (data.getvalue(), gzip.compress(data.getvalue())):
            self.assertEqual(verify.library(payload), {"Packs/tmp/song": digest, "ledger": digest})
        with self.assertRaises(ValueError):
            verify.library(b"run-as: denied")

    def test_worker_endings(self):
        for code, message in [
            ("cancelled", "已取消"), ("space", "剩余空间不足，需要 6183 字节，可用 0 字节"),
            ("crash", "处理《pack.zip》时出错，已停下，原来的内容没有变"),
            ("interrupted", "上次的导入没有做完"), ("blocked", "连续两次处理此文件时出错，请点按重试"),
        ]:
            body = json.dumps({"error": dict(code=code, message=message)}).encode()
            self.assertEqual(verify.reply(body, code)["message"], message)
            with self.assertRaises(ValueError):
                verify.reply(body, "ok")
            with self.assertRaises(ValueError):
                verify.reply(json.dumps({"error": dict(code=code, message="失败")}).encode(), code)
        ok = b'{"ok":{"packs":[]}}'
        self.assertEqual(verify.reply(ok, "ok"), {"packs": []})
        with self.assertRaises(ValueError):
            verify.reply(ok, "cancelled")

    def test_space_estimate(self):
        for code, message in [
            ("space", "剩余空间不足，需要 1 MB，可用 0 MB"),
            ("space", "剩余空间不足，需要 0 字节，可用 0 字节"),
            ("space", "剩余空间不足，需要 6183 字节，可用 1 字节"),
            ("space", "剩余空间不足，需要 字节，可用 0 字节"),
            ("invalid", "剩余空间不足，需要 6183 字节，可用 0 字节"),
        ]:
            with self.subTest(message=message, code=code), self.assertRaises(ValueError):
                verify.reply(json.dumps({"error": dict(code=code, message=message)}).encode(), "space")

    def test_existing_library_never_touched(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = MagicMock()
            target.shell.side_effect = ["", "files/mods"]
            probe = Probe(target, Path(tmp), "kit")
            with self.assertRaisesRegex(ValueError, "保留现场"):
                with probe.session(None):
                    self.fail("不应进入试验")
            target.push.assert_not_called()
            self.assertNotIn("rm ", str(target.shell.mock_calls))

    def test_cancel_while_queued(self):
        p = MagicMock()
        p.pause.side_effect = [1, 5, 7]
        p.ready.return_value = False
        p.target.shell.return_value = "isForeground=true"
        p.app.return_value = ""
        p.result.return_value = ({"packs": [1]}, {"cancelNs": 2_000_000_000}, b"")
        with tempfile.TemporaryDirectory() as tmp, redirect_stdout(io.StringIO()):
            p.logs = Path(tmp)
            work.cancel(p)
            self.assertEqual(p.send.call_args_list, [
                call("device-import", noSpace=True), call("device-list"), call("cancel", target=1),
                call("cancel", target=5), call("cancel", target=7),
            ])
            self.assertEqual(p.unchanged.call_count, 3)
            p.pause.side_effect = [9]
            p.result.return_value = ({"packs": [1]}, {"cancelNs": 2_000_000_001}, b"")
            with self.assertRaisesRegex(ValueError, "取消超过"):
                work.cancel(p)

    def test_worker_kill_uses_only_own_debug_entry(self):
        with tempfile.TemporaryDirectory() as tmp, redirect_stdout(io.StringIO()):
            p = Probe(MagicMock(), Path(tmp), "kit")
            p.pid = MagicMock(side_effect=[123, None])
            p.send = MagicMock()
            p.stop_worker()
            p.send.assert_called_once_with("kill-worker")
            p.target.shell.assert_not_called()

    def test_six_exits_and_manual_retry(self):
        p = MagicMock()
        p.pid.return_value = None
        song = dict(original=101, status="ok")
        pack = dict(name="Sample", result="updated", songs=[song])
        p.result.return_value = (dict(rejected=None, packs=[pack]), {}, b"")
        with redirect_stdout(io.StringIO()):
            work.endings(p)
        self.assertEqual(p.pause.call_args_list, [call(x) for x in ("解包", "转制", "入库")])
        self.assertEqual(p.stop_worker.call_count, 3)
        self.assertEqual(p.send.call_args_list, [
            call("debug-trap", stage="解包"), call("debug-trap", stage="转制"),
            call("debug-trap", stage="入库", automatic=True), call("debug-trap", stage="入库"),
            call("device-import"),
        ])
        self.assertEqual(p.unchanged.call_count, 6)

    def test_screen_off_commit(self):
        # 正常通过需要熄屏时有提交和应答，唤醒后再核对具体结果。
        p = MagicMock()
        p.pause.return_value = 7
        p.pid.return_value = 303
        p.ready.side_effect = lambda _: p.pack_inode.call_count >= 4
        p.pack_inode.side_effect = ["315", "", "315", "371"]
        song = dict(original=101, status="ok")
        response = dict(rejected=None, packs=[dict(name="Sample", result="updated", songs=[song])])

        def after_wake(number):
            wake.assert_called_once_with(p.target)
            return response, {"pid": 303}, b""

        p.result.side_effect = after_wake
        with patch.object(work, "time") as clock, patch.object(work, "wake") as wake, \
                patch.object(work, "screen_on", return_value=False), redirect_stdout(io.StringIO()):
            clock.monotonic.side_effect = lambda: sum(arg.args[0] for arg in clock.sleep.call_args_list)
            wake.side_effect = lambda _: self.assertEqual(p.pack_inode.call_count, 4)
            work.lock(p)
            self.assertEqual(clock.monotonic(), 300)
        p.result.assert_called_once_with(7)
        p.send.assert_not_called()

    def test_finishing_only_after_wake_fails(self):
        p = MagicMock()
        p.pid.return_value = 303
        p.ready.return_value = False
        p.pack_inode.return_value = "315"
        song = dict(original=101, status="ok")
        pack = dict(name="Sample", result="updated", songs=[song])
        p.result.return_value = (dict(rejected=None, packs=[pack]), {"pid": 303}, b"")
        with patch.object(work, "time") as clock, patch.object(work, "wake") as wake, \
                patch.object(work, "screen_on", return_value=False), redirect_stdout(io.StringIO()):
            clock.monotonic.side_effect = lambda: sum(arg.args[0] for arg in clock.sleep.call_args_list)
            with patch.object(work, "wait_for", side_effect=[True, TimeoutError()]):
                with self.assertRaisesRegex(ValueError, "唤醒后才完成"):
                    work.lock(p)
            wake.assert_called_once_with(p.target)
        p.result.assert_called_once_with(p.pause.return_value)

    def test_screen_off_recovery(self):
        p = MagicMock()
        p.ready.return_value = False
        p.pid.return_value = None
        with patch.object(work, "time") as clock, patch.object(work, "wake") as wake, \
                patch.object(work, "screen_on", return_value=False), redirect_stdout(io.StringIO()):
            clock.monotonic.side_effect = lambda: sum(arg.args[0] for arg in clock.sleep.call_args_list)
            work.lock(p)
            self.assertEqual(clock.monotonic(), 300)
            wake.assert_called_once_with(p.target)
        p.send.assert_called_once_with("recover")
        p.result.assert_called_once_with(p.send.return_value, "interrupted")
        p.unchanged.assert_called_once()
