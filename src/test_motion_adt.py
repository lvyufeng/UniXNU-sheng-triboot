"""Check the sheng product-code comparison without device firmware."""

import struct
import unittest

from check_motion_adt import PROFILES, check_change, read_tree


def node(name, properties=(), children=()):
    buf = bytearray(struct.pack("<II", 1 + len(properties), len(children)))
    for key, value in [("name", name.encode() + b"\0"), *properties]:
        buf.extend(struct.pack("<32sI", key.encode(), len(value)))
        buf.extend(value)
        buf.extend(bytes(-len(value) % 4))
    return bytes(buf) + b"".join(children)


def tree(code=None, *, lcd=b"J120AP\0", seed=bytes(256), extra=(), model=b"iPad17,3\0"):
    product = [("model", lcd)]
    if code is not None:
        product.append(("product-id", code))
    props = [
        ("model", model),
        ("target-type", b"J820\0"),
        ("compatible", b"J820AP\0xiaomi,sheng\0"),
        *extra,
    ]
    return node(
        "device-tree",
        props,
        [node("chosen", [("random-seed", seed)]), node("product", product)],
    )


class MotionTree(unittest.TestCase):
    def test_profiles(self):
        for name, code in PROFILES.items():
            with self.subTest(name=name):
                check_change(tree(), tree(code, seed=bytes(range(256))), name)

    def test_reject_wrong_profile_or_extra_changes(self):
        code = PROFILES["J120AP"]
        for case, after in {
            "missing": tree(),
            "truncated code": tree(code[:-1]),
            "different firmware code": tree(PROFILES["J820AP"]),
            "wrong board": tree(code).replace(b"xiaomi,sheng", b"xiaomi,other"),
            "changed OS": tree(code, model=b"iPad17,4\0"),
            "seed length": tree(code, seed=bytes(255)),
            "missing seed": tree(code).replace(b"random-seed", b"random-data"),
            "unrelated property": tree(code, extra=[("extra", b"other")]),
            "display change": tree(code, lcd=b"J820AP\0"),
            "truncated ADT": tree(code)[:-1],
            "trailing bytes": tree(code) + b"\0",
            "repeated property": tree(code, extra=[("model", b"unrelated")]),
        }.items():
            with self.subTest(case=case), self.assertRaises(ValueError):
                check_change(tree(), after, "J120AP")

    def test_require_lcd_model_even_when_unchanged(self):
        with self.assertRaises(ValueError):
            check_change(
                tree(lcd=b"J820AP\0"),
                tree(PROFILES["J120AP"], lcd=b"J820AP\0"),
                "J120AP",
            )

    def test_reject_ambiguous_format(self):
        for blob in [
            node("root", children=[node("a"), node("a")]),
            node("root", [("key\0other", b"value")]),
            node("root")[:-1] + b"1",
            node("a\0b"),
            struct.pack("<II", 0xFFFFFFFF, 0),
        ]:
            with self.subTest(size=len(blob)), self.assertRaises(ValueError):
                read_tree(blob)


if __name__ == "__main__":
    unittest.main()
