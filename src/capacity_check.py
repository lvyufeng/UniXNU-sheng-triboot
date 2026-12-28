# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Exercise the real UFS window selectors with before/after GPTs on a host."""

import argparse
from pathlib import Path
import struct
import subprocess
import tempfile
import zlib

from capacity_kit import IPAD, MAC
from capacity_plan import SECTOR, PROFILES, disks, require, read_gpt_lib, build
from roots import inspect

MAIN = """
int main(int argc,char** argv) {
 marker=std::stoul(argv[3]); userdata=std::stoull(argv[1]);
 assert(fread(header,1,4096,stdin)==4096 && fread(entries,1,4096,stdin)==4096 && fread(manifest,1,4096,stdin)==4096);
 RootLayout l{};const char *why="";
 if(!findRootLayout(&l,&why)){assert(reads<=2);puts("GPT");return 0;}
 assert(l.userdataFirst==userdata && l.userdataLast==std::stoull(argv[2]));
 if(l.manifestStatus){puts("invalid");return 0;}
 windows(l,std::stoull(argv[4])); puts("ok");
}
"""


def harness(src, fixture, tmp, tc):
    stub = (fixture / "tests/RootLayout.cpp").read_text().split("static void put32")[0]
    stub = stub.replace("../RootDiagnostics.h", str(src / "RootDiagnostics.h"))
    stub = stub.replace(
        '#include "../RootLayout.h"',
        'unsigned marker; bool PE_parse_boot_argn(const char*,void* p,unsigned){*(unsigned*)p=marker;return marker!=0;}\n#include "RootLayout.h"',
    )
    (tmp / "run.cpp").write_text(
        stub + Path(__file__).with_name("windows.cpp").read_text() + MAIN
    )
    (tmp / "RootLayout.h").write_bytes((src / "RootLayout.h").read_bytes())
    native = (src / "NativeUfs.cpp").read_text()
    with (tmp / "open.inc").open("w") as f:
        for what in ("store", "log"):
            i = native.index(f'extern "C" int native_ufs_{what}_open')
            f.write(native[i : native.index("\n}", i) + 2] + "\n")
    subprocess.run(
        [
            "clang++",
            "-std=c++17",
            "-fsanitize=address,undefined",
            "-I" + str(tc / "include"),
            "-L" + str(tc / "lib"),
            "-Wl,-rpath," + str(tc / "lib"),
            str(tmp / "run.cpp"),
            "-lcrypto",
            "-o",
            str(tmp / "run"),
        ],
        check=True,
    )


def mutate(head, n, offset, value):
    h = bytearray(head)
    start = 2 * SECTOR + (n - 1) * 128 + offset
    h[start : start + len(value)] = value
    struct.pack_into("<I", h, SECTOR + 88, zlib.crc32(h[8192:12288]))
    struct.pack_into("<I", h, SECTOR + 16, 0)
    struct.pack_into("<I", h, SECTOR + 16, zlib.crc32(h[SECTOR : SECTOR + 92]))
    return bytes(h)


def check(profile, plan, work, core, tc, ipados, macos):
    data = [(plan / ("before." + k)).read_bytes() for k in ("h", "t")]
    after = build(read_gpt_lib(core), *data, profile)
    require(
        after == tuple((plan / ("after." + k)).read_bytes() for k in ("h", "t")),
        "wrong output GPT",
    )
    d = disks(profile)
    head = after[0]
    ipad = inspect("ipados", ipados)[0]
    mac = inspect("macos", macos)[0]
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        for key, prefix, index, marker, manifest, wrong in (
            ("ipados", IPAD, 31, 27, ipad, mac),
            ("macos", MAC, 32, 73, mac, ipad),
        ):
            x = d[key]
            harness((work / prefix).resolve(), work / IPAD, tmp, tc)

            def test(header=head, m=manifest, expected="GPT", os_id=marker):
                result = (
                    subprocess.check_output(
                        [
                            tmp / "run",
                            str(x.start),
                            str(x.end - 1),
                            str(os_id),
                            str(x.pages),
                        ],
                        input=header[4096:12288] + m,
                    )
                    .decode()
                    .strip()
                )
                require(result == expected, f"{key} expected {expected}, got {result}")

            test(expected="ok")
            test(data[0])
            test(os_id=0)
            test(os_id=100 - marker)
            test(m=wrong, expected="invalid")
            test(m=manifest[:-1] + bytes([manifest[-1] ^ 1]), expected="invalid")
            test(mutate(head, index, 40, struct.pack("<Q", x.end - 2)))
            test(mutate(head, index, 32, struct.pack("<QQ", x.start - 1, x.end - 2)))
            # Free one block before the partition, so the equal-size shift
            # cannot fail just because two GPT records overlap.
            free = mutate(head, index - 1, 40, struct.pack("<Q", x.start - 2))
            test(mutate(free, index, 32, struct.pack("<QQ", x.start - 1, x.end - 2)))
            test(
                mutate(
                    head, index, 56, (key + "2").encode("utf-16-le").ljust(72, b"\0")
                )
            )
            test(mutate(head, 30, 56, key.encode("utf-16-le").ljust(72, b"\0")))
            test(head[:8192] + bytes([head[8192] ^ 1]) + head[8193:])
            print(
                "PASS",
                key,
                "12 GPT, marker, root and window tests. Header",
                x.header,
                "log",
                x.end - 8192,
            )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("profile", choices=PROFILES)
    for key in ("plan", "work", "core", "tc", "ipados", "macos"):
        p.add_argument(key, type=Path)
    check(**vars(p.parse_args()))
