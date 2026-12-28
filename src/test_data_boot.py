# SPDX-License-Identifier: BSD-2-Clause-Patent
from copy import deepcopy
import hashlib
import unittest

from data_boot import audit, LOG, PAGE, PROFILES, RATIO_TAGS, GRAPHICS_TAGS, layout


def records(blank=False, profile=None):
    result = []
    for key in ("ipados", "macos"):
        plan = layout(key, profile)
        item = dict(
            plan,
            key=key,
            state="matching header",
            generation=1,
            present=4,
            metadata_sha256=("c" if key == "macos" else "d") * 64,
        )
        if blank and key == "macos":
            del item["generation"]
            item.update(
                state="zero header and bitmap",
                present=0,
                metadata_sha256=hashlib.sha256(
                    bytes(plan["metadata_blocks"] * PAGE)
                ).hexdigest(),
            )
        result.append(item)
    return result


class Evidence(unittest.TestCase):
    def setUp(self):
        self.a, self.b = records(True), records()
        self.log = bytearray(8192 * PAGE)
        self.h = [
            b"SHLOG001",
            5,
            168,
            1,
            257737472,
            8192,
            1,
            32,
            20,
            33,
            16,
            509,
            510,
            1019,
            510,
            0,
            0,
            0,
            2,
            b"m1",
        ]
        self.row = (
            b"#slot 509 t=1018s tag=m1\nD st=3 hdr=0 gpt=0/0 lba=%x pres=4 "
            b"ld=3 wr=5 cm=2 er=0 pages=55050240\n" % 202431599
        )

    def check(self, fields=None, row=None, fresh=True):
        LOG.pack_into(self.log, 0, *(self.h if fields is None else fields))
        block = 33 * PAGE
        self.log[block : block + PAGE] = (row or self.row).ljust(PAGE, b"\0")
        return audit(self.log, self.a, self.b, "macos", fresh)

    def test_boot(self):
        self.assertEqual(self.check()["snapshots"], 510)
        with self.assertRaises(ValueError):
            self.check(fresh=False)
        self.a = records()
        with self.assertRaises(ValueError):
            self.check()
        self.assertEqual(
            self.check(row=self.row.replace(b"st=3", b"st=2"), fresh=False)["writes"], 5
        )

    def test_wrong_report(self):
        original = deepcopy(self.b)
        for index, key, value in (
            (0, "metadata_sha256", "a" * 64),
            (0, "key", "macos"),
            (1, "generation", 2),
            (1, "header", 10484039),
            (1, "present", 3),
        ):
            self.b = deepcopy(original)
            self.b[index][key] = value
            with self.assertRaises(ValueError):
                self.check()
        self.b = original
        self.a[1]["metadata_sha256"] = "a" * 64
        with self.assertRaises(ValueError):
            self.check()

    def test_trial_requires_explicit_match(self):
        self.check()
        trials = {tag for tag, system in PROFILES.items() if system == "ipados"}
        for tag in trials | {"other"}:
            with self.assertRaisesRegex(ValueError, "Tag does not match"):
                audit(self.log, self.a, self.b, "macos", True, tag)
        self.h[4] = 190628608
        self.h[-1] = b"h8"
        LOG.pack_into(self.log, 0, *self.h)
        plan = layout("ipados")
        row = self.row.replace(b"st=3", b"st=2").replace(b"m1", b"h8")
        row = row.replace(b"%x" % 202431599, b"%x" % (123527936 + plan["header"]))
        row = row.replace(b"55050240", b"%d" % plan["pages"])
        self.log[33 * PAGE : 34 * PAGE] = row.ljust(PAGE, b"\0")
        self.assertEqual(
            audit(self.log, self.a, self.a, "ipados", expected_tag="h8")["tag"], "h8"
        )
        with self.assertRaises(ValueError):
            audit(self.log, self.a, self.a, "ipados", expected_tag="h9")
        for tag in sorted(trials - {"h7", "h8"} - RATIO_TAGS):
            self.h[-1] = tag.encode()
            LOG.pack_into(self.log, 0, *self.h)
            self.log[33 * PAGE : 34 * PAGE] = row.replace(b"h8", tag.encode()).ljust(
                PAGE, b"\0"
            )
            self.assertEqual(
                audit(self.log, self.a, self.a, "ipados", expected_tag=tag)["tag"], tag
            )
        with self.assertRaises(ValueError):
            audit(self.log, self.a, self.a, "ipados")
        with self.assertRaises(ValueError):
            audit(self.log, self.a, self.a, "ipados", expected_tag="m1")

    def test_ratio_profile(self):
        for key, tag, base, log_lba in (
            ("macos", b"m2", 130682368, 257737472),
            ("macos", b"m4", 130682368, 257737472),
            *(
                ("macos", x, 130682368, 257737472)
                for x in (b"m9", b"ma", b"mb", b"mh", b"mg", b"mf", b"me", b"md", b"mc")
            ),
            ("ipados", b"r1", 67150592, 130674176),
            *(
                ("ipados", x.encode(), 67150592, 130674176)
                for x in sorted(GRAPHICS_TAGS)
            ),
        ):
            plan = layout(key, "ratio")
            fresh = key == "macos" and tag in (b"m2", b"m4")
            self.h[4], self.h[-1] = log_lba, tag
            LOG.pack_into(self.log, 0, *self.h)
            row = self.row.replace(b"m1", tag)
            row = row.replace(b"%x" % 202431599, b"%x" % (base + plan["header"]))
            row = row.replace(b"55050240", b"%d" % plan["pages"])
            if not fresh:
                row = row.replace(b"st=3", b"st=2")
            self.log[33 * PAGE : 34 * PAGE] = row.ljust(PAGE, b"\0")
            report = audit(
                self.log,
                records(fresh, "ratio"),
                records(False, "ratio"),
                key,
                fresh,
                tag.decode(),
                ratio=tag.decode() in GRAPHICS_TAGS,
            )
            self.assertEqual(report["tag"], tag.decode())
            if tag in (b"m9", b"ma", b"mb", b"mh", b"mg", b"mf", b"me", b"md", b"mc"):
                with self.assertRaisesRegex(ValueError, "existing macOS volume"):
                    audit(
                        self.log,
                        records(True, "ratio"),
                        records(False, "ratio"),
                        key,
                        True,
                        tag.decode(),
                    )
            if tag.decode() in GRAPHICS_TAGS:
                with self.assertRaises(ValueError):
                    audit(
                        self.log,
                        records(False, "ratio"),
                        records(False, "ratio"),
                        key,
                        fresh,
                        tag.decode(),
                    )
                with self.assertRaises(ValueError):
                    audit(
                        self.log,
                        records(),
                        records(),
                        key,
                        fresh,
                        tag.decode(),
                        ratio=True,
                    )
            with self.assertRaises(ValueError):
                audit(self.log, records(fresh), records(), key, fresh, tag.decode())

    def test_installed_menu_resumes_m4_after_first_use(self):
        # The normal m5 transport starts the same kernel as m4. A second
        # creation or a stale first-use log cannot prove a successful reopen.
        before = records(False, "ratio")
        after = deepcopy(before)
        after[1].update(present=7, metadata_sha256="e" * 64)
        self.h[-1] = b"m4"
        LOG.pack_into(self.log, 0, *self.h)
        offset = 33 * PAGE
        row = (
            b"#slot 509 t=1018s tag=m4\nD st=2 hdr=0 gpt=0/0 lba=%x pres=6 "
            b"ld=3 wr=5 cm=2 er=0 pages=122159104\n" % 135320687
        )

        def reopen(snapshot, tag="m4"):
            self.log[offset : offset + PAGE] = snapshot.ljust(PAGE, b"\0")
            return audit(self.log, before, after, "macos", expected_tag=tag)

        checked = reopen(row)
        self.assertFalse(checked["fresh"])
        self.assertEqual(checked["generation"], 1)
        self.assertEqual(checked["bitmap_pages"], 7)
        for tag in ("m2", "m5"):
            with self.assertRaises(ValueError):
                reopen(row, tag)
        for old, new in (
            (b"st=2", b"st=3"),
            (b"m4", b"m2"),
            (b"pres=6", b"pres=3"),
            (b"pres=6", b"pres=8"),
            (b"122159104", b"56360960"),
            (b"%x" % 135320687, b"%x" % 74057543),
        ):
            with self.subTest(change=new), self.assertRaises(ValueError):
                reopen(row.replace(old, new))

    def test_reject_unknown_ratio_pair(self):
        with self.assertRaisesRegex(ValueError, "Unsupported tag"):
            audit(self.log, self.a, self.b, "ipados", expected_tag="h8", ratio=True)

    def test_log(self):
        for index, value in (
            (0, b"bad"),
            (4, 190628608),
            (10, 12),
            (11, 0),
            (12, 0),
            (15, 1),
            (16, 3),
            (17, 1),
            (19, b"h7"),
        ):
            fields = self.h.copy()
            fields[index] = value
            with self.assertRaises(ValueError):
                self.check(fields=fields)
        for old, new in (
            (b"509", b"0"),
            (b"m1", b"h7"),
            (b"st=3", b"st=7"),
            (b"lba=", b"lba=f"),
            (b"wr=5", b"wr=0"),
            (b"er=0", b"er=1"),
            (b"gpt=0/0", b"gpt=0/1"),
            (b"pages=55050240", b"pages=56360960"),
        ):
            with self.subTest(old=old), self.assertRaises(ValueError):
                self.check(row=self.row.replace(old, new))
