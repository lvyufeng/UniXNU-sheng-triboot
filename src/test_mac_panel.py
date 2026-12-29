# SPDX-License-Identifier: BSD-2-Clause-Patent
import struct
import unittest

from mac_panel import LCD_FLAGS, check_panel, menu_text


def node(name, attrs, *children):
    fields = {"name": name.encode() + b"\0", **attrs}
    data = struct.pack("<II", len(fields), len(children))
    for key, value in fields.items():
        data += struct.pack("<32sI", key.encode(), len(value))
        data += value + bytes(-len(value) % 4)
    return data + b"".join(children)


def tree(seed, occluded=None, corner=1):
    flags = {"has-round-cornered-mac-display": struct.pack("<I", corner)}
    if occluded is not None:
        flags["partially-occluded-display"] = struct.pack("<I", occluded)
    return node(
        "device-tree", {}, node("chosen", {"random-seed": seed}), node("product", flags)
    )


class Panel(unittest.TestCase):
    def test_only_remove_panel_flag(self):
        baseline = tree(b"a" * 256, 1)
        check_panel(baseline, tree(b"b" * 256))
        for bad in (
            tree(b"b" * 256, 1),
            tree(b"b" * 256, 0),
            tree(b"b" * 256, corner=0),
            tree(b"a" * 256),
            tree(bytes(256)),
            tree(b"b" * 255),
        ):
            with self.assertRaises(ValueError):
                check_panel(baseline, bad)

    def test_lcd_flags(self):
        def screen(seed, flags):
            return node(
                "device-tree",
                {},
                node("chosen", {"random-seed": seed * 256}),
                node("product", flags),
            )

        old = screen(b"a", {key: struct.pack("<I", 1) for key in LCD_FLAGS})
        off = {key: bytes(4) for key in LCD_FLAGS}
        check_panel(old, screen(b"b", off), "mc")
        key = "artwork-device-subtype"
        base = screen(
            b"a",
            {
                **dict.fromkeys(LCD_FLAGS, struct.pack("<I", 1)),
                key: struct.pack("<I", 1986),
            },
        )
        trial = screen(b"b", {**off, key: struct.pack("<I", 2032)})
        check_panel(base, trial, "mf")
        with self.assertRaises(ValueError):
            check_panel(old, trial, "mf")
        with self.assertRaises(ValueError):
            check_panel(base, trial, "me")
        for key in LCD_FLAGS:
            with self.assertRaises(ValueError):
                check_panel(old, screen(b"b", {**off, key: struct.pack("<I", 1)}), "mc")

    def test_bezel_without_cutout(self):
        def display(new, **extra):
            model = b"Mac16,10" if new else b"Mac17,11"
            name = (b"Mac mini (M4, 2024)" if new
                    else b"MacBook Pro (14-inch PROLED XDR Display)")
            flags = dict.fromkeys(LCD_FLAGS[2:] if new else LCD_FLAGS,
                                  struct.pack("<I", int(not new)))
            fields = {
                **flags, "artwork-device-subtype": struct.pack("<I", 0 if new else 1986),
                "product-description": name + bytes(1), "product-name": name + bytes(1),
                "sub-product-type": model + bytes(1), "fdr-product-type": model + bytes(1),
                "unique-model": (b"J773gAP" if new else b"K114cAP") + bytes(1),
            }
            return node("device-tree", {"model": model + bytes(1)},
                        node("chosen", {"random-seed": (b"b" if new else b"a") * 256}),
                        node("product", {**fields, **extra}))
        for tag in ("ml", "mm", "mn", "mo", "mp", "mq"):
            check_panel(display(False), display(True), tag)
        for key in LCD_FLAGS[:2]:
            with self.assertRaises(ValueError):
                check_panel(display(False), display(True, **{key: bytes(4)}), "ml")
        with self.assertRaises(ValueError):
            check_panel(display(False), display(True, **{
                "artwork-device-subtype": struct.pack("<I", 1986)}), "ml")

    def test_mj_user_state(self):
        args = "sheng-os=73 data-persist=2 aks-keybag=1 log=1 log-reserve=1024"
        def render(base, tag="mj"):
            text = ('[boot]\ndefault="macos"\ntimeout=8\n[[entry]]\nid="macos"\n'
                    'args="' + base + ' build-tag=m9 log-sys=1"\n')
            return menu_text(text, tag, base)
        self.assertIn("data-persist=2 aks-keybag=1 log-reserve=1024 "
                      "build-tag=mj keep-jobs=1 aks-user-notfound=0", render(args))
        for tag in ("mk", "ml", "mm", "mn", "mo", "mp", "mq"):
            self.assertEqual(render(args, tag), render(args).replace("build-tag=mj", "build-tag=" + tag))
        for bad in (" aks-user-notfound=1", " log=1", " data-reset=1", " log-sys=1"):
            with self.assertRaises(ValueError):
                render(args + bad)
        for required in ("log=1", "aks-keybag=1"):
            with self.assertRaises(ValueError):
                render(args.replace(required, ""))

    def test_reopen_policy(self):
        args = "sheng-os=73 data-persist=2"
        text = (
            '[boot]\ndefault="macos"\ntimeout=8\n[[entry]]\nid="macos"\n'
            'args="' + args + ' build-tag=m9 log-sys=1"\n'
        )
        for tag in ("ma", "mb", "mc"):
            self.assertEqual(menu_text(text, tag, args), text.replace("m9", tag))
        for tag in ("md", "me", "mf", "mg", "mh", "mi"):
            self.assertEqual(
                menu_text(text, tag, args),
                text.replace("m9 log-sys=1", f"{tag} log-sys=1 keep-jobs=1"),
            )
        for extra in ("keep-jobs=1", "z" * 975):
            changed = args + " " + extra
            with self.assertRaises(ValueError):
                menu_text(text.replace(args, changed), "md", changed)
        for unsafe in (
            "data-reset=1",
            "mac-empty=1",
            "autoreset=180",
            "ufs-bench=1",
            "data-persist=2",
        ):
            changed = args + " " + unsafe
            with self.assertRaises(ValueError):
                menu_text(text.replace(args, changed), "ma", changed)
        with self.assertRaises(ValueError):
            menu_text(text.replace("timeout=8", "timeout=0"), "mb", args)
