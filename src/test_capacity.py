# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Check the profile boundaries and ordering using generated metadata only."""

import hashlib
from pathlib import Path
import struct
import tempfile
import tomllib
import unittest
from unittest.mock import patch
import zlib

from capacity_copy import Move, plan, runs, validate
from capacity_menu import (
    IMAGES,
    LAYOUT_FEATURE,
    P9_ADDON,
    SAMPLERS,
    build as build_menu,
    existing_menu,
    keyboard_test_menu,
    p9_menu,
    return_test_menu,
    sampler_tag,
)
from capacity_plan import END, FIRST, G, LOG, OLD, PROFILES, ROOT_BYTES, disks, build
from store_header import layout, check
from esp import seed


class Capacity(unittest.TestCase):
    def test_sampler_is_bound_to_a_ratio_ipados_trial(self):
        flags = dict(use_p9=False, first_install=False)
        self.assertEqual(set(SAMPLERS), {"q2", "q3"})
        for tag, digest in SAMPLERS.items():
            self.assertEqual(sampler_tag(digest, "ipados", **flags), tag)
            for default in ("macos", "android"):
                with self.assertRaises(ValueError):
                    sampler_tag(digest, default, **flags)
            for flag in flags:
                with self.assertRaises(ValueError):
                    sampler_tag(digest, "ipados", **(flags | {flag: True}))
        for other in ("0" * 64, P9_ADDON, *IMAGES.values()):
            with self.assertRaises(ValueError):
                sampler_tag(other, "ipados", **flags)

    def test_p9_uses_the_current_ipad_payload(self):
        text = (
            '[boot]\ndefault="ipados"\ntimeout=8\n'
            '[[entry]]\nid="ipados"\n'
            'args="data-persist=2 build-tag=r1 srot=270 sheng-os=27 gpu-addon=1 fb-bgra=1 log-sys=1"\n'
            '[[entry]]\nid="macos"\nargs="sheng-os=73 data-persist=2 build-tag=m4"\n'
        )
        result = p9_menu(text, P9_ADDON)
        self.assertEqual(result, text.replace("build-tag=r1", "build-tag=p9"))
        with self.assertRaises(ValueError):
            p9_menu(text, "0" * 64)
        for old, new in (
            ('default="ipados"', 'default="android"'),
            ("timeout=8", "timeout=60"),
            ("build-tag=r1", "build-tag=p9"),
            ("build-tag=r1", "build-tag=r1 build-tag=p9"),
            ("data-persist=2", "data-persist=2 data-reset=1"),
            ("srot=270", "srot=270 srot=90"),
            ("fb-bgra=1", "fb-bgra=0"),
            ("gpu-addon=1", ""),
            ("log-sys=1", "log-sys=1 ufs-bench=1"),
        ):
            with self.subTest(new=new), self.assertRaises(ValueError):
                p9_menu(text.replace(old, new), P9_ADDON)

    def test_installed_menu(self):
        text = (
            '[boot]\ndefault="android"\ntimeout=60\n'
            '[[entry]]\nid="ipados"\nargs="data-persist=2 build-tag=r1"\n'
            '[[entry]]\nid="macos"\ntitle="macOS 27.3 (first use)"\n'
            'args="mac-empty=1 sheng-os=73 data-persist=2 build-tag=m4 log-sys=1"\n'
        )
        original = tomllib.loads(text)
        installed = existing_menu(text)
        original["entry"][1].update(
            args="sheng-os=73 data-persist=2 build-tag=m4 log-sys=1",
            title="macOS 27.3",
        )
        self.assertEqual(tomllib.loads(installed), original)
        with self.assertRaises(ValueError):
            existing_menu(installed)
        for old, new in (
            ("mac-empty=1", "mac-empty=0"),
            ("mac-empty=1", "mac-empty=1 mac-empty=1"),
            ("mac-empty=1", "mac-empty=1 data-reset=0"),
            ("mac-empty=1", ""),
            ("build-tag=m4", "build-tag=m2"),
            ("data-persist=2 build-tag=m4", "data-persist=0 build-tag=m4"),
            ("27.3 (first use)", "unrecognized"),
        ):
            with self.subTest(new=new), self.assertRaises(ValueError):
                existing_menu(text.replace(old, new))

    def test_mac_keyboard_test_requires_known_reopen_menu_and_layout(self):
        text = (
            '[boot]\ndefault="macos"\ntimeout=8\n'
            '[[entry]]\nid="ipados"\nargs="data-persist=2 build-tag=r1"\n'
            '[[entry]]\nid="macos"\ntitle="macOS 27.3"\n'
            'args="keyboard=1 data-persist=2 build-tag=m4"\n'
        )
        with self.assertRaisesRegex(ValueError, "unmodified m6"):
            keyboard_test_menu(text, LAYOUT_FEATURE)
        digest = hashlib.sha256(text.encode()).hexdigest()
        with patch("capacity_menu.M6_CONFIG", digest):
            result = keyboard_test_menu(text, b"prefix" + LAYOUT_FEATURE)
            self.assertEqual(result, text.replace("build-tag=m4", "build-tag=m9"))
            for blob in (b"", LAYOUT_FEATURE[:-1], LAYOUT_FEATURE * 2):
                with self.assertRaisesRegex(ValueError, "layout descriptor"):
                    keyboard_test_menu(text, blob)
            with self.assertRaisesRegex(ValueError, "unmodified m6"):
                keyboard_test_menu(result, LAYOUT_FEATURE)
        for unsafe in ("autoreset=180", "data-reset=1", "mac-empty=1", "ufs-bench=1"):
            menu = text.replace("keyboard=1", "keyboard=1 " + unsafe)
            digest = hashlib.sha256(menu.encode()).hexdigest()
            with (
                patch("capacity_menu.M6_CONFIG", digest),
                self.assertRaisesRegex(ValueError, "trial settings"),
            ):
                keyboard_test_menu(menu, LAYOUT_FEATURE)

    def test_reject_keyboard_trial_combinations_before_build(self):
        for override in (
            dict(existing=False),
            dict(default="android"),
            dict(default="ipados"),
            dict(install=None),
            dict(use_p9=True),
            dict(sampler=Path("other")),
            dict(macos_return_test=True),
        ):
            opts = dict(default="macos", install=("payload", "seed"), existing=True)
            opts.update(override)
            with (
                self.subTest(override=override),
                self.assertRaisesRegex(ValueError, "reopen trial"),
            ):
                build_menu(*([None] * 8), macos_keyboard_test=True, **opts)

    def test_return_to_fastboot_is_ram_only_and_preserves_create_policy(self):
        text = (
            '[boot]\ndefault="macos"\ntimeout=8\n'
            '[[entry]]\nid="ipados"\nargs="data-persist=2 build-tag=r1"\n'
            '[[entry]]\nid="macos"\ntitle="macOS 27.3 (first use)"\n'
            'type="xnu"\npath="Payloads/macos/kernel.macho"\n'
            'initrd="Payloads/macos/scratch-data.img"\n'
            'args="mac-empty=1 sheng-os=73 data-persist=2 build-tag=m4 log-sys=1 '
            'uefi-watchdog=1 log=1 log-reserve=1024 fingerprint=1"\n'
        )
        for existing, menu in ((True, existing_menu(text)), (False, text)):
            before = tomllib.loads(menu)
            updated = return_test_menu(menu, existing=existing)
            mac = before["entry"][1]
            mac["args"] = mac["args"].replace("fingerprint=1", "autoreset=180")
            mac["title"] = "macOS test (reboot in 3 min)"
            self.assertEqual(tomllib.loads(updated), before)
            with self.assertRaises(ValueError):
                return_test_menu(updated, existing=existing)
            with self.assertRaises(ValueError):
                return_test_menu(menu, existing=not existing)
            for old, new in (
                ('default="macos"', 'default="android"'),
                ("timeout=8", "timeout=60"),
                ("macos/kernel", "ipados/kernel"),
                ("macos/scratch", "ipados/scratch"),
                ("build-tag=m4", "build-tag=m2"),
                ("log=1", "log=0"),
                ("log-sys=1", ""),
                ("uefi-watchdog=1", "uefi-watchdog=0"),
                ("uefi-watchdog=1", "uefi-watchdog=1 uefi-watchdog=0"),
                ("fingerprint=1", "fingerprint=1 autoreset-clean=0"),
                ("fingerprint=1", "fingerprint=1 data-reset=1"),
                ("fingerprint=1", "fingerprint=1 diag=1"),
                ("fingerprint=1", "fingerprint=1 ufs-bench=1"),
                ("fingerprint=1", "fingerprint=1 " + "a" * 1000),
                ("build-tag=r1", "build-tag=r1 autoreset=30"),
            ):
                with self.subTest(change=new), self.assertRaises(ValueError):
                    return_test_menu(menu.replace(old, new), existing=existing)

    def test_ratio(self):
        d = disks("ratio")
        room = END - FIRST - 2 * G
        for x in (d["ipados"], d["userdata"]):
            self.assertLess(abs(x.blocks - room / 4), 128)
        self.assertLess(abs(d["macos"].blocks - room / 2), 128)
        self.assertEqual((d["macos"].header, d["ipados"].header), (135320687, 74057543))
        self.assertEqual((d["macos"].pages, d["ipados"].pages), (122159104, 56360960))

    def test_all_boundaries(self):
        for profile in PROFILES:
            d = disks(profile)
            pos = FIRST
            for x in d.values():
                self.assertEqual(x.start, pos)
                self.assertFalse(x.end % 256)
                pos = x.end
            self.assertEqual(pos, END)
            self.assertEqual((d["userdata"].end - OLD["userdata"][1]) % 512, 0)
            for k in ("ipados", "macos"):
                x = d[k]
                p = layout(k, profile)
                self.assertEqual(x.start + p["header"], x.header)
                self.assertEqual(x.start + p["first_page"], x.first)
                self.assertEqual(p["metadata_blocks"], 1 + x.bitmap)
                self.assertGreaterEqual(
                    (x.header - x.start) * 4096, ROOT_BYTES[k] + 4 * 1024**2
                )
                self.assertEqual(x.first + x.pages, x.end - G)
                self.assertLess(x.end - G, x.end - LOG - 65536)
        with self.assertRaises(ValueError):
            build(None, bytes(4096 * 6), bytes(4096 * 5), "ratio")

    def test_bitmap_runs(self):
        for value in range(65536):
            raw = value.to_bytes(2, "little")
            intervals = list(runs(raw))
            rebuilt = sum(((1 << count) - 1) << base for base, count in intervals)
            self.assertEqual(rebuilt, value)
            self.assertTrue(
                all(a + n < b for (a, n), (b, _) in zip(intervals, intervals[1:]))
            )

    def test_order(self):
        d = disks("ratio")
        x = d["ipados"]
        b = bytearray((x.bitmap + 1) * 4096)
        identity = hashlib.sha256(b"test disk").digest()
        struct.pack_into("<8sIIQ32sI", b, 0, b"SHNGDATA", 1, 64, x.pages, identity, 1)
        struct.pack_into("<I", b, 60, zlib.crc32(b[:60]))
        b[4096] = 0b11000001
        b[4097] = 0b11
        b[-1] = 0x80
        p = plan("ratio", b, identity)
        self.assertEqual((p["runs"], p["present"]), (3, 6))
        moves = [Move(**v) for v in p["moves"]]
        self.assertEqual(moves[-2].dst, x.header)
        self.assertEqual(moves[-1].key, "macos")
        with self.assertRaisesRegex(ValueError, "source overwritten"):
            validate([moves[-1], *moves[:-1]], d)
        with self.assertRaisesRegex(ValueError, "destination overlap"):
            validate([moves[0], moves[0]], d)
        with self.assertRaises(ValueError):
            plan("ratio", b, bytes(32))
        b[2] ^= 1
        with self.assertRaises(ValueError):
            plan("ratio", b, identity)

    def test_macos_profile_is_explicit(self):
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "example"
            f.write_bytes(
                struct.pack("<8sIIQQQQ", b"DBRDISK1", 1, 4096, 466 << 30, 1, 0, 4096)
                + bytes(4096)
            )
            seed("macos", f, data_gib=466)
            with self.assertRaises(ValueError):
                seed("macos", f)
            with self.assertRaises(ValueError):
                seed("ipados", f, data_gib=466)
        blob = bytes(3729 * 4096)
        self.assertEqual(check("macos", blob, bytes(32), "ratio")["present"], 0)
        with self.assertRaises(ValueError):
            check("macos", blob, bytes(32))
