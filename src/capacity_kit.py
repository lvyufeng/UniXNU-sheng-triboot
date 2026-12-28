# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Bind the two private trial source trees to one checked GPT and APFS seed."""

import argparse
import importlib.util
from pathlib import Path
import struct

from capacity_plan import PROFILES, digest, disks, require
from mac_seed_home import KEYBOARD_OPTION, verify_home
from prepare_mac_data import MAC_SEED

IPAD = "ipad/src/board/drivers/ShengUfs/"
MAC = "mac/ShengUfs/"
RAM = "mac/RamBlock/"
BOARD = "mac/board/board.toml"
PINS = {
    IPAD
    + "RootLayout.h": "bbb8c48767f2f62a668dfdf018e4d6ea740f8a25d6fac81f0759ef3c5ed96991",
    IPAD
    + "NativeUfs.cpp": "15f3e835e853bec66453c230dc9f3c2fa9663fac2d5ee6b68c4fe337291c9350",
    MAC
    + "RootLayout.h": "385a0be4b808e986367effb2a0dcbd529d33f43896483cac91f3d23f309e818d",
    MAC
    + "NativeUfs.cpp": "cc3a49587660d8928749de79a3490ff564484b4cb5a00952fe68bcbc8a44188b",
    RAM
    + "ShengMacData.h": "375ff754ed9e64f3d9dde6d12ab430ed859ed58fae3151f866e5746b88e21716",
    RAM
    + "ShengMacSeed.h": "307b9c3a23befbf12b9f7f559cec8333b650b5b3b04a944aa3192bfcdd4a657b",
    RAM
    + "NativeRamBlock.cpp": "7be565c9be14fe73fb038e635882a97d1821d6b93cc55067cb45128cbf5ee7b0",
    RAM
    + "PersistOverlay.h": "090b8e97cfc056619ab8621d8f4b5e7e20025753d29f958a42a4cdaf0b832b2d",
    BOARD: "a125ab31e03cfbc44aee0d5e87c29e3cb62d2b7d67ac5d9efe3cd684ae413b0c",
}


def checked_seed(
    core,
    original,
    grown,
    sha256,
    disk,
    *,
    new_install=False,
    verify_user=None,
    verify_sheng_keyboard=False,
):
    require(
        verify_user is None or new_install, "home check requires a new installation"
    )
    require(
        not verify_sheng_keyboard or verify_user is not None,
        "keyboard check requires --new-install and --verify-user",
    )
    spec = importlib.util.spec_from_file_location(
        "packed_ramdisk", core / "drivers/DarwinBoot/Test/packed_ramdisk.py"
    )
    codec = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(codec)
    uid = None
    volume = None
    for path, expected, gib in (
        (original, MAC_SEED, 210),
        (grown, sha256, disk.data_gib),
    ):
        require(path.is_file() and path.stat().st_size <= 256 << 20, "seed size")
        blob = path.read_bytes()
        require(digest(blob) == expected, "packed seed digest mismatch")
        n, regions = codec.regions(blob)
        require(n == gib << 30 and regions and regions[0][0] == 0, "seed geometry")
        b = regions[0][1]
        require(
            len(b) >= 4096
            and struct.unpack_from("<4sIQ", b, 32) == (b"NXSB", 4096, n // 4096),
            "APFS container geometry",
        )
        current = bytes(b[72:88])
        ids = {
            bytes(data[at + 240 : at + 256])
            for _, data in regions
            for at in range(0, len(data), 4096)
            if data[at + 32 : at + 36] == b"APSB"
        }
        require(len(ids) == 1, "expected one APFS volume")
        found = ids.pop()
        require(any(found) and volume in (None, found), "changed Data volume UUID")
        volume = found
        require(any(current), "missing container identity")
        if uid is not None:
            if new_install:
                require(current != uid, "new installation needs its own container")
                require(
                    b".skipbuddy" in blob and b".AppleSetupDone" in blob,
                    "missing first-install home or setup marker",
                )
                if verify_user is not None:
                    verify_home(
                        grown.parent,
                        n,
                        regions,
                        verify_user,
                        verify_sheng_keyboard=verify_sheng_keyboard,
                    )
                    print("PASS read-only APFS home, setup markers and owners")
                    if verify_sheng_keyboard:
                        print("PASS Xiaomi Keyboard ANSI preset and file ownership")
            else:
                require(current == uid, "changed container identity")
        uid = current
    identity = bytes.fromhex(codec.seed_identity(n, regions))
    require(len(identity) == 32, "seed identity length")
    return identity


def change(source, key, before, after):
    require(source[key].count(before) == 1, "unexpected context in " + key)
    source[key] = source[key].replace(before, after)


def bind(
    profile,
    work,
    core,
    original,
    grown,
    sha256,
    new_install=False,
    verify_user=None,
    verify_sheng_keyboard=False,
):
    d = disks(profile)
    m = d["macos"]
    identity = checked_seed(
        core,
        original,
        grown,
        sha256,
        m,
        new_install=new_install,
        verify_user=verify_user,
        verify_sheng_keyboard=verify_sheng_keyboard,
    )
    require(
        not work.is_symlink() and work.name == profile, "expected isolated profile tree"
    )
    work = work.resolve(strict=True)
    paths = {}
    for key in (*PINS, RAM + "README.md"):
        f = work / key
        require(
            f.resolve(strict=True) == f and f.is_file() and f.stat().st_nlink == 1,
            "not a private file " + key,
        )
        if key in PINS:
            require(digest(f.read_bytes()) == PINS[key], "changed source " + key)
        paths[key] = f
    source = {key: f.read_text() for key, f in paths.items()}
    test = "mac/test_capacity_data.cpp"
    paths[test] = work / test
    require(
        not paths[test].exists() and not paths[test].is_symlink(), "test output exists"
    )
    source[test] = Path(__file__).with_name("test_mac_data.cpp").read_text()
    for prefix, x, old in ((MAC, m, 55051921), (IPAD, d["ipados"], 56362681)):
        change(
            source,
            prefix + "RootLayout.h",
            "layout->userdataLast - layout->userdataFirst + 1 != 67108864ULL",
            f"layout->userdataFirst != {x.start}ULL || layout->userdataLast != {x.end - 1}ULL ||\n"
            f"      layout->userdataLast - layout->userdataFirst + 1 != {x.blocks}ULL",
        )
        change(
            source,
            prefix + "NativeUfs.cpp",
            f"blocks != {old}ULL",
            f"blocks != {x.pages + x.bitmap + 1}ULL",
        )
    header = RAM + "ShengMacData.h"
    for key in (header, RAM + "README.md", RAM + "NativeRamBlock.cpp", test):
        change(source, key, "210 GiB", f"{m.data_gib} GiB")
    change(source, test, "== 55051921)", f"== {m.pages + m.bitmap + 1})")
    change(source, header, "202431599;", f"{m.header};")
    change(source, header, "210ULL << 18", f"{m.data_gib}ULL << 18")
    change(source, header, "1680;", f"{m.bitmap};")
    change(
        source, header, "190636800ULL + (256ULL << 18)", f"{m.start}ULL + {m.blocks}ULL"
    )
    values = ", ".join(f"0x{x:02x}" for x in identity)
    source[RAM + "ShengMacSeed.h"] = (
        "#pragma once\nstatic constexpr uint8_t kShengMacSeed[32] = {" + values + "};\n"
    )
    change(
        source,
        BOARD,
        "# The persistent Data store sits below the 1 GiB log reserve at the end of userdata and must clear the root image\n"
        "# (16.4 GiB with OS, SystemOS, App and their .vroot tables). 215 GiB overlapped it by 36 MiB; 210 GiB leaves 5 GiB.\n"
        '"data_gib" = 210',
        "# The dedicated macos partition holds the root, Data and a final 1 GiB diagnostic reserve.\n"
        f'"data_gib" = {m.data_gib}',
    )
    for k, p in paths.items():
        if k == test:
            with p.open("x") as f:
                f.write(source[k])
        elif p.read_text() != source[k]:
            p.write_text(source[k])
    print(
        "PASS input digests, absolute extents, APFS geometry and identity",
        profile,
        identity.hex(),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("profile", choices=PROFILES)
    for name in ("work", "core", "original", "grown"):
        parser.add_argument(name, type=Path)
    parser.add_argument("sha256")
    parser.add_argument("--new-install", action="store_true")
    parser.add_argument(
        "--verify-user",
        metavar="SHORT_NAME",
        help="Check the exact home and file owners read-only on the build Mac",
    )
    parser.add_argument(
        "--verify-sheng-keyboard",
        action="store_true",
        help=f"Check the ANSI cover preset from {KEYBOARD_OPTION} with --new-install --verify-user",
    )
    try:
        bind(**vars(parser.parse_args()))
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
