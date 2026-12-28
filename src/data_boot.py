# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Match one sheng v5 boot log to two checked Data metadata reports."""

import argparse
import hashlib
import json
from pathlib import Path
import re
import struct

from store_header import layout, PAGE

LOG = struct.Struct("<8sIIQQ8I6I32s")
LOCATIONS = {
    "ipados": (123527936, 190628608, b"h7"),
    "macos": (190636800, 257737472, b"m1"),
}
PROFILES = {
    "m2": "macos",
    "m4": "macos",
    "m9": "macos",
    "ma": "macos",
    "mb": "macos",
    "mh": "macos",
    "mg": "macos",
    "mf": "macos",
    "me": "macos",
    "md": "macos",
    "mc": "macos",
    "r1": "ipados",
    "h7": "ipados",
    "h8": "ipados",
    "h9": "ipados",
    "j0": "ipados",
    "q3": "ipados",
    "q2": "ipados",
    "q1": "ipados",
    "p9": "ipados",
    "p8": "ipados",
    "p6": "ipados",
    "p5": "ipados",
    "p4": "ipados",
    "p3": "ipados",
    "p2": "ipados",
    "p1": "ipados",
    "n9": "ipados",
    "n8": "ipados",
    "n7": "ipados",
    "n6": "ipados",
    "n5": "ipados",
    "n4": "ipados",
    "n3": "ipados",
    "n2": "ipados",
    "n1": "ipados",
    "l9": "ipados",
    "l8": "ipados",
    "l7": "ipados",
    "l6": "ipados",
    "l5": "ipados",
    "l4": "ipados",
    "l3": "ipados",
    "l2": "ipados",
    "l1": "ipados",
    "k9": "ipados",
    "k8": "ipados",
    "k7": "ipados",
    "k6": "ipados",
    "k5": "ipados",
    "k4": "ipados",
    "k3": "ipados",
    "k2": "ipados",
    "k1": "ipados",
    "j9": "ipados",
    "j8": "ipados",
    "j7": "ipados",
    "j6": "ipados",
    "j2": "ipados",
    "j1": "ipados",
    "m1": "macos",
}
STATS = re.compile(
    rb"^D st=(\d+) hdr=(\d+) gpt=([a-f0-9]+)/([a-f0-9]+) lba=([0-9a-f]+) "
    rb"pres=(\d+) ld=(\d+) wr=(\d+) cm=(\d+) er=(\d+) pages=(\d+)$",
    re.M,
)


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


RATIO_TAGS = {"m2", "m4", "m9", "ma", "mb", "mh", "mg", "mf", "me", "md", "mc", "r1"}
GRAPHICS_TAGS = {"p9", "q2", "q3"}


def metadata(records, profile=None):
    require(isinstance(records, list) and len(records) == 2, "Expected two windows")
    data = {}
    for item in records:
        k = item["key"]
        require(k in LOCATIONS and k not in data, "Wrong or duplicate partition")
        plan = layout(k, profile)
        require(all(item[n] == v for n, v in plan.items()), "Unexpected geometry")
        digest = item["metadata_sha256"]
        require(re.fullmatch("[a-f0-9]{64}", digest), "Invalid metadata hash")
        if item["state"] == "zero header and bitmap":
            require(
                item["present"] == 0
                and "generation" not in item
                and hashlib.sha256(bytes(plan["metadata_blocks"] * PAGE)).hexdigest()
                == digest,
                "Metadata was not blank",
            )
        else:
            require(
                item["state"] == "matching header"
                and item["generation"] >= 1
                and 0 <= item["present"] <= plan["pages"],
                "Invalid initialized volume",
            )
        data[k] = item
    return data


def audit(log, before, after, target, fresh=False, expected_tag=None, *, ratio=False):
    first, start, tag = LOCATIONS[target]
    if expected_tag is not None:
        require(PROFILES.get(expected_tag) == target, "Tag does not match target")
        require(
            expected_tag not in ("m9", "ma", "mb", "mh", "mg", "mf", "me", "md", "mc")
            or not fresh,
            f"{expected_tag} requires an existing macOS volume",
        )
        tag = expected_tag.encode("ascii")
    other = "ipados" if target == "macos" else "macos"
    require(
        not ratio or expected_tag in RATIO_TAGS | GRAPHICS_TAGS,
        "Unsupported tag for ratio profile",
    )
    profile = "ratio" if ratio or expected_tag in RATIO_TAGS else None
    if profile:
        from capacity_plan import LOG as LOG_BLOCKS, disks

        disk = disks(profile)[target]
        first, start = disk.start, disk.end - LOG_BLOCKS
    a, b = metadata(before, profile), metadata(after, profile)
    require(not fresh or target == "macos", "Only macOS creation is supported")
    require(a[other] == b[other], "Other partition metadata changed")
    a, b = a[target], b[target]
    require(
        ("generation" not in a) == fresh
        and b.get("generation") == a.get("generation", 1)
        and b["present"] >= a["present"],
        "Unexpected generation or page loss",
    )
    require(len(log) == 8192 * PAGE, "Expected the last 32 MiB")
    fields = LOG.unpack_from(log)
    require(
        fields[0:3] == (b"SHLOG001", 5, 168)
        and fields[4:8] == (start, 8192, 1, 32)
        and fields[9:12] == (33, 16, 509)
        and fields[15:18] == (0, 0, 0)
        and fields[-1].split(b"\0")[0] == tag,
        "Wrong log, tag, write error or partition check",
    )
    n = fields[12]
    require(n, "No snapshots")
    position = PAGE * (33 + ((n - 1) % 509) * 16)
    last = log[position : position + 16 * PAGE].split(b"\0")[0]
    line = re.fullmatch(rb"#slot (\d+) t=(\d+)s tag=(\S+)", last.split(b"\n")[0])
    require(line and int(line[1]) == n - 1 and line[3] == tag, "Wrong final snapshot")
    rows = STATS.findall(last)
    require(len(rows) == 1, "No unique Data counters")
    state, hdr, g0, g1, lba, present, _, writes, _, errors, pages = rows[0]
    require(
        int(state) == (3 if fresh else 2)
        and int(hdr) == 0
        and (int(g0, 16), int(g1, 16), int(errors)) == (0, 0, 0)
        and int(lba, 16) == first + b["header"]
        and int(pages) == b["pages"],
        "Store state, GPT, errors or window does not match",
    )
    require(
        a["present"] <= int(present) <= b["present"]
        and int(writes) > 0
        and int(present) > 0,
        "Missing writes or inconsistent allocation counts",
    )
    return dict(
        target=target,
        tag=tag.decode(),
        fresh=fresh,
        generation=b["generation"],
        snapshot_pages=int(present),
        bitmap_pages=b["present"],
        writes=int(writes),
        other_metadata_unchanged=True,
        snapshots=n,
        log_sha256=hashlib.sha256(log).hexdigest(),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("log", "before", "after"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--target", choices=LOCATIONS, required=True)
    parser.add_argument(
        "--tag", choices=PROFILES, help="Defaults to h7 on iPadOS and m1 on macOS"
    )
    parser.add_argument("--fresh", action="store_true")
    parser.add_argument(
        "--ratio",
        action="store_true",
        help="Check a reused graphics tag against the new 2:1:1 geometry",
    )
    args = parser.parse_args()
    require(
        args.log.is_file() and args.log.stat().st_size == PAGE * 8192,
        "Invalid log file",
    )
    print(
        json.dumps(
            audit(
                args.log.read_bytes(),
                json.loads(args.before.read_text()),
                json.loads(args.after.read_text()),
                args.target,
                args.fresh,
                args.tag,
                ratio=args.ratio,
            ),
            indent=2,
        )
    )
