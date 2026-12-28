# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Generate isolated sheng source overlays. Never access a block device."""

import argparse
import hashlib
import json
import shutil
import struct
from pathlib import Path

import tomllib

from roots import BOARD, verify

LIB = Path("package/UniXNUPkg/Library/UniXNULib")
PROFILES = {"ipados": ("iPadOS 27.0.1", 27, 215), "macos": ("macOS 27.3", 73, 210)}
BLOCKS = 256 << 18


def edit(text, old, new):
    if text.count(old) != 1:
        raise ValueError(f"Expected exactly one source match for {old!r}")
    return text.replace(old, new)


def emit(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x") as f:
        f.write(text)


def profile_args(key, args):
    # The pinned 24A446 IOAudio2 constructor points into IOAVFamily on this iPad.
    if key != "ipados":
        return list(args)
    if [x for x in args if x.partition("=")[0] == "audio"] != ["audio=12"]:
        raise ValueError("Review iPadOS audio bindings for the new profile")
    return ["audio=0" if x == "audio=12" else x for x in args]


def menu(board):
    result = [
        "version = 1",
        "[boot]",
        "timeout = 12",
        'default = "android"',
        "[ui]",
        'theme = "oc-like"',
        "[kits]",
        "autoload = false",
        "[[entry]]",
        'id = "android"',
        'type = "action"',
        'action = "android"',
        'title = "HyperOS"',
    ]
    for key, (title, marker, gib) in PROFILES.items():
        spec = (
            board if key == "ipados" else board["os_overrides"]["macos-27.3-26C5035r"]
        )
        payload = spec["payload"]
        if payload["runtime"]["data_gib"] != gib:
            raise ValueError("Data geometry changed")
        args = profile_args(key, payload["kernel_args"])
        if any(
            x.split("=")[0] in ("sheng-os", "log-reserve", "ufs-bench") for x in args
        ):
            raise ValueError("Conflicting storage policy")
        line = " ".join([*args, f"sheng-os={marker}", "log-reserve=1024"])
        if len(line.encode()) >= 1000:
            raise ValueError("Boot arguments too long")
        result += [
            "[[entry]]",
            f'id = "{key}"',
            f'title = "{title}"',
            'type = "xnu"',
            f'path = "Payloads/{key}/kernel.macho"',
            f'initrd = "Payloads/{key}/scratch-data.img"',
            "args = " + json.dumps(line),
        ]
    for action, title in [("reset", "Restart"), ("shutdown", "Power off")]:
        result += [
            "[[entry]]",
            f'id = "{action}"',
            f'title = "{title}"',
            'type = "action"',
            f'action = "{action}"',
        ]
    return "\n".join(result) + "\n"


PKG = Path("Platforms/Xiaomi/shengPkg")


def esp_driver(uefi, selector, out):
    name = "ShengUfsBlockIoDxe"
    target = out / "uefi" / PKG
    for suffix, pin in [
        (".c", "74f12be6a8cf709fa9331b7e2b1c8131e7bc75b5d33ed3a3321169622478f16d"),
        (".inf", "3a1c1f8d092d401b87d46d6fdf50cb2430c3254ac82b1473e9cbbcdbec79f4cb"),
    ]:
        f = selector.parent / "drivers" / name / (name + suffix)
        if hashlib.sha256(f.read_bytes()).hexdigest() != pin:
            raise ValueError("Unexpected UFS firmware revision")
        emit(target / "Drivers" / name / f.name, f.read_text())
    # The firmware reads GCC before UFSHCI, before it can load the ESP.
    mmap = Path("Library/MemoryMapLib/MemoryMapLib.c")
    table = (uefi / PKG / mmap).read_bytes()
    if (
        hashlib.sha256(table).hexdigest()
        != "9bcab54a47cb95b964c59e0920853c2545de13fc1c8deedd5a0fb19355aee1fd"
    ):
        raise ValueError("Review sheng MMIO ranges against the changed firmware map")
    text = table.decode()
    for anchor, label, base, size in [
        ("IPC_ROUTER_TOP", "UFS GCC", 0x00177000, 0x1000),
        ("CRYPTO0 CRYPTO", "UFS HC", 0x01D84000, 0x3000),
    ]:
        token = '  {"' + anchor + '",'
        row = (
            '  {"%s", 0x%08X, 0x%08X, AddDev, MMAP_IO, UNCACHEABLE, MmIO, NS_DEVICE},\n'
            % (label, base, size)
        )
        text = edit(text, token, row + token)
    emit(target / mmap, text)
    for file, prefix in [("sheng.dsc", "  "), ("Include/DXE.inc", "  INF ")]:
        raw = (uefi / PKG / file).read_text()
        anchor = prefix + "UniXNUPkg/Driver/UniXNURamDiskDxe/UniXNURamDiskDxe.inf"
        insert = (
            anchor
            + "\n!if $(SHENG_VENDOR_HW) == 0\n"
            + prefix
            + f"shengPkg/Drivers/{name}/{name}.inf\n!endif"
        )
        emit(target / file, edit(raw, anchor, insert))


def firmware(core, selector, out):
    # mccding/UniXNU-xiaomipad6spro 242116d15b6a59a606b51a2c4f05ef2c7b4d0ddd
    for file, expected in [
        (
            "selector.c",
            "ee2b02a91df43db46db301928c77e8cdba16901551abfbc63687fc14a7872193",
        ),
        (
            "bootflag.h",
            "7c68bed66e90259abf8e39d0a0381b888fbf67de616eb4364832588b9a3464b9",
        ),
    ]:
        if hashlib.sha256((selector / file).read_bytes()).hexdigest() != expected:
            raise ValueError("Unknown selector revision")
    lib = out / "core" / LIB
    src = (selector / "selector.c").read_text()
    io = src[src.index("typedef unsigned char u8;") : src.index("/* ---- entry")]
    io += src[src.index("/* ---- MMIO") : src.index("/* ---- keys")]
    # The selector is LP64, but CLANGPDB uses LLP64 for AArch64 UEFI.
    io = edit(io, "typedef unsigned long u64;", "typedef UINT64 u64;")
    emit(lib / "ShengSpmi.h", "// SPDX-License-Identifier: BSD-2-Clause-Patent\n" + io)
    for name in ("bootflag.h", "NOTICE.md"):
        emit(lib / name, (selector / name).read_text())
    emit(lib / "ShengAndroid.h", Path(__file__).with_name("ShengAndroid.h").read_text())
    for name, old, new in [
        (
            "Internal.h",
            "  UniXNUActionTools\n} UNIXNU_ACTION;",
            "  UniXNUActionTools,\n  UniXNUActionAndroid\n} UNIXNU_ACTION;",
        ),
        (
            "Config.c",
            'if (AsciiStrCmp (Action, "reset") == 0) {',
            'if (AsciiStrCmp (Action, "android") == 0) {\n      Entry->Action = UniXNUActionAndroid;\n    } else if (AsciiStrCmp (Action, "reset") == 0) {',
        ),
        (
            "Boot.c",
            "    case UniXNUActionReset:",
            """    case UniXNUActionAndroid:
      if (!ShengRequestAndroid ()) return EFI_DEVICE_ERROR;
      gRT->ResetSystem (EfiResetCold, EFI_SUCCESS, 0, NULL);
      return EFI_DEVICE_ERROR;
    case UniXNUActionReset:""",
        ),
    ]:
        text = edit((core / LIB / name).read_text(), old, new)
        if name == "Boot.c":
            text = edit(
                text,
                '#include "Internal.h"',
                '#include "Internal.h"\n#include "bootflag.h"\n#include "ShengSpmi.h"\n#include "ShengAndroid.h"',
            )
        emit(lib / name, text)


def storage(key, manifest, out):
    _, marker, gib = PROFILES[key]
    if (
        len(manifest) != 4096
        or manifest[:8] != b"SHNGROOT"
        or hashlib.sha256(manifest[:-32]).digest() != manifest[-32:]
    ):
        raise ValueError("Invalid root manifest")
    pages = gib << 18
    window = 1 + (pages + 32767) // 32768 + pages
    size = struct.unpack_from("<Q", manifest, 16)[0]
    if not size or size % 4096 or size // 4096 + 1024 + window + (1 << 18) > BLOCKS:
        raise ValueError("Root overlaps Data")
    src = BOARD / "drivers/ShengUfs"
    target = out / key / "drivers/ShengUfs"
    layout = (src / "RootLayout.h").read_text()
    layout = edit(
        layout,
        'static const char wanted[] = "userdata";',
        f'static const char wanted[] = "{key}";',
    )
    pin = ", ".join(map(str, manifest[-32:]))
    anchor = "  gRootDiagnostic.first = layout->userdataFirst;"
    layout = edit(
        layout,
        anchor,
        f"""  uint32_t selected = 0;
  if (!PE_parse_boot_argn ("sheng-os", &selected, sizeof (selected)) || selected != {marker} ||
      layout->userdataLast - layout->userdataFirst + 1 != {BLOCKS}ULL) {{
    *why = "wrong boot profile or partition size";
    return false;
  }}
"""
        + anchor,
    )
    anchor = "if (memcmp (digest, gScratch + 4064, 32) == 0)"
    layout = edit(
        layout,
        anchor,
        f"""static const uint8_t expected[32] = {{ {pin} }};
      if (memcmp (digest, expected, 32) == 0 && memcmp (digest, gScratch + 4064, 32) == 0)""",
    )
    for f in src.iterdir():
        if f.is_file() and f.name not in (".git", "RootLayout.h", "NativeUfs.cpp"):
            target.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(f, target / f.name)
    emit(target / "RootLayout.h", layout)
    native = (src / "NativeUfs.cpp").read_text()
    native = edit(
        native,
        "if (!blocks || reserve >= partition || blocks > partition - reserve)",
        f"if (blocks != {window}ULL || reserve != 262144 || reserve >= partition || blocks > partition - reserve)",
    )
    native = edit(
        native,
        "if (reserveBlocks () < kLogReserveBlocks + kExportBlocks)",
        "if (reserveBlocks () != 262144 || partition <= reserveBlocks () || reserveBlocks () < kLogReserveBlocks + kExportBlocks)",
    )
    if key == "ipados":
        if (marker, gib) != (27, 215):
            raise ValueError("Review Data publication for the new iPadOS layout")
        # Keep the original root worker and volume checks. Start after Data
        # acquires a BSD name, or continue on the bounded timeout.
        hook = "static void publishThread (void *, wait_result_t)\n{\n"
        native = edit(
            native, hook,
            '#include "ShengDataOrder.h"\n\n' + hook + "  shengDataOrder::beforeRoots ();\n",
        )
        emit(target / "ShengDataOrder.h", Path(__file__).with_name("ShengDataOrder.h").read_text())
    emit(target / "NativeUfs.cpp", native)
    bench = (BOARD / "package/SourceStorage.cpp").read_text()
    emit(out / key / "package/SourceStorage.cpp", bench.replace("userdata", key))


def prepare(core, selector, out, roots):
    if roots["ipados"] == roots["macos"]:
        raise ValueError("Two distinct root manifests required")
    out.mkdir(parents=True, exist_ok=False)
    for key in PROFILES:
        storage(key, roots[key], out)
    firmware(core, selector, out)
    esp_driver(core.resolve().parent / "uefi-sheng", selector, out)
    emit(
        out / "EFI/UniXNU/unixnu.toml",
        menu(tomllib.loads((BOARD / "board.toml").read_text())),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("core", "selector", "out", *PROFILES):
        parser.add_argument("--" + arg, type=Path, required=True)
    args = parser.parse_args()
    roots = {key: verify(key, getattr(args, key)) for key in PROFILES}
    prepare(args.core, args.selector, args.out, roots)
