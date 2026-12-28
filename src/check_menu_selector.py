# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Run only the sheng key selector in an AArch64 emulator. Use an offline fixture."""

import argparse
import hashlib
import json
from pathlib import Path
import struct

import unicorn as uc
from unicorn import arm64_const as reg

from menu_launcher import FW, SHIM, require, OBSERVERS, BOOTCONFIG


def fdt(options, addresses=None, addr32=False):
    args = options.encode() + b"\0"
    body = struct.pack(">I4xI8sIII", 1, 1, b"chosen\0", 3, len(args), 0)
    body += args + bytes(-len(args) & 3)
    names = b"bootargs\0"
    if addresses is not None:
        for name, addr in zip(
            (b"linux,initrd-start\0", b"linux,initrd-end\0"), addresses
        ):
            body += struct.pack(">III", 3, 4 if addr32 else 8, len(names))
            body += struct.pack(">I" if addr32 else ">Q", addr)
            names += name
    body += struct.pack(">3I", 2, 2, 9)
    strings = 56 + len(body)
    return (
        struct.pack(
            ">10I",
            0xD00DFEED,
            strings + len(names),
            56,
            strings,
            40,
            17,
            16,
            0,
            len(names),
            len(body),
        )
        + bytes(16)
        + body
        + names
    )


def load(folder):
    report = json.loads((folder / "report.json").read_text())
    with (folder / "offline.bin").open("rb") as stream:
        require(
            hashlib.file_digest(stream, "sha256").hexdigest() == report["sha256"],
            "changed offline image",
        )

        def read(offset, length):
            stream.seek(4096 + offset)
            return stream.read(length)

        sel, efi = report["selector_offset"], report["uefi_offset"]
        head = read(0, 64)
        selector = read(sel, 65536)
        profiles = BOOTCONFIG if report.get("bootconfig") else OBSERVERS
        selector_sha, expected_length = profiles[report["transport"]]
        code = bytearray(selector[:expected_length])
        mark = report["meta_offset"] - sel
        code[mark + 16 : mark + 80] = bytes(64)
        require(
            hashlib.sha256(code).hexdigest() == selector_sha
            and not any(selector[len(code) :]),
            "invalid selector",
        )
        return report, head, selector, read(efi, 64), read(efi + 336 + 0x300000, 8)


ALLOWED_CFG = (
    "xbc",
    "xbc32",
    "xbc_split",
    "xbc_quoted",
    "xbc_pad",
    "xbc_repeat",
    "xbc_tail",
    "xbc_nul_binary",
)
DENIED_CFG = (
    "xbc_slot",
    "xbc_missing",
    "xbc_conflict",
    "xbc_charge",
    "xbc_rec",
    "xbc_bad_sum",
    "xbc_bad_magic",
    "xbc_bad_size",
    "xbc_overlap",
    "xbc_past_end",
    "xbc_nul",
    "xbc_nul_slot",
    "xbc_nul_board",
    "xbc_nul_mode",
    "xbc_nul_split",
    "xbc_nul_value",
    "xbc_padded_lines",
    "xbc_binary_mode",
    "xbc_binary_slot",
    "xbc_bad_tail_sum",
    "xbc_primary_binary",
    "xbc_tail_no_platform",
    "xbc_nul_start",
    "xbc_truncated",
    "xbc_bad_hw",
    "xbc_reversed",
)


def boot_inputs(scenario):
    base = 0xB7400000
    args = "bootconfig console=tty0"
    data = b"androidboot.hardware=qcom\nandroidboot.slot_suffix=_b\n"
    if scenario == "xbc_split":
        data = b"androidboot.hardware=qcom\n"
        args += " androidboot.slot_suffix=_b"
    if scenario == "xbc_repeat":
        args += " androidboot.hardware=qcom"
    if scenario == "xbc_quoted":
        data = b'androidboot.hardware = "qcom"\nandroidboot.slot_suffix = "_b"\n'
    if scenario == "xbc_slot":
        data = data.replace(b"_b", b"_a")
    if scenario == "xbc_missing":
        data = b"androidboot.hardware=qcom\n"
    if scenario == "xbc_conflict":
        args += " androidboot.slot_suffix=_a"
    if scenario == "xbc_charge":
        data += b"androidboot.mode=charger\n"
    if scenario == "xbc_rec":
        data += b"bootmonitor.bootmode=recovery\n"
    if scenario == "xbc_bad_hw":
        data += b"androidboot.hardware=other\n"
    if scenario == "xbc_nul":
        data += b"\0androidboot.mode=recovery\n"
    if scenario == "xbc_tail":
        data += b"\0androidboot.console=tty0\n"
    if scenario == "xbc_padded_lines":
        data += bytes(7) + b"androidboot.hardware=qcom\n\0\0console=tty0\n"
    if scenario == "xbc_nul_slot":
        data += b"\0androidboot.slot_suffix=_a\n"
    if scenario == "xbc_nul_board":
        data += b"\0androidboot.hardware=other\n"
    if scenario == "xbc_nul_mode":
        data += b"\0console=tty0\n\0bootmonitor.bootmode=poweroff_cg\n"
    if scenario == "xbc_nul_split":
        data = data.replace(b"\nandroidboot.slot", b"\n\0androidboot.slot")
    if scenario == "xbc_nul_value":
        data = data.rstrip() + b"\0x\n"
    if scenario == "xbc_nul_binary":
        data += b"\0\x86\x01\n"
    if scenario == "xbc_binary_mode":
        data += b"\0\x86\x01androidboot.mode=recovery\0"
    if scenario == "xbc_binary_slot":
        data += b"\0\x97\x01\0androidboot.slot_suffix=_a"
    if scenario == "xbc_bad_tail_sum":
        data += b"\0\x97\x01\0"
    if scenario == "xbc_primary_binary":
        data += b"\x86\n"
    if scenario == "xbc_tail_no_platform":
        data = b"test=1\n\0" + data
    if scenario == "xbc_nul_start":
        data = b"\0" + data
    data += bytes(-len(data) & 3)
    total = 0xFFFFFFFF if scenario == "xbc_bad_size" else len(data)
    checksum = sum(data) + (scenario in ("xbc_bad_sum", "xbc_bad_tail_sum"))
    magic = b"#BOOTCONFIG\n" if scenario != "xbc_bad_magic" else bytes(12)
    body = bytes(512) + data + struct.pack("<II", total, checksum) + magic
    if scenario == "xbc_pad":
        body += bytes(3)
    if scenario == "xbc_truncated":
        body = body[:9]
    start, end = base, base + len(body)
    if scenario == "xbc_overlap":
        start = 0xA9000000
    if scenario == "xbc_past_end":
        end = 0xB8000001
    if scenario == "xbc_reversed":
        start, end = end, start
    return fdt(args, (start, end), scenario == "xbc32"), base, body


def emulate(fixture, scenario, *, pulse=None):
    m, header, selector, shim, packed = fixture
    if pulse is not None:
        require(
            scenario == "xbc" and m["transport"] != "r1",
            "expected normal bootconfig selector",
        )
    base = 0xA8010000 if scenario != "base" else 0xA8300000
    core, obs, dt, stack = 0xC400000, 0xC440000, 0xB6000000, 0xB7000000
    sel, menu = base + m["selector_offset"], base + m["uefi_offset"]
    stock = base + 4 + ((m["orig_code1"] & ((1 << 26) - 1)) << 2)
    cmd = "androidboot.hardware=qcom androidboot.slot_suffix=_b"
    cmd += {
        "recovery": " bootmonitor.bootmode=recovery",
        "charge": " bootmonitor.bootmode=poweroff_cg",
        "charger": " androidboot.mode=charger",
        "recovery2": " androidboot.mode=recovery",
        "near": " bootmonitor.bootmode=recoveryX",
    }.get(scenario, "")
    if scenario == "slot":
        cmd = cmd.replace("_b", "_a")
    if scenario == "board":
        cmd = cmd.replace("qcom", "other")
    cpu = uc.Uc(uc.UC_ARCH_ARM64, uc.UC_MODE_ARM)

    def place(addr, data, size=None):
        cpu.mem_map(addr, size or ((len(data) + 4095) & ~4095))
        cpu.mem_write(addr, data)

    place(base, header)
    if stock & ~4095 != base:
        place(stock & ~4095, bytes(4))
    place(sel, selector)
    place(menu, shim)
    place(
        menu + 0x300000, bytes(336) + (packed if scenario != "transport" else bytes(8))
    )
    if scenario.startswith("xbc"):
        tree, pa, data = boot_inputs(scenario)
        place(dt, tree)
        place(pa, data)
    else:
        place(dt, fdt(cmd) if scenario != "broken" else bytes(48))
    place(
        core,
        struct.pack("<II", 0x70000000 if scenario != "v8" else 0x80000000, 3),
        0x3000,
    )
    cpu.mem_write(
        core + 0x2000,
        struct.pack("<III", 0, 0x1300, 0x18D00 if scenario != "gpio" else 0),
    )
    place(obs, bytes(96))
    cpu.reg_write(reg.UC_ARM64_REG_PSTATE, 0x145)
    cpu.reg_write(reg.UC_ARM64_REG_SP, stack)
    args = [dt, 0x1111, 0x2222, 0x3333]
    for i, a in enumerate(args):
        cpu.reg_write(reg.UC_ARM64_REG_X0 + i, a)
    cycles = 0
    events = 0
    exits = []

    def system(machine, dest, cp, _):
        nonlocal cycles
        op = (cp.op0, cp.op1, cp.crn, cp.crm, cp.op2)
        if op == (3, 3, 14, 0, 2):
            cycles += 192000
            value = cycles
        elif op == (3, 3, 14, 0, 0):
            value = 0 if scenario == "clock" else 19200000
        elif op == (3, 0, 4, 2, 2):
            value = 8 if scenario == "el2" else 4
        elif op == (3, 0, 1, 0, 0):
            value = 1 if scenario == "mmu" else 0
        else:
            require(op == (3, 3, 4, 2, 1), "unexpected register")
            return 0
        machine.reg_write(dest, value)
        return 1

    def write(machine, access, addr, size, value, _):
        nonlocal events
        if sel <= addr and addr + size <= sel + 65536:
            require(sel + 224 <= addr < sel + 0x2180, "stack address")
            return
        require(
            addr in (obs + 32, obs + 64) and size == 4 and value == 0x08000100,
            "unexpected MMIO write",
        )
        key = addr == obs + 64
        require(key == bool(events % 2), "unexpected key read order")
        i = events // 2
        events += 1
        up = 8 <= i < 19
        if scenario == "idle" or (
            scenario.startswith("xbc") and m["transport"] == "r1"
        ):
            up = False
        if scenario == "brief":
            up = 8 <= i < 13
        if scenario == "stuck":
            up = i >= 8
        if scenario == "held":
            up = i < 19
        if pulse is not None:
            up = pulse[0] <= i < pulse[1]
        p = (
            0x40
            if scenario == "down" and i == 10
            else 0x80
            if scenario == "power" and i == 10
            else 0
        )
        level = int(not up) if key else p
        status = 3 if scenario == "error" and i == 9 else 1
        machine.mem_write(addr + 8, struct.pack("<I", status))
        machine.mem_write(addr + 24, struct.pack("<I", level))

    def exit_path(machine, address, size, _):
        exits.append(address)
        machine.emu_stop()

    cpu.hook_add(uc.UC_HOOK_INSN, system, None, 1, 0, reg.UC_ARM64_INS_MRS)
    cpu.hook_add(uc.UC_HOOK_MEM_WRITE, write)
    for addr in (menu, stock):
        cpu.hook_add(uc.UC_HOOK_CODE, exit_path, None, addr, addr)
    cpu.emu_start(base, 0, count=450000)
    select_efi = (
        scenario == "idle" if m["transport"] == "r1" else scenario in ("tap", "near")
    )
    expected = menu if select_efi or scenario in ALLOWED_CFG else stock
    if pulse is not None:
        # Four idle samples, six pressed samples and four released samples
        # must all fit inside the observer's 150-sample window.
        start, end = pulse
        expected = menu if 4 <= start and end - start >= 6 and end <= 146 else stock
    require(
        exits == [expected],
        f"{scenario} {pulse=} unexpected branch {exits} after {events} reads",
    )
    require(
        [cpu.reg_read(reg.UC_ARM64_REG_X0 + i) for i in range(4)] == args,
        "entry arguments",
    )
    require(cpu.reg_read(reg.UC_ARM64_REG_SP) == stack, "SP")
    require(cpu.reg_read(reg.UC_ARM64_REG_PSTATE) & 0x3C0 == 0x140, "DAIF")
    if scenario in DENIED_CFG or scenario in (
        "recovery",
        "charge",
        "charger",
        "recovery2",
        "slot",
        "board",
        "base",
        "broken",
        "el2",
        "mmu",
        "transport",
        "v8",
        "gpio",
        "clock",
    ):
        require(not events, f"{scenario} touched the observer")
    return expected == menu


def key_timing(fixture):
    """Exercise the assembled selector with single presses at both sampling boundaries."""
    require(fixture[0].get("bootconfig"), "timing sweep requires bootconfig")
    widths = (1, 5, 6, 7, 10, 20, 50, 150)
    for width in widths:
        starts = [
            t for t in range(151) if emulate(fixture, "xbc", pulse=(t, t + width))
        ]
        accepted = f"{starts[0]}..{starts[-1]}" if starts else "none"
        print(f"Volume up held for {width} samples, accepted start indices {accepted}")
    print(f"PASS {151 * len(widths)} volume-up intervals in the observer model")


def handoff(folder, report):
    """Execute the real inner BootShim, stopping before the UEFI entry."""
    dt = 0xB6000000
    first = 0xA8010000 + report["uefi_offset"]
    dest = 0xA7100000
    mailbox = dest - 4096
    size = 0x300000
    volume = first + SHIM + size
    count = report["uefi_size"] - SHIM - size
    require(0 < count <= 144 << 20 and count % 4096 == 0, "invalid packed size")
    with (folder / "offline.bin").open("rb") as f:
        f.seek(4096 + report["uefi_offset"])
        # The shim copies the FD and reads only the FAT chunk index. It
        # does not read the contents of either personal Data seed.
        body = f.read(SHIM + size + min(count, 3 * 4096))
    require(
        hashlib.sha256(body[SHIM : SHIM + size]).hexdigest() == FW,
        "unexpected firmware",
    )
    cpu = uc.Uc(uc.UC_ARCH_ARM64, uc.UC_MODE_ARM)
    cpu.reg_write(reg.UC_ARM64_REG_PSTATE, 0x3C5)
    cpu.reg_write(reg.UC_ARM64_REG_X0, dt)
    cpu.mem_map(first, (len(body) + 4095) & ~4095)
    cpu.mem_write(first, body)
    cpu.mem_protect(
        first, (len(body) + 4095) & ~4095, uc.UC_PROT_READ | uc.UC_PROT_EXEC
    )
    cpu.mem_map(mailbox, size + 4096)
    cpu.emu_start(first, dest, count=7000000)
    require(cpu.reg_read(reg.UC_ARM64_REG_PC) == dest, "missed FD entry")
    require(cpu.reg_read(reg.UC_ARM64_REG_X0) == dt, "lost FDT argument")
    require(
        cpu.mem_read(dest, size) == body[SHIM : SHIM + size], "firmware copy mismatch"
    )
    magic, data, length = struct.unpack("<8sQQ", cpu.mem_read(mailbox, 24))
    require((magic, data, length) == (b"UNXNRDK1", volume, count), "bad mailbox")
    print("PASS shim copied", size, "bytes, FDT preserved, packed disk", count, "bytes")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    p.add_argument(
        "--timing",
        action="store_true",
        help="Sweep the normal bootconfig selector's volume-up window",
    )
    options = p.parse_args()
    folder = options.folder
    sample = load(folder)
    cases = "idle tap brief held stuck down power error recovery charge charger recovery2 slot board base broken el2 mmu transport v8 gpio clock near".split()
    if sample[0].get("bootconfig"):
        cases.extend(ALLOWED_CFG + DENIED_CFG)
    launches = sum(emulate(sample, name) for name in cases)
    print(
        "PASS",
        len(cases),
        "AArch64 paths,",
        launches,
        "menu,",
        len(cases) - launches,
        "stock, SP/DAIF and arguments preserved, observer reads only",
    )
    handoff(folder, sample[0])
    if options.timing:
        key_timing(sample)
