"""Compare two staged UniXNU Apple trees with the iPadOS 27.0.1 OS profile."""

import argparse
from pathlib import Path
import struct


def read_tree(blob):
    """Read only the generated ADT format. Reject ambiguous keys or trailing data."""
    pos = 0
    result = {}

    def take(size):
        nonlocal pos
        if size > len(blob) - pos:
            raise ValueError("Truncated ADT")
        pos += size
        return blob[pos - size : pos]

    def walk(parent):
        if len(parent) > 48:
            raise ValueError("Unexpected tree depth")
        count, children = struct.unpack("<II", take(8))
        attrs = {}
        for _ in range(count):
            raw, length = struct.unpack("<32sI", take(36))
            key = raw.rstrip(b"\0").decode("ascii")
            if not key or key in attrs or "\0" in key:
                raise ValueError("Duplicate or invalid property")
            attrs[key] = take(length)
            if any(take(-length % 4)):
                raise ValueError("Unexpected property padding")
        name = attrs.get("name", b"")
        if not name.endswith(b"\0") or len(name) < 2 or b"\0" in name[:-1]:
            raise ValueError("Invalid node name")
        path = (*parent, name[:-1].decode("ascii"))
        if path in result:
            raise ValueError("Duplicate node")
        result[path] = attrs
        for _ in range(children):
            walk(path)

    walk(())
    if pos != len(blob):
        raise ValueError("Trailing bytes")
    return result


# Public product codes from 24A446 (J820) and the board's J120 LCD profile.
PROFILES = {
    "J820AP": bytes.fromhex("fcafc1ef9614d7ffe41106f7b7a33e9194429fdf"),
    "J120AP": bytes.fromhex("e9fefef6e6f9d12a5ba1a2551866cbbd749f0ec3"),
}


def check_change(before, after, model="J820AP"):
    original, trial = (read_tree(b) for b in (before, after))
    root = ("device-tree",)
    for tree in (original, trial):
        platform = tree.get(root, {})
        if (platform.get("model"), platform.get("target-type")) != (
            b"iPad17,3\0",
            b"J820\0",
        ):
            raise ValueError("Incorrect OS profile")
        if platform.get("compatible", b"").split(b"\0")[:2] != [
            b"J820AP",
            b"xiaomi,sheng",
        ]:
            raise ValueError("Wrong board")
        if len(tree.get((*root, "chosen"), {}).pop("random-seed", b"")) != 256:
            raise ValueError("Wrong seed size")

    if model not in PROFILES:
        raise ValueError("Unknown product code")
    product = trial.get((*root, "product"), {})
    if model == "J120AP" and product.get("model") != b"J120AP\0":
        raise ValueError("Incorrect display profile")
    if product.pop("product-id", None) != PROFILES[model]:
        raise ValueError("Firmware profile mismatch")
    if trial != original:
        raise ValueError("Unexpected extra ADT change")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("before", type=Path)
    parser.add_argument("after", type=Path)
    parser.add_argument("--product", choices=tuple(PROFILES), default="J820AP")
    args = parser.parse_args()
    check_change(args.before.read_bytes(), args.after.read_bytes(), args.product)
    print(f"PASS: sheng {args.product} product profile and 256-byte seed only")
