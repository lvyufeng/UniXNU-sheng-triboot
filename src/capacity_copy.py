# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Order sheng moves offline. Only the allocated iPadOS overlay pages are copied."""

from dataclasses import asdict, dataclass
import json
import argparse
from pathlib import Path
import re

from capacity_plan import (
    Disk,
    OLD,
    LOG,
    ROOT_BYTES,
    SECTOR,
    PROFILES,
    disks,
    digest,
    require,
)
from store_header import check


@dataclass(frozen=True)
class Move:
    kind: str
    key: str
    src: int
    dst: int
    blocks: int

    def intersects(self, start, count):
        return max(start, self.dst) < min(start + count, self.dst + self.blocks)


def runs(bitmap):
    # Expand one byte at a time, keeping zero spans out of the output.
    a = None
    for match in re.finditer(rb"[^\x00]+", bitmap):
        for j in range(match.start(), match.end()):
            mask = bitmap[j]
            for bit in range(8):
                pos = 8 * j + bit
                if mask & (1 << bit):
                    if a is None:
                        a = pos
                elif a is not None:
                    yield a, pos - a
                    a = None
        if a is not None:
            yield a, 8 * match.end() - a
            a = None


def validate(moves, d):
    for i, x in enumerate(moves):
        target = d[x.key]
        start, end = OLD[x.key]
        require(
            0 < x.blocks and start <= x.src < x.src + x.blocks <= end, "source range"
        )
        require(
            target.start <= x.dst < x.dst + x.blocks <= target.end, "destination range"
        )
        for y in moves[: i + 1]:
            require(not y.intersects(x.src, x.blocks), "source overwritten before read")
        for y in moves[:i]:
            require(not y.intersects(x.dst, x.blocks), "destination overlap")


def plan(profile, metadata, identity):
    d = disks(profile)
    ios = d["ipados"]
    old = Disk("ipados", *OLD["ipados"], 215)
    mac = d["macos"]
    info = check("ipados", metadata, identity)
    require(
        info["state"] == "matching header" and info["generation"] > 0,
        "missing active iPadOS store",
    )
    require(info["pages"] == ios.pages == old.pages, "incompatible Data disks")
    spans = list(runs(metadata[SECTOR:]))
    require(sum(k for _, k in spans) == info["present"], "page count mismatch")
    for n, c in spans:
        require(n + c <= ios.pages, "out of range bit")
    # The new macOS root overlaps the old iPadOS store. Publish iPadOS first.
    moves = [
        Move("root", "ipados", old.start, ios.start, ROOT_BYTES["ipados"] // SECTOR)
    ]
    moves.extend(
        Move("data", "ipados", old.first + n, ios.first + n, c) for n, c in spans
    )
    moves.extend(
        [
            Move("log", "ipados", old.end - LOG, ios.end - LOG, LOG),
            Move("metadata", "ipados", old.header, ios.header, 1 + ios.bitmap),
            Move(
                "root",
                "macos",
                OLD["macos"][0],
                mac.start,
                ROOT_BYTES["macos"] // SECTOR,
            ),
        ]
    )
    validate(moves, d)
    return {
        "profile": profile,
        "metadata_sha256": digest(metadata),
        "present": info["present"],
        "generation": info["generation"],
        "runs": len(spans),
        "moves": [asdict(m) for m in moves],
        "new_blank_mac_metadata": {"start": mac.header, "count": mac.bitmap + 1},
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("profile", choices=PROFILES)
    parser.add_argument("metadata", type=Path)
    parser.add_argument("identity", type=bytes.fromhex)
    args = parser.parse_args()
    print(
        json.dumps(
            plan(args.profile, args.metadata.read_bytes(), args.identity), indent=2
        )
    )
