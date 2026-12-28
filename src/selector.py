# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Build the pinned sheng selector locally without packing a boot image."""

import argparse
import hashlib
import re
from shutil import copyfile
import subprocess as sp
from pathlib import Path

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("src", type=Path)
parser.add_argument("out", type=Path)
parser.add_argument(
    "--menu-keys", type=Path, help="Use sheng observer keys with stock fallback"
)
parser.add_argument(
    "--idle-test",
    action="store_true",
    help="Use only with the single-shot RAM iPadOS diagnostic",
)
parser.add_argument(
    "--bootconfig",
    action="store_true",
    help="Check Android bootconfig and legacy bootargs",
)
options = parser.parse_args()
if options.bootconfig and not options.menu_keys:
    parser.error("--bootconfig requires --menu-keys")
if options.idle_test and not options.menu_keys:
    parser.error("--idle-test requires --menu-keys")
src, out = options.src, options.out
for file, digest in [
    ("selector.c", "ee2b02a91df43db46db301928c77e8cdba16901551abfbc63687fc14a7872193"),
    ("bootflag.h", "7c68bed66e90259abf8e39d0a0381b888fbf67de616eb4364832588b9a3464b9"),
    (
        "selector_fdt.h",
        "67153b50d4f23f113c418f68bb719c85fe90c85ae88d2f2efaa552267b403a90",
    ),
]:
    if hashlib.sha256((src / file).read_bytes()).hexdigest() != digest:
        raise ValueError("Unexpected selector source")
out.mkdir(parents=True, exist_ok=False)
if options.menu_keys:
    keys = (
        options.menu_keys
        / "Platforms/Xiaomi/shengPkg/Drivers/ShengKeyInputDxe/ShengSpmiKeys.h"
    )
    notice = src / "NOTICE.md"
    if (
        hashlib.sha256(keys.read_bytes()).hexdigest()
        != "5d5dce1b7352407a8b565ca73c3d848257a380d967354708353bd4c05e835128"
    ):
        raise ValueError("Unexpected sheng key interface")
    if (
        hashlib.sha256(notice.read_bytes()).hexdigest()
        != "549d2b62e6fb227ea6a4c91898f270dff88802294771c4f0b889dd0abecf2f71"
    ):
        raise ValueError("Unexpected selector notice")
    # Reuse only the register-saving entry, the round-trip metadata contract
    # and the FDT parser. No owner channels, reset requests or SDAM access.
    text = (src / "selector.c").read_text()
    body = text[text.index('#include "selector_fdt.h"') : text.index("/* ---- MMIO")]
    dest = out / "source"
    dest.mkdir()
    for path in (
        notice,
        keys,
        src / "selector_fdt.h",
        Path(__file__).with_name("ShengMenuKey.h"),
        Path(__file__).with_name("ShengBootConfig.h"),
    ):
        copyfile(path, dest / path.name)
    (dest / "selector.c").write_text(
        "/* SPDX-License-Identifier: BSD-2-Clause-Patent */\n"
        "/* See NOTICE.md for the original selector and authors. */\n"
        + body
        + ("#define SHENG_BOOTCONFIG 1\n" if options.bootconfig else "")
        + ("#define SHENG_IDLE_RAM_TEST 1\n" if options.idle_test else "")
        + '#include "ShengMenuKey.h"\n'
    )
    src = dest
obj = out / "selector.o"
elf = out / "selector.elf"
flags = "-target aarch64-none-elf -std=c11 -O2 -ffreestanding -fno-builtin -fno-stack-protector -fno-unwind-tables -fno-asynchronous-unwind-tables -fno-pic -fno-pie -fno-jump-tables -mgeneral-regs-only -mstrict-align -mcmodel=tiny -mbranch-protection=none -fno-zero-initialized-in-bss -Wall -Wextra -Werror".split()
sp.run(["clang", *flags, "-c", src / "selector.c", "-o", obj], check=True)
sp.run(
    [
        "ld.lld",
        "-nostdlib",
        "-static",
        "--image-base=0",
        "-Ttext=0x0",
        "-e",
        "0x0",
        obj,
        "-o",
        elf,
    ],
    check=True,
)
sections = sp.check_output(["llvm-objdump", "-h", "-r", elf], text=True)
if "R_AARCH64" in sections or re.search(r"\s(DATA|BSS)\s*$", sections, re.M):
    raise ValueError("Selector requires extra data or relocations")
asm = sp.check_output(["llvm-objdump", "-d", elf], text=True)
if options.menu_keys and (re.search(r"\b(?:smc|hvc)\b", asm) or ".rodata" in sections):
    raise ValueError("Observer selector must use only its own text and no reset calls")
if re.search(r"\s(ldr|str|ldp|stp)\s+q|\sv[0-9]+\.", asm):
    raise ValueError("Unexpected SIMD")
sp.run(
    ["llvm-objcopy", "-O", "binary", "-j", ".text", elf, out / "selector.bin"],
    check=True,
)
print("Selector text bytes", (out / "selector.bin").stat().st_size)
