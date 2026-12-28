# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Check archived sheng boot partitions offline. Does not certify current device state."""

import hashlib
import json
import struct
import zlib

BLOCK = 4096
ARCHIVE = "641db41443e5401e17a9eb1afdba7c771b215982209d43b482dae8f9b311d8ed"


def need(ok, reason):
    if not ok:
        raise ValueError(reason)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def read_part(path, size):
    need(
        path.is_file() and path.stat().st_size == size,
        f"Wrong file or size: {path.name}",
    )
    return path.read_bytes()


def boot_size(head, tail):
    # The sheng boot LUN reserves six blocks before its secondary GPT header.
    def parse(region, offset, here, other, table):
        h = bytearray(region[offset : offset + 92])
        fields = struct.unpack("<8sIIIIQQQQ16sQIII", h)
        (
            sig,
            version,
            length,
            crc,
            reserved,
            current,
            peer,
            first,
            last,
            guid,
            lba,
            count,
            width,
            entries_crc,
        ) = fields
        struct.pack_into("<I", h, 16, 0)
        need(
            (sig, version, length, reserved, current, peer, lba, count, width)
            == (b"EFI PART", 65536, 92, 0, here, other, table, 96, 128),
            "Unexpected boot GPT",
        )
        need(zlib.crc32(h) == crc and guid != bytes(16), "Boot GPT header CRC or GUID")
        pos = 2 * BLOCK if here == 1 else 0
        entries = region[pos : pos + count * width]
        need(zlib.crc32(entries) == entries_crc, "Boot GPT entries CRC")
        return first, last, guid, entries

    need(len(head) == 6 * BLOCK and len(tail) == 7 * BLOCK, "Missing boot LUN coverage")
    last_lba = struct.unpack_from("<Q", head, BLOCK + 32)[0]
    primary = parse(head, BLOCK, 1, last_lba, 2)
    need(
        primary == parse(tail, 6 * BLOCK, last_lba, 1, last_lba - 6),
        "Boot GPT copies disagree",
    )
    first, last, _, table = primary
    need(first == 6 and last == last_lba - 7, "Boot GPT reserved range")
    sizes = {}
    bounds = []
    for off in range(0, len(table), 128):
        if table[off : off + 16] == bytes(16):
            continue
        start, end = struct.unpack_from("<QQ", table, off + 32)
        name = table[off + 56 : off + 128].decode("utf-16le").split(chr(0))[0]
        need(
            first <= start <= end <= last and name not in sizes,
            "Invalid boot partition",
        )
        need(
            all(end < a or b < start for a, b in bounds), "Overlapping boot partitions"
        )
        bounds.append((start, end))
        sizes[name] = (end + 1 - start) * BLOCK
    return sizes


def check_archive(folder, rom):
    manifest = (folder / "manifest.json").read_bytes()
    need(sha(manifest) == ARCHIVE, "Unexpected backup index")
    archive = json.loads(manifest)

    def load(name):
        key = "prior-boot/" + name
        info = archive["files"][key]
        data = read_part(folder / key, info["bytes"])
        need(sha(data) == info["sha256"], f"Archive checksum: {name}")
        return data

    from dual_sys.gpt import GPT

    head = load("sda-head.bin")
    gpt = GPT(
        head,
        load("sda-tail.bin"),
        BLOCK,
        struct.unpack_from("<Q", head, BLOCK + 32)[0] + 1,
    )
    sizes = boot_size(load("sde-head.bin"), load("sde-tail.bin"))
    for e in gpt.entries:
        if e["name"] in ("vbmeta_system_a", "vbmeta_system_b", "userdata"):
            need(e["name"] not in sizes, "Ambiguous partition name")
            sizes[e["name"]] = (e["end"] + 1 - e["start"]) * BLOCK
    need(sizes["userdata"] == archive["partition_bytes"], "Archive layout mismatch")
    need(
        sizes["boot_b"] == 192 << 20 and len(rom) == 96 << 20,
        "ROM and partition are distinct inputs",
    )
    for name in (
        "boot_a",
        "boot_b",
        "recovery_a",
        "recovery_b",
        "vendor_boot_a",
        "vendor_boot_b",
        "init_boot_a",
        "init_boot_b",
        "vbmeta_a",
        "vbmeta_b",
        "vbmeta_system_a",
        "vbmeta_system_b",
        "dtbo_a",
        "dtbo_b",
    ):
        data = load(name + ".img")
        need(len(data) == sizes[name], f"Incomplete partition: {name}")
        if name == "boot_b":
            end = struct.unpack_from(">Q", rom, len(rom) - 52)[0]
            need(
                rom[-64:-60] == data[-64:-60] == b"AVBf"
                and end
                == struct.unpack_from(">Q", data, len(data) - 52)[0]
                == 47599616,
                "Unexpected original image bounds",
            )
            need(data[:end] == rom[:end], "Saved slot B differs inside Android image")
            result = dict(
                boot_b_partition_bytes=len(data),
                boot_b_backup_sha256=sha(data),
                rom_file_bytes=len(rom),
                matching_prefix_bytes=end,
                metadata_differs=data[end : len(rom)] != rom[end:],
                archived_partitions=14,
                live_verified=False,
                current_userdata_backed_up=False,
            )
    return result
