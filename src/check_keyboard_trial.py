# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Compare two pinned RAM images and parse the linked keyboard layouts offline."""

import argparse
from pathlib import Path
import subprocess
import sys
import tempfile

from capacity_menu import compare_tree, keyboard_test_menu, LAYOUT_FEATURE
from capacity_plan import digest, require
from ram_fastboot import check_image
from ram_menu import roundtrip

PARSER = "e31e90a24c27ad6cbe981650d12a1a4124065b03"
ORIGINAL = "d25f421e7097191a2d6307bd778d711b89096c78f2b944d4310a108d9b56e9a5"
BASE = "EFI/UniXNU/"
MAC = BASE + "Payloads/macos/kernel.macho"
MENU = BASE + "unixnu.toml"


def descriptors(old, new):
    prefix = bytes.fromhex("05 01 09 06 a1 01 85 05 05 07 19 e0 29 e7")
    require(old.count(prefix) == 1, "ambiguous m6 keyboard")
    start = old.index(prefix)
    baseline = old[start : start + 90]
    require(digest(baseline) == ORIGINAL, "unexpected m6 descriptor")
    candidate = baseline[:64] + LAYOUT_FEATURE + baseline[64:]
    require(
        new.count(prefix) == new.count(candidate) == 1,
        "changed input, output or layout descriptor",
    )
    return baseline + candidate


def parse(iohid, blob):
    def git(*args):
        return subprocess.check_output(["git", "-C", iohid, *args], text=True).strip()

    require(git("rev-parse", "HEAD") == PARSER, "wrong IOHIDFamily revision")
    require(
        not git(
            "status",
            "--porcelain",
            "--untracked-files=all",
            "--",
            "IOHIDSystem",
            "IOHIDFamily",
        ),
        "use a clean parser checkout",
    )
    system = iohid / "IOHIDSystem"
    sources = sorted((system / "IOHIDDescriptorParser").glob("*.c"))
    require(len(sources) == 36, "incomplete parser sources")
    with tempfile.TemporaryDirectory() as folder:
        exe = Path(folder) / "test-keyboard"
        subprocess.run(
            [
                "xcrun",
                "--sdk",
                "macosx",
                "clang",
                "-std=c17",
                "-O1",
                "-fsanitize=address",
                "-isystem",
                system / "IOKit/hidsystem",
                "-I",
                iohid / "IOHIDFamily",
                Path(__file__).with_name("test_keyboard_layout.c"),
                *sources,
                "-o",
                exe,
            ],
            check=True,
        )
        subprocess.run([exe], input=blob, check=True)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    for arg in ("core", "work", "m6", "m9", "iohid"):
        ap.add_argument(arg, type=Path)
    args = ap.parse_args()
    sys.path.insert(0, str(args.core / "scripts"))
    from unixnu import ramdisk

    def verify(path, tag):
        check_image(path / "boot.img", tag)
        return roundtrip(
            path, args.work / "install/ramonly/fw.fd", args.work / "fw", ramdisk
        )

    transport, old, _ = verify(args.m6, "m6")
    other, new, _ = verify(args.m9, "m9")
    require(transport == other, "changed transport or Android device tree")
    require(len(old) == 13 and new.keys() == old.keys(), "unexpected RAM files")
    require(
        {k for k in old if old[k] != new[k]} == {MAC, MAC + ".adt", MENU},
        "unexpected change outside macOS kernel, ADT and menu",
    )
    a, b = args.m6 / "stage", args.m9 / "stage"
    compare_tree((a / (MAC + ".adt")).read_bytes(), (b / (MAC + ".adt")).read_bytes())
    kernel = (b / MAC).read_bytes()
    require(
        keyboard_test_menu((a / MENU).read_text(), kernel) == (b / MENU).read_text(),
        "unexpected menu change",
    )
    parse(args.iohid, descriptors((a / MAC).read_bytes(), kernel))
    print("PASS m6 to m9, both RAM images, 10 identical files, ADT and reopen menu")


if __name__ == "__main__":
    main()
