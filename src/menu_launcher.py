# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Offline sheng stock fallback with the verified RAM menu embedded. No device I/O."""

import argparse
import hashlib
import json
from pathlib import Path
import struct
import sys
import tempfile
import zlib

from ram_fastboot import check_image
from ram_menu import SHIM, MAX_PACKED, transport
from rollback import check_archive

ROM = "d76b763a949a1a6664418d027c5a89305bb27e9262775624a4d6fc8a92220fb6"
SELECTOR = "7f36d1d59a84b6b726856851d961a3fee425c9d4cb42cf47a1e9e84ddaba7211"
IDLE_TEST = "fc5894fdd85d21ecd28b2822d5e4278109d6691448e2a2423aaafd7172e573db"
CFG_KEYS = ("bf455fb027e9e47b90e1b07448ebc77e9bce322fb194205f3715a523c8a5c4b4", 17592)
CFG_IDLE = ("10559f617927d6bdf2e9d1def6c2c353af7d33e2e69b53020a0333ee2308df43", 17512)
OBSERVERS = {
    "m2": (SELECTOR, 11144),
    "m5": (SELECTOR, 11144),
    "mh": CFG_KEYS,
    "r1": (IDLE_TEST, 11064),
}
BOOTCONFIG = {"m2": CFG_KEYS, "m5": CFG_KEYS, "mh": CFG_KEYS, "r1": CFG_IDLE}
FW = "301e261f48f955de5e63225c7bd254c5feb0b1496afd7d746d53ff0f325ef1e4"
DTB = "e0bb2ed85501cbd45533402c46d829a90c16589d3328c585544cb5194b68ec15"
REF = {
    "tooling/common.py": "367ef083150a135c41ce73b8c64b82482806d9d7a9c78f6af6b59b6f482155e9",
    "tooling/firmware/pack_triboot.py": "62d511ac0161f91596b0158074a3ca0ffb250313754074f9a47e7662ef55c516",
}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def region_size(start, kernel, partition):
    require(partition == 192 << 20, "unknown boot capacity")
    require(0xA8000000 <= start <= 0xA8200000, "unknown load base")
    image = 4096 + ((kernel + 4095) & ~4095)
    require(kernel > 0 and image <= partition - (1 << 20), "reserve for boot metadata")
    require(start + image - 4096 <= 0xB4000000, "kernel range limit")
    return image


def checked_menu(folder, firmware, label):
    require(label in OBSERVERS, "unknown menu")
    path = folder / "boot.img"
    check_image(path, label)
    fd = firmware.read_bytes()
    require(digest(fd) == FW and len(fd) == 0x300000, "firmware mismatch")
    image = path.read_bytes()
    size = struct.unpack_from("<I", image, 8)[0]
    stream = zlib.decompressobj(31)
    plain = stream.decompress(
        image[4096 : 4096 + size], SHIM + len(fd) + MAX_PACKED + 4096
    )
    require(stream.eof and digest(stream.unused_data) == DTB, "unexpected DTB")
    _, envelope = transport(image, fd, stream.unused_data)
    require(plain == plain[:SHIM] + fd + envelope, "non-contiguous transport")
    require(len(plain) <= 144 << 20, "inner image too large")
    return plain


def run(core, ref, stock, archive, selector, firmware, menu, out, label):
    sys.path.insert(0, str(core / "scripts"))
    require(not out.exists() and not out.is_symlink(), "new output directory required")
    raw = stock.read_bytes()
    require(digest(raw) == ROM, "wrong sheng ROM")
    state = check_archive(archive, raw)
    partition = state["boot_b_partition_bytes"]
    sel = selector.read_bytes()
    checked_config = BOOTCONFIG.get(label) == (digest(sel), len(sel))
    require(
        checked_config
        or (label in ("m2", "r1") and (digest(sel), len(sel)) == OBSERVERS[label]),
        "unknown selector and menu pairing",
    )
    plain = checked_menu(menu, firmware, label)
    with tempfile.TemporaryDirectory() as tmp:
        for name, expect in REF.items():
            data = (ref / name).read_bytes()
            require(digest(data) == expect, "changed packer " + name)
            target = Path(tmp) / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
        sys.path.insert(0, tmp)
        from tooling.firmware import pack_triboot as pack

        # The ROM file is padded to 96 MiB. The original GPT and the exact
        # archived boot_b both measure 192 MiB. Keep the same 1 MiB margin.
        require(partition == 192 << 20 and len(raw) == 96 << 20, "unexpected sizes")
        pack.STOCK_PARTITION = partition
        pack.UNSIGNED_LIMIT = partition - (1 << 20)
        combined, _ = pack.pack_triboot_image(raw, sel, plain)
        m = pack.verify_triboot_image(combined)
        restored = pack.unpack_stock_boot_image(combined)
        end = pack.avb_orig_size(raw)
        require(
            restored == raw[: len(restored)] and end == len(restored) + 16384,
            "original kernel and header did not round trip",
        )
        require(raw[len(restored) :][:4] == b"AVB0", "unexpected ROM trailer")
        kernel = pack.read_v4_boot(combined)["kernel"]
        off = m["selector_offset"]
        entry = m["uefi_offset"]
        page = region_size(pack.ABL_KERNEL_BASE, len(kernel), partition)
        require(
            off == 48234496
            and entry == off + 65536
            and m["orig_kernel_size"] == 47577600
            and page == len(combined)
            and m["image_size"] == page - 4096
            and m["uefi_size"] == len(plain)
            and kernel[entry:] == plain,
            "unexpected combined layout",
        )
        require(not any(kernel[off + len(sel) : entry]), "selector gap")
        recovered = bytearray(kernel[off : off + len(sel)])
        meta = m["meta_offset"] - off
        recovered[meta + 16 : meta + 80] = bytes(64)
        require(bytes(recovered) == sel, "selector does not round trip")
        m.update(
            transport=label,
            stock_recovered_bytes=len(restored),
            menu_image_bytes=len(plain),
            boot_bytes=partition,
            free_bytes=partition - len(combined),
            sha256=digest(combined),
            observer_sha256=digest(sel),
            bootconfig=checked_config,
            idle_ram_diagnostic=label == "r1",
            device_tested=False,
            signed=False,
        )
        out.mkdir(mode=0o700)
        (out / "offline.bin").write_bytes(combined)
        (out / "report.json").write_text(json.dumps(m, indent=2, sort_keys=True) + "\n")
        print(
            "Offline only", len(combined), "bytes, headroom", m["free_bytes"], "bytes"
        )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for key in (
        "core",
        "ref",
        "stock",
        "archive",
        "selector",
        "firmware",
        "menu",
        "out",
    ):
        p.add_argument(key, type=Path)
    p.add_argument("--label", choices=OBSERVERS, required=True)
    run(**vars(p.parse_args()))
