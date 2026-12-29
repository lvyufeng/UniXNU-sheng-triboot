# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Build an offline m9 panel comparison or the associated driver trial."""

import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import tomllib
from types import SimpleNamespace

from check_motion_adt import read_tree
from check_keyboard_trial import MAC, MENU
from capacity_menu import LAYOUT_FEATURE
from ram_fastboot import check_image
from ram_menu import (
    FAT_MIB,
    MAX_BOOT,
    MAX_PACKED,
    entry,
    read_conf,
    require,
    roundtrip,
    sha,
)
from roots import BOARD, OS

FLAG = "partially-occluded-display"
ADT = MAC + ".adt"
PAYLOAD = "382f3c7ef45ea15a8130a852b274b70c49ce99b1f5213af4588651b70df3dccd"


LCD_PAYLOAD = "085a84229576c64b6631af874db86f9056c2a763f3c090aa1d2ec57d76198033"
PROFILE_PAYLOAD = "22a441bfa30d489277a5b202460193f599af533ba4107c035a126f1fae90f068"
PAYLOADS = {
    "mq": "f5c7b84e0506905a1444c0d192d2b67bc2b0c7887a5bbc548daf7155d62f29aa",
    "mn": "bc763d930e7c4cebcd0c6fc208fa2a2ef415cbc0d159af6a0b200718a17ab06f",
    "mp": "c3e269f9984fb530e5c872f0a1d17909f6ca5bf4396791510331543f10aea912",
    "mo": "bfe5510aeb51e22f06c4ac7e1d4d30ab997350deda067705af4f60570996a5e0",
    "mm": "10ec48e4954b3f2a7852ceb033ad6960bfe16db031bbd54d8257ae0aa0015f0c",
    "ml": "6518b26b25ee4c39e34e2ca831b853371cfafb58fc9ac4fd154df84215161784",
    "mk": "e726f61f70a95f5164e504d9c19ef519ca154ddabf9fc08c0c122307cb4ae855",
    "mj": "cfcef1b785bec21792871a8a0276bdd6b2bec7117a6df342fee6ee9df622c73d",
    "mi": "cfcef1b785bec21792871a8a0276bdd6b2bec7117a6df342fee6ee9df622c73d",
    "mh": "e79f3137742315eb6378424a7af5631f5363a5ddd5f179076d99054f29df58aa",
    "mg": "ccd703639d2ceb68a33d4eee0ccf1efac9aa1a8d7964c52c169e602100283c31",
    "mf": "d687ff45b4a0dd0939971cddbf6875e174c0fd063bdc2598b814eca709d1ed96",
    "ma": PAYLOAD,
    "mb": PAYLOAD,
    "mc": LCD_PAYLOAD,
    "md": PROFILE_PAYLOAD,
    "me": "a629d485daa8b8b07873ca115f2ae93d2158cd7c26223b61f6a36e416428b89c",
}
LCD_FLAGS = (
    FLAG,
    "has-round-cornered-mac-display",
    "oled-display",
    "supports-burnin-mitigation",
)


def check_panel(before, after, tag="ma"):
    expected, actual = read_tree(before), read_tree(after)
    product = ("device-tree", "product")
    chosen = ("device-tree", "chosen")
    require(tag in PAYLOADS, "invalid trial")
    for key in LCD_FLAGS if tag in ("mc", "md", "me", "mf", "mg", "mh", "mi", "mj", "mk", "ml", "mm", "mn", "mo", "mp", "mq") else (FLAG,):
        require(
            expected[product].pop(key, None) == (1).to_bytes(4, "little"),
            "missing m9 " + key,
        )
        if tag in ("mc", "md", "me", "mf", "mg", "mh", "mi", "mj", "mk", "ml", "mm", "mn", "mo", "mp", "mq"):
            expected[product][key] = bytes(4)
    if tag in ("ml", "mm", "mn", "mo", "mp", "mq"):
        for key in LCD_FLAGS[:2]:
            del expected[product][key]
    if tag in ("mf", "ml", "mm", "mn", "mo", "mp", "mq"):
        key = "artwork-device-subtype"
        require(
            expected[product].get(key) == (1986).to_bytes(4, "little"),
            "unexpected artwork subtype",
        )
        expected[product][key] = (0 if tag in ("ml", "mm", "mn", "mo", "mp", "mq") else 2032).to_bytes(4, "little")
    if tag in ("md", "mg", "mh", "mi", "mj", "mk", "ml", "mm", "mn", "mo", "mp", "mq"):
        root = ("device-tree",)
        old_name = "MacBook Pro (14-inch PROLED XDR Display)"
        for node, key, old_value, new_value in (
            (root, "model", "Mac17,11", "Mac16,10"),
            (product, "product-name", old_name, "Mac mini (M4, 2024)"),
            (product, "product-description", old_name, "Mac mini (M4, 2024)"),
            (product, "sub-product-type", "Mac17,11", "Mac16,10"),
            (product, "fdr-product-type", "Mac17,11", "Mac16,10"),
            (product, "unique-model", "K114cAP", "J773gAP"),
        ):
            require(
                expected[node].get(key) == old_value.encode() + bytes(1),
                "unexpected baseline " + key,
            )
            expected[node][key] = new_value.encode() + bytes(1)
    old, new = (tree[chosen].pop("random-seed") for tree in (expected, actual))
    require(len(old) == len(new) == 256 and old != new and any(new), "stale entropy")
    require(expected == actual, "unexpected tree change")


def menu_text(text, tag, args):
    doc = tomllib.loads(text)
    mac = entry(doc, "macos")
    require(
        tag in PAYLOADS
        and doc["boot"]["default"] == "macos"
        and doc["boot"]["timeout"] == 8
        and text.count("build-tag=m9") == 1
        and mac["args"] == args + " build-tag=m9 log-sys=1"
        and args.split().count("data-persist=2") == 1
        and not any(
            t.startswith(
                ("data-reset", "mac-empty", "ufs-bench", "autoreset", "build-tag")
            )
            for t in args.split()
        ),
        "expected normal m9 reopen menu",
    )
    mac["args"] = args + " build-tag=" + tag + " log-sys=1"
    result = text.replace("build-tag=m9", "build-tag=" + tag)
    if tag in ("md", "me", "mf", "mg", "mh", "mi", "mj", "mk", "ml", "mm", "mn", "mo", "mp", "mq"):
        require("keep-jobs" not in text, "duplicate job policy")
        mac["args"] += " keep-jobs=1"
        result = result.replace(
            f"build-tag={tag} log-sys=1", f"build-tag={tag} log-sys=1 keep-jobs=1"
        )
    if tag in ("mj", "mk", "ml", "mm", "mn", "mo", "mp", "mq"):
        # Use the mi kernel's real per-user state queries. Omit two optional
        # logging arguments to stay within the existing transport limit.
        before = mac["args"]
        tokens = before.split()
        for key in ("log=1", "log-sys=1", "aks-keybag=1"):
            require(tokens.count(key) == 1, "unexpected mi log or keybag profile")
        require(not any(t.partition("=")[0] == "aks-user-notfound" for t in tokens),
                "duplicate user state policy")
        tokens.remove("log=1")
        tokens.remove("log-sys=1")
        tokens.append("aks-user-notfound=0")
        mac["args"] = " ".join(tokens)
        result = result.replace(before, mac["args"], 1)
    require(len(mac["args"].encode()) <= 1000, "boot argument limit")
    require(tomllib.loads(result) == doc, "menu mismatch")
    return result


def build(core, work, baseline, release, out, tag):
    sys.path.insert(0, str(core / "scripts"))
    from unixnu import bootimg, payload, ramdisk

    require(not out.exists() and not out.is_symlink(), "new output directory required")
    check_image(baseline / "boot.img", "m9")
    disk = release / "payload.img"
    report = json.loads((release / "payload.json").read_text())
    require(
        sha(disk) == report["payload_sha256"] == PAYLOADS[tag],
        "unexpected driver payload",
    )
    fw, fd = work / "fw", work / "install/ramonly/fw.fd"
    fixed, original, _ = roundtrip(baseline, fd, fw, ramdisk)
    require(len(original) == 13, "file count")
    board = read_conf(BOARD / "board.toml")
    boot = board["bootimg"]
    boot["max_image_bytes"] = min(
        boot.get("max_image_bytes", MAX_BOOT),
        board["os_overrides"][OS["macos"]]["bootimg"]["max_image_bytes"],
    )
    require(
        boot["max_image_bytes"] == MAX_BOOT
        and boot["image"]["ramdisk_max_bytes"] == MAX_PACKED,
        "transport limits",
    )
    dtb = work / "build-fw/sheng" / OS["ipados"] / "sheng_ipados27/tree" / boot["dtb"]
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        root = Path(tmp)
        stage = root / "stage"
        shutil.copytree(baseline / "stage", stage)
        for path in (stage / MAC).parent.iterdir():
            data = subprocess.check_output(
                ["mtype", "-i", disk, "::/EFI/UniXNU/Payloads/" + path.name]
            )
            if path == stage / ADT:
                check_panel(path.read_bytes(), data, tag)
                path.write_bytes(data)
            elif path == stage / MAC:
                require(data.count(LAYOUT_FEATURE) == 1, "missing ANSI feature")
                if tag in ("md", "me", "mf", "mg", "mh", "mi", "mj", "mk", "ml", "mm", "mn", "mo", "mp", "mq"):
                    require(b"keep-jobs" + bytes(1) in data, "missing preserve policy")
                if tag in ("ml", "mm", "mn", "mo", "mp", "mq"):
                    require(b"ncmBringup\0" in data, "missing USB profile")
                if tag in ("mm", "mn", "mo", "mp", "mq"):
                    for symbol in (b"unixnu_wake_once", b"unixnu_resume_diag", b"unixnu_bag_health"):
                        require(symbol in data, "missing mm telemetry")
                if tag != "ma":
                    path.write_bytes(data)
            else:
                require(path.read_bytes() == data, "runtime mismatch: " + path.name)
        menu = stage / MENU
        menu.write_text(menu_text(menu.read_text(), tag, report["kernel_args"]))
        volume = root / "disk.img"
        payload.write_volume(stage, volume, "SHENGESP", FAT_MIB)
        bootimg.build(
            SimpleNamespace(board=board, work=root),
            fw,
            fd,
            dtb,
            ramdisk=volume,
            output=root / "boot.img",
        )
        actual, files, packed = roundtrip(root, fd, fw, ramdisk)
        expected = {MENU, ADT} if tag == "ma" else {MENU, ADT, MAC}
        require(
            fixed == actual
            and original.keys() == files.keys()
            and {k for k in files if files[k] != original[k]} == expected,
            "unexpected image delta",
        )
        digest = sha(root / "boot.img")
        size = (root / "boot.img").stat().st_size
        result = dict(
            profile="ratio",
            default="macos",
            macos_create=False,
            hardware_tested=False,
            files=files,
            boot_sha256=digest,
            boot_bytes=size,
            packed=packed,
            tag=tag,
        )
        (root / "menu.json").write_text(
            json.dumps(result, indent=2, sort_keys=True) + "\n"
        )
        root.rename(out)
        print(tag, size, digest, "PASS", sorted(expected))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("core", "work", "baseline", "release", "out"):
        parser.add_argument(name, type=Path)
    parser.add_argument("tag", choices=tuple(PAYLOADS))
    build(**vars(parser.parse_args()))
