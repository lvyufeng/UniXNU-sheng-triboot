# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Compare a decoded, temporary sheng menu to the first USB-tested dual menu."""

import argparse
import json
import sys
from pathlib import Path

from ram_menu import (
    BOARD,
    ESP_REPORT,
    FAT_MIB,
    IPAD_BOOT,
    IPAD_BUILDS,
    LIMITS,
    MAC_EMPTY_VOLUME,
    MAC_LOG_ARGS,
    MAC_VOLUME,
    entry,
    mac_tree,
    menu,
    read_conf,
    require,
    roundtrip,
    sha,
    verify_menu,
)

ORIGINAL = "a57a345d633bd138d80a323a370c7e8189097413f339feb58cef48586a192efc"
CONFIG = "EFI/UniXNU/unixnu.toml"
BASE = "EFI/UniXNU/Payloads/"


def paths(key, names=LIMITS):
    return {BASE + key + "/" + name for name in names}


def compare_files(a, b, changed_ipad, changed_mac, changed_default):
    expected = paths("ipados") | paths("macos") | {CONFIG}
    require(a.keys() == b.keys() == expected, "Unexpected payload set")
    allowed = set()
    if changed_ipad:
        allowed |= paths("ipados", ["kernel.macho", "kernel.macho.adt"])
    if changed_mac:
        allowed |= paths(
            "macos",
            [
                "kernel.macho",
                "kernel.macho.adt",
                "kernel.macho.gpuaddon",
                "kernel.macho.trustcache",
            ],
        )
    if changed_default or changed_mac or changed_ipad:
        allowed.add(CONFIG)
    require({k for k in a if a[k] != b[k]} == allowed, "Unexpected file differences")
    return sorted(allowed)


def inspect(folder, work, ramdisk):
    report = json.loads((folder / "menu.json").read_text())
    image = folder / "boot.img"
    volume = folder / "disk.img"
    tag = IPAD_BUILDS.get(report["ipad_boot"])
    require(
        tag
        and tag == report.get("ipad_tag", "gt")
        and report.get("macos_release_payload") in (None, MAC_VOLUME, MAC_EMPTY_VOLUME)
        and report.get("macos_first_use", False)
        is (report.get("macos_release_payload") == MAC_EMPTY_VOLUME)
        and report["temporary_only"] is True
        and report["esp_report"] == ESP_REPORT
        and sha(image) == report["boot_sha256"]
        and image.stat().st_size == report["boot_bytes"]
        and sha(volume) == report["fat_sha256"]
        and volume.stat().st_size == FAT_MIB << 20,
        "Unexpected menu report",
    )
    fixed, files, packed = roundtrip(
        folder, work / "install/ramonly/fw.fd", work / "fw", ramdisk
    )
    require(
        report["files"] == files and report["packed_bytes"] == packed,
        "Embedded volume mismatch",
    )
    return report, fixed


def check(core, work, original, candidate, ipad, expected):
    sys.path.insert(0, str(core / "scripts"))
    from unixnu import ramdisk

    require(sha(original / "boot.img") == ORIGINAL, "Unexpected reference menu")
    require(sha(candidate / "boot.img") == expected, "Unexpected candidate menu")
    old, fixed = inspect(original, work, ramdisk)
    new, current = inspect(candidate, work, ramdisk)
    require(
        fixed == current
        and old["ipad_boot"] == IPAD_BOOT
        and old["default"] == "ipados"
        and not old.get("macos_release_payload"),
        "Reference or firmware changed",
    )
    require(sha(ipad / "boot.img") == new["ipad_boot"], "Wrong single iPadOS image")
    standalone, single, _ = roundtrip(
        ipad, work / "install/ramonly/fw.fd", work / "fw", ramdisk
    )
    require(standalone == fixed, "Single firmware or DTB differs")
    for name in LIMITS:
        require(
            single[BASE + name] == new["files"][BASE + "ipados/" + name],
            "iPadOS files do not match the selected image",
        )
    updated = new.get("macos_release_payload") is not None
    delta = compare_files(
        old["files"],
        new["files"],
        new["ipad_boot"] != IPAD_BOOT,
        updated,
        old["default"] != new["default"],
    )
    if updated:
        mac_tree(
            *[
                (folder / "stage" / BASE / "macos/kernel.macho.adt").read_bytes()
                for folder in (original, candidate)
            ]
        )
    config = candidate / "stage" / CONFIG
    args = entry(read_conf(config), "macos")["args"] if updated else None
    if new.get("macos_first_use"):
        require(args and args.endswith(MAC_LOG_ARGS), "Missing first-use log profile")
        args = args.removesuffix(MAC_LOG_ARGS)
    verify_menu(
        config.read_text(),
        menu(read_conf(BOARD / "board.toml")),
        entry(read_conf(ipad / "stage" / CONFIG), "xnu")["args"],
        new["default"],
        IPAD_BUILDS[new["ipad_boot"]],
        args,
        new.get("macos_first_use", False),
    )
    print("PASS fixed firmware, DTB, 13 FAT files, two Data seeds, menu arguments")
    print("PASS", new["default"], IPAD_BUILDS[new["ipad_boot"]], expected)
    print("Changed", *delta, sep="\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("core", "work", "original", "candidate", "ipad"):
        parser.add_argument(key, type=Path)
    parser.add_argument("expected", help="Known SHA-256 of this specific RAM image")
    check(**vars(parser.parse_args()))
