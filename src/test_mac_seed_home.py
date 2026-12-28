# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Exercise the installer checks on synthetic directories only."""

import os
from pathlib import Path
import plistlib
import tempfile
import unittest
from unittest.mock import patch

from capacity_kit import checked_seed
from mac_seed_home import check_home, check_keyboard, check_short_name


class InstallHome(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.users = self.root / "Users"
        self.home = self.users / "demo"
        self.home.mkdir(parents=True)
        self.home.chmod(0o750)
        self.skip = self.home / ".skipbuddy"
        self.skip.touch()
        (self.users / "Shared").mkdir()
        (self.users / ".localized").touch()
        self.done = self.root / "private/var/db/.AppleSetupDone"
        self.done.parent.mkdir(parents=True)
        self.done.touch()
        self.done.chmod(0o644)
        self.owners = {self.home: (501, 20), self.skip: (501, 20), self.done: (0, 0)}

    def verify(self, *, keyboard=False):
        lstat = Path.lstat

        def fake_owner(path):
            values = list(lstat(path))
            values[4:6] = self.owners.get(path, (0, 0))
            return os.stat_result(values)

        with patch.object(Path, "lstat", fake_owner):
            check_home(self.root, "demo")
            if keyboard:
                check_keyboard(self.root)

    def preset(self, value, fmt=plistlib.FMT_XML):
        path = self.root / "Library/Preferences/com.apple.keyboardtype.plist"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(plistlib.dumps(value, fmt=fmt))
        path.chmod(0o644)
        return path

    def test_keyboard_only_when_requested(self):
        self.verify()
        with self.assertRaisesRegex(ValueError, "--keyboard-type 163-5593-0=40"):
            self.verify(keyboard=True)
        for new in (True, False):
            with self.assertRaisesRegex(ValueError, "requires .*--verify-user"):
                checked_seed(
                    None,
                    None,
                    None,
                    None,
                    None,
                    new_install=new,
                    verify_sheng_keyboard=True,
                )

    def test_cover_keyboard(self):
        for fmt in (plistlib.FMT_XML, plistlib.FMT_BINARY):
            with self.subTest(fmt=fmt):
                data = {"keyboardtype": {"163-5593-0": 40, "8-1-0": 41}}
                path = self.preset(data, fmt)
                before = path.read_bytes()
                self.verify(keyboard=True)
                self.assertEqual(path.read_bytes(), before)

    def test_reject_wrong_keyboard_or_layout(self):
        for entry in (
            {},
            [],
            {"5593-163-0": 40},
            {"163-5593-1": 40},
            {"0-0-0": 40},
            {"163-5593-0": 41},
            {"163-5593-0": "40"},
            {"163-5593-0": 40.0},
        ):
            with self.subTest(entry=entry):
                self.preset({"keyboardtype": entry})
                with self.assertRaisesRegex(ValueError, "ANSI preset"):
                    self.verify(keyboard=True)

    def test_keyboard_file_and_parents(self):
        path = self.preset({"keyboardtype": {"163-5593-0": 40}})
        with patch.dict(self.owners, {path: (501, 20)}):
            with self.assertRaisesRegex(ValueError, "owner"):
                self.verify(keyboard=True)
        path.chmod(0o666)
        with self.assertRaisesRegex(ValueError, "permissions"):
            self.verify(keyboard=True)
        path.chmod(0o644)
        for original in (path, path.parent, path.parent.parent):
            with self.subTest(original=original.name):
                other = original.with_name(original.name + ".other")
                original.rename(other)
                original.symlink_to(other)
                with self.assertRaisesRegex(ValueError, "unexpected"):
                    self.verify(keyboard=True)
                original.unlink()
                other.rename(original)

    def test_malformed_keyboard_file(self):
        path = self.preset({})
        for blob in (b"", b"bogus", b"<plist><dict>", b" " * ((1 << 20) + 1)):
            path.write_bytes(blob)
            with self.assertRaisesRegex(ValueError, "keyboard plist"):
                self.verify(keyboard=True)

    def test_complete_template(self):
        self.verify()
        self.assertEqual(self.skip.read_bytes(), b"")

    def test_wrong_user_or_no_user(self):
        self.home.rename(self.users / "other")
        with self.assertRaisesRegex(ValueError, "matching home"):
            self.verify()
        (self.users / "other").rename(self.root / "absent")
        with self.assertRaisesRegex(ValueError, "matching home"):
            self.verify()

    def test_wrong_ownership(self):
        for path in self.owners:
            with (
                self.subTest(path=path.name),
                patch.dict(self.owners, {path: (502, 20)}),
            ):
                with self.assertRaisesRegex(ValueError, "owner"):
                    self.verify()

    def test_type_and_mode(self):
        self.home.chmod(0o755)
        with self.assertRaisesRegex(ValueError, "permissions"):
            self.verify()
        self.home.chmod(0o750)
        self.skip.unlink()
        self.skip.symlink_to(self.done)
        with self.assertRaisesRegex(ValueError, "type"):
            self.verify()

    def test_misplaced_user_directory(self):
        self.home.rename(self.root / "extra")
        self.home.symlink_to(self.root / "extra")
        with self.assertRaisesRegex(ValueError, "type"):
            self.verify()

    def test_requires_both_markers(self):
        for path in (self.done, self.skip):
            mode = path.stat().st_mode & 0o777
            path.unlink()
            with self.assertRaises(FileNotFoundError):
                self.verify()
            path.touch()
            path.chmod(mode)

    def test_short_name_and_reopen(self):
        check_short_name("Desk_1")
        for invalid in (
            "",
            "ROOT",
            "daemon",
            "nobody",
            "a" * 33,
            "/Users/demo",
            "../demo",
        ):
            with self.assertRaises(ValueError):
                check_short_name(invalid)
        with self.assertRaisesRegex(ValueError, "new installation"):
            checked_seed(None, None, None, None, None, verify_user="demo")
