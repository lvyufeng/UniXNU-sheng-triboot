# SPDX-License-Identifier: BSD-2-Clause-Patent
import hashlib
import subprocess
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from ram_fastboot import BUILDS, COMBINED_BUILDS, RATIO_BYTES, RATIO_BUILDS, invoke, run
from capacity_plan import disks


class RamTrial(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "boot.img"
        blob = b"ANDROID!" + b"sheng" * 4096
        self.path.write_bytes(blob)
        mock = patch.dict(
            BUILDS, {"local": (len(blob), hashlib.sha256(blob).hexdigest())}
        )
        mock.start()
        self.addCleanup(mock.stop)
        self.values = {
            "product": "sheng",
            "unlocked": "yes",
            "current-slot": "b",
            "partition-size:ipados": "0x4000000000",
            "partition-size:macos": "274877906944",
            "max-download-size": "0X30000000",
            "battery-voltage": "4049",
        }
        self.devices = ["example  fastboot\n", "example  fastboot\n"]
        self.sent = []
        self.result = "Sending 'boot.img'     OKAY\nBooting          OKAY\n"

    def simulate(self, *args):
        if args == ("devices",):
            return self.devices.pop(0)
        self.assertEqual(args[:2], ("-s", "example"))
        if args[2] == "getvar":
            v = self.values[args[3]]
            return f"(bootloader) {args[3]}: {v}\r\nFinished. Total time: 0.003s\n"
        self.assertEqual(args[2:], ("boot", str(self.path.resolve())))
        self.sent.append(args)
        return self.result

    def test_check_and_one_boot(self):
        for send in (False, True):
            self.devices = ["example  fastboot\n"] * 2
            self.assertEqual(
                run(self.path, "local", send, self.simulate), (4049, 805306368)
            )
            self.assertEqual(len(self.sent), int(send))

    def test_bad_image(self):
        blob = self.path.read_bytes()
        for bad in (blob[:-1], b"X" + blob[1:], blob[:-1] + b"X"):
            self.path.write_bytes(bad)
            with self.assertRaises(ValueError):
                run(self.path, "local", True, self.simulate)
        self.assertEqual(len(self.devices), 2)
        self.assertFalse(self.sent)

    def test_ratio_targets(self):
        geometry = {k: v.blocks * 4096 for k, v in disks("ratio").items()}
        self.assertEqual(geometry, RATIO_BYTES)
        self.values.update({"partition-size:" + k: hex(n) for k, n in geometry.items()})
        with self.assertRaises(ValueError):
            run(self.path, "local", True, self.simulate)
        for tag in RATIO_BUILDS:
            self.assertIn(tag, BUILDS)
            selected = geometry.copy()
            if tag in COMBINED_BUILDS:
                selected["boot_b"] = 192 << 20
                self.values["partition-size:boot_b"] = hex(192 << 20)
            with patch.dict(BUILDS, {tag: BUILDS["local"]}):
                for key in selected:
                    self.devices = ["example  fastboot\n"] * 2
                    with patch.dict(self.values, {"partition-size:" + key: "256"}):
                        with self.assertRaises(ValueError):
                            run(self.path, tag, True, self.simulate)
                self.assertFalse(self.sent)
                self.devices = ["example  fastboot\n"] * 2
                self.assertEqual(
                    run(self.path, tag, False, self.simulate), (4049, 805306368)
                )

    def test_wrong_target(self):
        for key, val in (
            ("product", "other"),
            ("unlocked", "no"),
            ("current-slot", "a"),
            ("partition-size:ipados", "0x4000000001"),
            ("partition-size:macos", "0x0"),
            ("max-download-size", "0x200"),
            ("battery-voltage", "3700"),
            ("battery-voltage", "5000"),
            ("battery-voltage", "4049 mV"),
            ("battery-voltage", "4049\nbattery-voltage: 4050"),
        ):
            with self.subTest(key=key, value=val), patch.dict(self.values, {key: val}):
                self.devices = ["example  fastboot\n"] * 2
                with self.assertRaises(ValueError):
                    run(self.path, "local", True, self.simulate)
                self.assertFalse(self.sent)

    def test_changed_device(self):
        for rows in (
            [""],
            ["example  fastboot\nsecond  fastboot\n"],
            ["example  recovery\n"],
            ["example  fastboot\n", "other fastboot\n"],
        ):
            self.devices = rows
            with self.assertRaises(ValueError):
                run(self.path, "local", True, self.simulate)
            self.assertFalse(self.sent)

    def test_no_retries(self):
        self.result = "Sending 'boot.img' OKAY\nBooting FAILED\n"
        with self.assertRaises(ValueError):
            run(self.path, "local", True, self.simulate)
        self.assertEqual(len(self.sent), 1)

    @patch("ram_fastboot.subprocess.run")
    def test_failure_stage(self, call):
        call.return_value.returncode = 1
        with self.assertRaisesRegex(ValueError, "failed during read product"):
            invoke("-s", "example", "getvar", "product")
        call.side_effect = subprocess.TimeoutExpired(["fastboot"], 75)
        with self.assertRaisesRegex(ValueError, "outcome uncertain") as caught:
            invoke("-s", "example", "boot", "local-path")
        self.assertNotIn("example", str(caught.exception))
        self.assertNotIn("local-path", str(caught.exception))
        self.assertEqual(call.call_count, 2)
