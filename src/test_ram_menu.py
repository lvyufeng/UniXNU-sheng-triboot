# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Exercise temporary menu and transport invariants without an attached device."""

from pathlib import Path
import gzip
import hashlib
import struct
import tomllib
import unittest
from unittest.mock import patch

from check_ram_menu import CONFIG, compare_files, paths
from test_motion_adt import node

from ram_menu import (
    MAC_EMPTY_NAME,
    MAC_LOG_ARGS,
    SHIM,
    configuration,
    entry,
    mac_flags,
    mac_tree,
    menu,
    read_conf,
    transport,
    verify_listing,
    verify_menu,
)


class MenuTests(unittest.TestCase):
    def setUp(self):
        self.canonical = menu(read_conf(Path(__file__).with_name("menu_test.toml")))
        self.archived = self.canonical.replace("audio=0", "audio=12", 1)
        self.args = "audio=0 srot=270 log-sys=1 build-tag=gt data-persist=2 sheng-os=27 log-reserve=1024"

    def render(self, default="ipados"):
        return configuration(self.canonical, self.archived, self.args, default)

    def test_entries(self):
        old = tomllib.loads(self.archived)
        for default, seconds in [("android", 60), ("ipados", 15)]:
            conf = tomllib.loads(self.render(default))
            self.assertEqual(conf["boot"], dict(default=default, timeout=seconds))
            self.assertEqual(entry(conf, "android")["action"], "reset")
            self.assertEqual(entry(conf, "macos"), entry(old, "macos"))
            self.assertEqual(entry(conf, "ipados")["args"], self.args)
            self.assertFalse(conf["kits"]["autoload"])

    def test_mixed_entries(self):
        valid = self.render()
        for left, right in [
            ("Payloads/ipados/kernel.macho", "Payloads/macos/kernel.macho"),
            ("Payloads/macos/scratch-data.img", "Payloads/ipados/scratch-data.img"),
            ("sheng-os=73", "sheng-os=27"),
            ('action = "reset"', 'action = "android"'),
            ("timeout = 15", "timeout = 0"),
        ]:
            with self.subTest(value=left), self.assertRaises(ValueError):
                verify_menu(
                    valid.replace(left, right, 1), self.canonical, self.args, "ipados"
                )

    def test_volume_contents(self):
        files = ["EFI/menu", "EFI/xnu/kernel"]
        entries = ["::/EFI/", "::/EFI/xnu/", "::/EFI/menu", "::/EFI/xnu/kernel"]
        verify_listing(reversed(entries), files)
        for bad in (
            entries + ["::/EFI/extra/"],
            entries + ["::/EFI/xnu/installer"],
            entries + ["::/EFI/MENU"],
            entries + [entries[-1]],
            entries[1:],
            entries[:-1],
        ):
            with self.subTest(listing=bad), self.assertRaises(ValueError):
                verify_listing(bad, files)
        for bad in ("", "/outside", "../file"):
            with self.subTest(name=bad), self.assertRaises(ValueError):
                verify_listing([], [bad])

    def test_dual_menu_comparison(self):
        original = dict.fromkeys(paths("ipados") | paths("macos") | {CONFIG}, "old")
        mac = {
            f"EFI/UniXNU/Payloads/macos/kernel.macho{suffix}"
            for suffix in ("", ".adt", ".gpuaddon", ".trustcache")
        }
        ipad = {
            f"EFI/UniXNU/Payloads/ipados/kernel.macho{suffix}"
            for suffix in ("", ".adt")
        }
        for m in (True, False):
            for i in (True, False):
                for reset in (True, False):
                    diff = (mac if m else set()) | (ipad if i else set())
                    if m or i or reset:
                        diff.add(CONFIG)
                    new = original | dict.fromkeys(diff, "new")
                    self.assertEqual(
                        compare_files(original, new, i, m, reset), sorted(diff)
                    )
                    for key in new:
                        with self.subTest(file=key), self.assertRaises(ValueError):
                            change = "old" if key in diff else "new"
                            compare_files(original, new | {key: change}, i, m, reset)
                        with self.assertRaises(ValueError):
                            fewer = new.copy()
                            fewer.pop(key)
                            compare_files(original, fewer, i, m, reset)

    def test_defaults_and_archive(self):
        with self.assertRaises(ValueError):
            self.render("macos")
        self.archived = self.archived.replace("sheng-os=73", "sheng-os=27")
        with self.assertRaises(ValueError):
            self.render()

    def test_ipad_build_binding(self):
        other = self.args.replace("build-tag=gt", "build-tag=h7")
        for label, args in (("gt", self.args), ("h7", other)):
            cfg = configuration(
                self.canonical, self.archived, args, "ipados", ipad_tag=label
            )
            self.assertEqual(entry(tomllib.loads(cfg), "ipados")["args"], args)
            for bad in ("unused", "gt" if label == "h7" else "h7"):
                with self.assertRaises(ValueError):
                    verify_menu(cfg, self.canonical, args, "ipados", bad)
            with self.assertRaises(ValueError):
                configuration(
                    self.canonical,
                    self.archived,
                    args + " build-tag=gt",
                    "ipados",
                    ipad_tag=label,
                )

    def test_flags(self):
        original = self.args
        for extra in (
            "data-reset=1",
            "ufs-bench=1",
            "data-persist=2",
            "log-reserve=0",
            "sheng-os=73",
            "audio=4",
            "mac-empty=1",
            "x" * (999 - len(original)),
        ):
            self.args = original + " " + extra
            with self.subTest(extra=extra[:12]), self.assertRaises(ValueError):
                self.render()

    def test_required_flags(self):
        original = self.args.split()
        for value in original:
            self.args = " ".join(x for x in original if x != value)
            with self.subTest(missing=value), self.assertRaises(ValueError):
                self.render()

    def test_release_entry(self):
        reference = entry(tomllib.loads(self.canonical), "macos")["args"]
        release = reference + " test-mode=1 dpu-vblank=1 dp=3"
        digest = hashlib.sha256(release.encode()).hexdigest()
        with patch("ram_menu.MAC_ARGS", digest):
            for default in ("android", "ipados"):
                text = configuration(
                    self.canonical, self.archived, self.args, default, mac_args=release
                )
                cfg = tomllib.loads(text)
                self.assertEqual(entry(cfg, "macos")["args"], release)
                self.assertEqual(entry(cfg, "ipados")["args"], self.args)
                self.assertNotIn("install", [e["id"] for e in cfg["entry"]])
                for bad in (
                    text.replace("dpu-vblank=1", "dpu-vblank=0"),
                    text.replace("test-mode=1", "data-reset=2"),
                    text.replace("Payloads/macos/", "Payloads/ipados/"),
                ):
                    with self.assertRaises(ValueError):
                        verify_menu(
                            bad, self.canonical, self.args, default, "gt", release
                        )
            with self.assertRaises(ValueError):
                configuration(
                    self.canonical, self.archived, self.args, "macos", mac_args=release
                )
            with self.assertRaises(ValueError):
                mac_flags(reference, release + " data-reset=1")
            with self.assertRaises(ValueError):
                mac_flags(reference.replace("sheng-os=73", "sheng-os=27"), release)

    def test_release_tree(self):
        def adt(size=0x70000, identity=b"stable", seed=b"second"):
            fields = [
                (
                    "darwinboot-memory-outside-kept",
                    struct.pack("<QQ", 0xD0000000, size),
                ),
                ("random-seed", seed),
                ("identity", identity),
            ]
            return node("device-tree", children=[node("chosen", fields)])

        original = adt(0x11000, seed=b"first!")
        mac_tree(original, adt())
        for other in (
            original,
            adt(0x60000),
            adt(identity=b"changed"),
            adt(seed=b"short"),
            adt() + b"junk",
            node("device-tree"),
        ):
            with self.assertRaises(ValueError):
                mac_tree(original, other)

    def test_first_use(self):
        reference = entry(tomllib.loads(self.canonical), "macos")["args"]
        release = reference + " test-mode=1 dpu-vblank=1 dp=3"
        first = release + " mac-empty=1"
        ipad = self.args.replace("build-tag=gt", "build-tag=h7")
        digest = hashlib.sha256
        with (
            patch("ram_menu.MAC_ARGS", digest(release.encode()).hexdigest()),
            patch("ram_menu.MAC_EMPTY_ARGS", digest(first.encode()).hexdigest()),
        ):
            text = configuration(
                self.canonical, self.archived, ipad, "android", "h7", first, True
            )
            conf = tomllib.loads(text)
            self.assertEqual(
                conf["boot"], {"default": "android", "timeout": 60, "rotate": 120}
            )
            self.assertEqual(entry(conf, "macos")["title"], MAC_EMPTY_NAME)
            self.assertEqual(entry(conf, "macos")["args"], first + MAC_LOG_ARGS)
            self.assertEqual(entry(conf, "ipados")["args"], ipad)
            self.assertNotIn("data-reset", text)
            for default, tag, args, create in (
                ("ipados", "h7", first, True),
                ("android", "gt", first, True),
                ("android", "h7", None, True),
                ("android", "h7", release, True),
                ("android", "h7", first, False),
                ("android", "h7", first + " mac-empty=1", True),
                ("android", "h7", first + " data-reset=1", True),
                ("android", "h7", first.replace("mac-empty=1", "mac-empty=2"), True),
            ):
                with (
                    self.subTest(default=default, tag=tag, args=args),
                    self.assertRaises(ValueError),
                ):
                    configuration(
                        self.canonical,
                        self.archived,
                        self.args if tag == "gt" else ipad,
                        default,
                        tag,
                        args,
                        create,
                    )
            for bad in (
                text.replace(MAC_EMPTY_NAME, "macOS 27.3"),
                text.replace("timeout = 60", "timeout = 0"),
                text.replace("rotate = 120", "rotate = 0"),
                text.replace("build-tag=m1", "build-tag=h7"),
                text.replace(MAC_LOG_ARGS, ""),
                text.replace('default = "android"', 'default = "macos"'),
            ):
                with self.assertRaises(ValueError):
                    verify_menu(bad, self.canonical, ipad, "android", "h7", first, True)


FD = b"test firmware"
TREE = b"test tree"


def image(blocks=1, magic=b"UNXNFAT1", delta=0):
    full = bytearray(SHIM) + FD + magic.ljust(4096 * blocks, b"\0")
    full[56:60] = b"ARMd"
    struct.pack_into("<Q", full, 16, len(full) + delta)
    stream = gzip.compress(full, mtime=0) + TREE
    hdr = bytearray(4096)
    hdr[:8] = b"ANDROID!"
    for at, value in ((8, len(stream)), (20, 1584), (40, 4), (1580, 4096)):
        struct.pack_into("<I", hdr, at, value)
    return bytes(hdr) + stream + bytes((-len(stream)) % 4096 + 4096)


class TransportTests(unittest.TestCase):
    def test_constant_fields(self):
        first, one = transport(image(), FD, TREE)
        second, two = transport(image(2), FD, TREE)
        self.assertEqual(first, second)
        self.assertEqual((len(one), len(two)), (4096, 8192))

    def test_transport_corruption(self):
        data = image()
        for at in (0, 12, 20, 40, 1580, -1):
            damaged = bytearray(data)
            damaged[at] ^= 1
            with self.subTest(at=at), self.assertRaises(ValueError):
                transport(damaged, FD, TREE)
        for trial, fd, tree in [
            (image(delta=1), FD, TREE),
            (data, b"other", TREE),
            (data, FD, b"other"),
            (image(magic=b"broken"), FD, TREE),
        ]:
            with self.assertRaises(ValueError):
                transport(trial, fd, tree)


if __name__ == "__main__":
    unittest.main()
