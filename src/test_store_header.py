# SPDX-License-Identifier: BSD-2-Clause-Patent
import struct
import unittest
import zlib

from store_header import PAGE, check, layout


class Metadata(unittest.TestCase):
    def test_windows(self):
        for key, start, length, data in (
            ("ipados", 10484039, 1721, 10485760),
            ("macos", 11794799, 1681, 11796480),
        ):
            plan = layout(key)
            self.assertEqual(
                (start, length, data),
                (plan["header"], plan["metadata_blocks"], plan["first_page"]),
            )
            self.assertEqual(start + length, data)
            self.assertEqual(data + plan["pages"], 255 << 18)

    def test_v1(self):
        for key in ("ipados", "macos"):
            info = layout(key)
            data = bytearray(PAGE * info["metadata_blocks"])
            identity = b"i" * 32
            self.assertEqual(check(key, data, identity)["present"], 0)
            with self.assertRaises(ValueError):
                check(key, data[:-PAGE], identity)
            data[-1] = 128
            with self.assertRaises(ValueError):
                check(key, data, identity)
            struct.pack_into(
                "<8sIIQ32sI", data, 0, b"SHNGDATA", 1, 64, info["pages"], identity, 7
            )
            struct.pack_into("<I", data, 60, zlib.crc32(data[:60]))
            data[PAGE] = 3
            result = check(key, data, identity)
            self.assertEqual((result["present"], result["generation"]), (3, 7))
            with self.assertRaises(ValueError):
                check(key, data, b"x" * 32)
            data[56] ^= 1
            with self.assertRaises(ValueError):
                check(key, data, identity)


if __name__ == "__main__":
    unittest.main()
