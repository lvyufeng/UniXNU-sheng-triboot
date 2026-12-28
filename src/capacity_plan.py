# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Offline capacity plans for the 2026-12 sheng three-system GPT."""

from dataclasses import dataclass, asdict
import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import struct
import zlib

SECTOR = 4096
G = 1 << 18
TOTAL = 257745920
END = 257745664
FIRST = 3094592
LOG = 8192
ROOT_BYTES = {"ipados": 15753805824, "macos": 17603493888}
OLD = {
    "userdata": (FIRST, 123003648),
    "esp": (123003648, 123527936),
    "ipados": (123527936, 190636800),
    "macos": (190636800, END),
}
BASE = (
    "cb9989ee7ccc86fa013cb786f746cd0f016123bc27904ae07e1fb9d5435fea0e",
    "1c3ad386556c28ef58bb6f769f754557cbc97c228490e776563127b839fc0b7a",
)
# Blocks for iPadOS, macOS and the integral GiB of the macOS Data seed.
PROFILES = {
    "mac512": (237 * G + G // 4, 495 * G, 477),
    # Nearest 1 MiB boundaries with the old userdata section remainder.
    "ratio": (63531776, 127063296, 466),
    "raw512": (244 * G + G // 2, 477 * G, 459),
}


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def digest(data):
    return hashlib.sha256(data).hexdigest()


@dataclass(frozen=True)
class Disk:
    name: str
    start: int
    end: int  # exclusive
    data_gib: int = 0

    @property
    def blocks(self):
        return self.end - self.start

    @property
    def pages(self):
        return self.data_gib * G

    @property
    def bitmap(self):
        return (self.pages + 32767) // 32768

    @property
    def first(self):
        require(self.data_gib > 0, "not an overlay")
        return self.end - G - self.pages

    @property
    def header(self):
        return self.first - self.bitmap - 1

    @property
    def guard(self):
        return (self.header - self.start) * SECTOR - ROOT_BYTES[self.name]

    def plan(self):
        result = {**asdict(self), "blocks": self.blocks, "bytes": self.blocks * SECTOR}
        if self.data_gib:
            result.update(
                header=self.header,
                metadata_blocks=1 + self.bitmap,
                first_page=self.first,
                pages=self.pages,
                data_bytes=self.pages * SECTOR,
                guard_bytes=self.guard,
                log=self.end - LOG,
            )
        return result


def disks(profile):
    ib, mb, mg = PROFILES[profile]
    m = END - mb
    i = m - ib
    e = i - 2 * G
    d = {
        "userdata": Disk("userdata", FIRST, e),
        "esp": Disk("esp", e, i),
        "ipados": Disk("ipados", i, m, 215),
        "macos": Disk("macos", m, END, mg),
    }
    require(
        e > FIRST and (OLD["userdata"][1] - e) % 512 == 0,
        "F2FS shrink must preserve the final partial section",
    )
    require(all(x.end % 256 == 0 for x in d.values()), "unaligned boundary")
    for x in (d["macos"], d["ipados"]):
        require(
            x.guard >= 1024 * SECTOR and x.first + x.pages == x.end - G,
            "root, data or diagnostic overlap",
        )
        require(x.end - LOG > x.first + x.pages, "invalid log reserve")
    # The new iPadOS data is copied from the old overlay before reuse of any
    # block in the old store. Root payloads have separate verified sources.
    require(
        d["ipados"].end <= Disk("ipados", *OLD["ipados"], 215).header,
        "move overlaps old iPadOS store",
    )
    return d


def verify_geometry(g, windows):
    require(len(g.entries) == 32, "wrong partition count")
    for idx, (name, (first, stop)) in enumerate(windows.items(), 29):
        r = g.entries[idx - 1]
        require(
            (r["name"], r["index"], r["start"], r["end"] + 1)
            == (name, idx, first, stop),
            "wrong " + name + " range",
        )
    require(len({r["name"] for r in g.entries}) == 32, "duplicate name")


def build(gpt, primary, secondary, profile):
    require((digest(primary), digest(secondary)) == BASE, "not the checked GPT pair")
    prev = gpt.GPT(primary, secondary, SECTOR, TOTAL)
    verify_geometry(prev, OLD)
    require(prev.h["count"] == 32 and len(prev.table) == 4096, "unexpected GPT format")
    d = disks(profile)
    table = bytearray(prev.table)
    for idx, x in enumerate(d.values(), 28):
        struct.pack_into("<QQ", table, 128 * idx + 32, x.start, x.end - 1)
    # Verify every copy and preserve every unused byte, ID, name and flag.
    pair = []
    for original, table_offset, header_offset in (
        (primary, 8192, 4096),
        (secondary, 0, len(secondary) - 4096),
    ):
        blob = bytearray(original)
        require(
            blob[table_offset : table_offset + len(table)] == prev.table,
            "table placement",
        )
        blob[table_offset : table_offset + len(table)] = table
        struct.pack_into("<I", blob, header_offset + 88, zlib.crc32(table))
        struct.pack_into("<I", blob, header_offset + 16, 0)
        sz = struct.unpack_from("<I", blob, header_offset + 12)[0]
        require(sz == 92, "unsupported header size")
        struct.pack_into(
            "<I",
            blob,
            header_offset + 16,
            zlib.crc32(blob[header_offset : header_offset + sz]),
        )
        allowed = {header_offset + pos + i for pos in (16, 88) for i in range(4)}
        allowed.update(
            table_offset + 128 * j + 32 + i for j in range(28, 32) for i in range(16)
        )
        require(
            all(a == b or i in allowed for i, (a, b) in enumerate(zip(original, blob))),
            "non-geometry byte changed",
        )
        pair.append(bytes(blob))
    new = gpt.GPT(*pair, SECTOR, TOTAL)
    verify_geometry(new, {n: (x.start, x.end) for n, x in d.items()})
    require(prev.entries[:28] == new.entries[:28], "fixed partitions changed")
    for a, b in zip(prev.entries[28:], new.entries[28:]):
        require(
            dict(a, start=b["start"], end=b["end"]) == b, "partition identity changed"
        )
    return tuple(pair)


def read_gpt_lib(core):
    path = core / "scripts" / "dual_sys" / "gpt.py"
    spec = importlib.util.spec_from_file_location("sheng_gpt", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def generate(profile, core, source, out):
    data = [(source / ("before." + x)).read_bytes() for x in ("h", "t")]
    pair = build(read_gpt_lib(core), *data, profile)
    out.mkdir(mode=0o700)
    report = dict(
        profile=profile,
        lba_bytes=SECTOR,
        total=TOTAL,
        partitions={n: x.plan() for n, x in disks(profile).items()},
    )
    with (out / "SHA256SUMS").open("x") as sums:
        for name, blob in zip(
            ("before.h", "before.t", "after.h", "after.t"), (*data, *pair)
        ):
            with (out / name).open("xb") as f:
                f.write(blob)
            print(digest(blob), name, sep="  ", file=sums)
    (out / "layout.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("profile", choices=PROFILES)
    for arg in ("core", "source", "out"):
        parser.add_argument(arg, type=Path)
    generate(**vars(parser.parse_args()))
