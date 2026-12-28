# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Check read-only sheng Data metadata against both packed seeds. Never open a device."""

import argparse
import hashlib
import json
from pathlib import Path
import struct
import sys
import zlib

from prepare import BLOCKS, PROFILES
from esp import seed

PAGE = 4096
RESERVED = 1 << 18


def layout(key, profile=None):
    if profile is not None:
        from capacity_plan import disks

        if key not in PROFILES:
            raise ValueError("Unknown Data partition")
        x = disks(profile)[key]
        return dict(
            header=x.header - x.start,
            metadata_blocks=x.bitmap + 1,
            first_page=x.first - x.start,
            pages=x.pages,
        )
    pages = PROFILES[key][2] * (1 << 18)
    bitmap = (pages + PAGE * 8 - 1) // (PAGE * 8)
    first_page = BLOCKS - RESERVED - pages
    header = first_page - bitmap - 1
    if header <= 0:
        raise ValueError("Data window outside partition")
    return dict(
        header=header, metadata_blocks=1 + bitmap, first_page=first_page, pages=pages
    )


def check(key, metadata, identity, profile=None):
    plan = layout(key, profile)
    if len(metadata) != PAGE * plan["metadata_blocks"] or len(identity) != 32:
        raise ValueError("Wrong metadata or identity length")
    hdr = metadata[:PAGE]
    result = dict(key=key, **plan, metadata_sha256=hashlib.sha256(metadata).hexdigest())
    if not any(metadata):
        return dict(result, state="zero header and bitmap", present=0)
    magic, version, size, pages, seed_id, generation, crc = struct.unpack_from(
        "<8sIIQ32sII", hdr
    )
    if (magic, version, size) != (b"SHNGDATA", 1, 64) or zlib.crc32(hdr[:60]) != crc:
        raise ValueError(f"{key} metadata is nonempty with no valid v1 header")
    if pages != plan["pages"] or seed_id != identity:
        raise ValueError(f"{key} size or seed mismatch")
    bits = int.from_bytes(metadata[PAGE:], "little")
    if bits.bit_length() > pages:
        raise ValueError(f"{key} bitmap exceeds logical disk")
    return dict(
        result, state="matching header", generation=generation, present=bits.bit_count()
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--core", type=Path)
    parser.add_argument("--payloads", type=Path)
    parser.add_argument("--layout", action="store_true")
    parser.add_argument("--profile", choices=("ratio", "raw512", "mac512"))
    args = parser.parse_args()
    if args.layout:
        print(json.dumps({k: layout(k, args.profile) for k in PROFILES}))
        sys.exit(0)
    if not args.core or not args.payloads:
        parser.error("supply --core and --payloads")
    sys.path.insert(0, str(args.core / "drivers/DarwinBoot/Test"))
    import packed_ramdisk

    results = []
    for key in ("ipados", "macos"):
        source = args.payloads / key / "scratch-data.img"
        info = layout(key, args.profile)
        seed(key, source, data_gib=info["pages"] >> 18)
        logical, regions = packed_ramdisk.regions(source.read_bytes())
        identity = bytes.fromhex(packed_ramdisk.seed_identity(logical, regions))
        results.append(
            check(
                key,
                sys.stdin.buffer.read(info["metadata_blocks"] * PAGE),
                identity,
                args.profile,
            )
        )
    if sys.stdin.buffer.read(1):
        raise ValueError("Extra bytes after the two metadata windows")
    print(json.dumps(results, indent=2))
