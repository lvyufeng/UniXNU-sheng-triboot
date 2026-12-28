# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Exercise the sheng RAM firmware picker against actual staged configurations."""

import argparse
import subprocess
import tempfile
from pathlib import Path

from ram_menu import MAC_EMPTY_NAME, read_conf, require, sha

PINS = {
    "Menu.c": "55584eaae32fab3c25afe390c785310f7769512a17d5b84c7b7be43d3d50ec5b",
    "Config.c": "d51a532fb03c81cf003c151e8f32bddfa95b0b2b3de40b6252630991285adce7",
    "Main.c": "2ef56f687d207b09a8fe1d67699f16581cb87166af8897b56d613d6458ec6290",
    "Boot.c": "925d1fbcb2ce78a8cac5a080b91070c9555a47e85275a0e741ffd72915f81d00",
}


def check(config, binary):
    entries = config["entry"]
    keys = [e["id"] for e in entries]
    require(
        keys == ["android", "ipados", "macos", "reset", "shutdown"]
        and not config["kits"]["autoload"]
        and all("confirm" not in e for e in entries)
        and [e["type"] for e in entries] == ["action", "xnu", "xnu", "action", "action"]
        and [e.get("action") for e in entries]
        == ["reset", None, None, "reset", "shutdown"],
        "Unexpected picker configuration",
    )
    b = config["boot"]
    guarded = entries[2]["title"] == MAC_EMPTY_NAME
    require(
        guarded == ("mac-empty=1" in entries[2]["args"].split())
        and b["default"] in ("android", "ipados")
        and (not guarded or b == {"default": "android", "timeout": 60, "rotate": 120}),
        "Unexpected default or guard",
    )
    print(entries[2]["title"], "default", b["default"], b["timeout"], flush=True)
    subprocess.run(
        [
            binary,
            str(keys.index(b["default"])),
            str(b["timeout"]),
            str(b.get("rotate", 0)),
            str(int(guarded)),
        ],
        check=True,
    )


def main(lib, menus):
    for name, expected in PINS.items():
        require(sha(lib / name) == expected, f"Unexpected {name}")
    picker = (lib / "Menu.c").read_text().split("// The Tools submenu", 1)[0]
    require(
        "return Selected;" in picker and "UniXNUMenuRunTools" not in picker,
        "Picker boundary changed",
    )
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp)
        (out / "Internal.h").touch()
        (out / "Picker.inc").write_text(picker)
        binary = out / "test"
        subprocess.run(
            [
                "clang",
                "-std=c11",
                "-O2",
                "-fshort-wchar",
                "-Wall",
                "-Wextra",
                "-Werror",
                "-Wno-unused-parameter",
                "-Wno-unused-variable",
                "-fsanitize=address,undefined",
                "-I",
                out,
                Path(__file__).with_name("test_menu_keys.c"),
                "-o",
                binary,
            ],
            check=True,
        )
        for menu in menus:
            check(read_conf(menu / "stage/EFI/UniXNU/unixnu.toml"), binary)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("lib", type=Path)
    parser.add_argument("menus", type=Path, nargs="+")
    main(**vars(parser.parse_args()))
