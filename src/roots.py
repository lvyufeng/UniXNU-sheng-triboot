# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Verify sheng root windows against shipped policy digests and add missing block tables to a new regular file."""

import argparse
import hashlib
import struct
from pathlib import Path
from shutil import copyfileobj

BOARD = Path(__file__).resolve().parents[2] / "UniXNU-sheng"
POLICY = BOARD / "scripts/policies"
OS = {"ipados": "ipados-27.0.1-24A446", "macos": "macos-27.3-26C5035r"}
MIB = 1 << 20


def inspect(key, image, build=False):
    if not image.is_file():
        raise ValueError("Expected regular image")
    with image.open("rb") as f:
        header = f.read(4096)
    if len(header) != 4096 or hashlib.sha256(header[:4064]).digest() != header[4064:]:
        raise ValueError("Invalid manifest digest")
    magic, version, count, total = struct.unpack_from("<8sIIQ", header)
    names = ["OS", "SystemOS"] + (["App"] if key == "macos" else [])
    if (
        magic != b"SHNGROOT"
        or total != image.stat().st_size
        or total % MIB
        or version != (1 if build else 2)
        or count != len(names) * (1 if build else 2)
    ):
        raise ValueError("Incorrect root format or size")
    rows = {}
    for i in range(count):
        name, offset, size, block, flags, digest = struct.unpack_from(
            "<32sQQII32s", header, 24 + 128 * i
        )
        name = name.rstrip(b"\0").decode()
        if (
            name in rows
            or offset < MIB
            or offset % MIB
            or size <= 0
            or offset + size > total
            or any(offset < o + n and o < offset + size for o, n, _ in rows.values())
        ):
            raise ValueError("Invalid window geometry")
        if (block, flags) != ((512, 1) if name in names else (4096, 3)):
            raise ValueError("Invalid window attributes")
        rows[name] = (offset, size, digest)
    for name in names:
        pin = (POLICY / OS[key] / name / "manifest.header.bin").read_bytes()
        _, size, digest = rows[name]
        if (
            len(pin) != 544
            or digest != pin[56:88]
            or size != struct.unpack_from("<Q", pin, 24)[0]
        ):
            raise ValueError("Wrong OS policy for " + name)
        if not build and rows[name + ".vroot"][1:] != (
            ((size + 4095) // 4096) * 32,
            pin[88:120],
        ):
            raise ValueError("Wrong hash table for " + name)
    return header, rows


def verify(key, image, output=None):
    header, rows = inspect(key, image, output is not None)
    header = bytearray(header)
    with image.open("rb") as f:
        tables = {}
        for name, (offset, size, digest) in rows.items():
            f.seek(offset)
            datahash = hashlib.sha256()
            hashes = bytearray()
            while size:
                chunk = f.read(min(size, MIB))
                if not chunk:
                    raise ValueError("Short read")
                size -= len(chunk)
                datahash.update(chunk)
                if output:
                    for start in range(0, len(chunk), 4096):
                        hashes.extend(
                            hashlib.sha256(chunk[start : start + 4096]).digest()
                        )
            if datahash.digest() != digest:
                raise ValueError("Content mismatch: " + name)
            if output:
                pin = (POLICY / OS[key] / name / "manifest.header.bin").read_bytes()
                if hashlib.sha256(hashes).digest() != pin[88:120]:
                    raise ValueError("Policy mismatch: " + name)
                tables[name + ".vroot"] = hashes
            print(key, name, "verified", flush=True)
        if output:
            f.seek(0)
            with output.open("xb") as target:
                copyfileobj(f, target, 8 * MIB)
                cursor = target.tell()
                for i, (name, data) in enumerate(tables.items(), len(rows)):
                    target.seek(cursor)
                    target.write(data)
                    struct.pack_into(
                        "<32sQQII32s40x",
                        header,
                        24 + 128 * i,
                        name.encode(),
                        cursor,
                        len(data),
                        4096,
                        3,
                        hashlib.sha256(data).digest(),
                    )
                    cursor += (len(data) + MIB - 1) // MIB * MIB
                target.truncate(cursor)
                struct.pack_into("<IIQ", header, 8, 2, len(rows) + len(tables), cursor)
                header[4064:] = hashlib.sha256(header[:4064]).digest()
                target.seek(0)
                target.write(header)
            inspect(key, output)
    return header


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("profile", choices=OS)
    p.add_argument("image", type=Path)
    p.add_argument("--upgrade-v1-to", type=Path)
    a = p.parse_args()
    verify(a.profile, a.image, a.upgrade_v1_to)
