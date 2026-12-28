# SPDX-License-Identifier: BSD-2-Clause-Patent
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import tomllib

from mac_usb.link import target
import mac_usb_profile as profile


class UsbNcm(unittest.TestCase):
    def setUp(self):
        root = TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.bus = Path(root.name)
        self.port = self.bus / "1-2.3"
        self.ctrl = self.port / "1-2.3:1.0"
        self.nic = self.ctrl / "net" / "usb0"
        self.nic.mkdir(parents=True)
        (self.port / "idVendor").write_text("05ac\n")
        (self.port / "idProduct").write_text("1905\n")
        driver = self.bus / "cdc_ncm"
        driver.mkdir()
        (self.ctrl / "driver").symlink_to(driver)
        (self.nic / "carrier").write_text("1\n")

    def check(self, host="fe80::1"):
        return target("1-2.3", host, self.bus)

    def test_link_only(self):
        self.assertEqual(self.check(), "fe80::1%usb0")
        self.nic.rename(self.nic.with_name("usb1"))
        self.assertEqual(self.check(), "fe80::1%usb1")
        for bad in ("fe80::1%eth0", "2001:db8::1", "::1", "127.0.0.1", "example.test"):
            with self.assertRaises(ValueError):
                self.check(bad)
        with self.assertRaises(ValueError):
            target("../1-2", "fe80::1", self.bus)

    def test_no_fallback(self):
        self.assertIsNone(target("1-4", "fe80::1", self.bus))
        (self.nic / "carrier").write_text("0")
        self.assertIsNone(self.check())
        (self.port / "idVendor").write_text("18d1")
        with self.assertRaises(ValueError):
            self.check()

    def test_wrong_driver_or_multiple_links(self):
        self.nic.with_name("usb1").mkdir()
        with self.assertRaises(ValueError):
            self.check()
        (self.ctrl / "driver").unlink()
        self.assertIsNone(self.check())
        (self.ctrl / "driver").mkdir()
        with self.assertRaises(ValueError):
            self.check()

    def test_prelink(self):
        fixture = b'[kernel.prelink]\nroots = ["original"]\n'
        with self.assertRaises(ValueError):
            profile.override(fixture)
        with patch.object(profile, "DIGEST", profile.hashlib.sha256(fixture).hexdigest()):
            table = tomllib.loads(profile.override(fixture))
            k = table["os_overrides"][profile.PROFILE]["kernel"]["prelink"]
            self.assertEqual(k["roots"], ["original", profile.NCM])
