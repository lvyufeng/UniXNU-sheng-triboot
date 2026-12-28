# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Offline ratio menu. Verify both normal entries against their built payloads."""

import argparse
from pathlib import Path
import hashlib
import json
import struct
import subprocess
import sys
import tempfile
import tomllib
from types import SimpleNamespace

from check_motion_adt import read_tree
from esp import LIMITS, check
from capacity_plan import disks, require
from ram_menu import (
    entry,
    sha,
    read_conf,
    roundtrip,
    verify_listing,
    MAX_BOOT,
    MAX_PACKED,
    FAT_MIB,
    PAYLOAD_HASHES,
)
from roots import BOARD, OS

M1 = "356ee1bde6761de68182ae95a2c5793f35f4ad46222cb646f11115bfa27f965e"
CONFIG = "b941bf20a1beb80265551ee400f7cc075f331268d0c001e0dbda3471db80fb39"
M6_CONFIG = "9e019cfed9cf707e233d2287957358e237b1ab8d8fa0484478213e0b1b7c13bc"
# Consumer page, Extended Keyboard Attributes, physical layout feature 8.
LAYOUT_FEATURE = bytes.fromhex(
    "05 0c 0a c0 02 a1 02 85 08 0a c3 02 15 00 25 06 75 08 95 01 b1 02 c0"
)
IMAGES = {
    "ipados": "dcc081b652cd22dd28639be12cbbcc9e7cadfa0f33f2c995eb025e2d8ef4962e",
    "macos": "f214f543856cbc4543ec6466ff3ad61f91d30a1a098549bed5e7a577fec33ad0",
}
P9_ADDON = "6e5a8984d0ce499654f4bdf76e43422308daa0fca18484da6b57cacb5c8bea70"
SAMPLERS = {
    "q2": "ea41fed1896f0ccd5ac972594cb00e1a1dbcbc79eb73c940f5e7cf87124b5cb8",
    "q3": "e21997c14ec74ab6a451ac5e525411429615938646af1078f1f876846889160a",
}


def sampler_tag(digest, default, *, use_p9, first_install):
    """Only accept a full ratio payload with its own matching runtime."""
    require(
        default == "ipados" and not use_p9 and not first_install,
        "samplers require a separate iPadOS RAM trial",
    )
    tags = [tag for tag, expected in SAMPLERS.items() if expected == digest]
    require(len(tags) == 1, "unknown sampler payload")
    return tags[0]


def p9_menu(text, addon):
    """Activate the existing p9 coordinate transform on a ratio RAM trial."""
    doc = tomllib.loads(text)
    require(
        doc["boot"]["default"] == "ipados" and doc["boot"]["timeout"] == 8,
        "graphics trial requires iPadOS RAM default",
    )
    ipad = entry(doc, "ipados")
    args = ipad["args"]
    tokens = args.split()
    require(
        addon == P9_ADDON
        and text.count(args) == 1
        and not any(t.startswith(("data-reset", "ufs-bench")) for t in tokens),
        "unexpected graphics trial",
    )
    for token in (
        "build-tag=r1",
        "srot=270",
        "data-persist=2",
        "sheng-os=27",
        "gpu-addon=1",
        "fb-bgra=1",
        "log-sys=1",
    ):
        name = token.split("=")[0]
        require(
            [t for t in tokens if t.split("=")[0] == name] == [token],
            "missing or duplicate " + name,
        )
    require(args.count("build-tag=r1") == 1, "ambiguous build tag")
    ipad["args"] = args.replace("build-tag=r1", "build-tag=p9")
    result = text.replace(args, ipad["args"])
    require(tomllib.loads(result) == doc, "unexpected menu edit")
    return result


def compare_tree(reference, candidate):
    a, b = read_tree(reference), read_tree(candidate)
    which = [n for n in a if "random-seed" in a[n]]
    require(len(which) == 1, "missing entropy")
    node = which[0]
    require(
        len(a[node]["random-seed"]) == len(b[node]["random-seed"]) == 256, "seed length"
    )
    a[node]["random-seed"] = b[node]["random-seed"]
    require(a == b, "changed ADT")


def extract(key, source, target, old, root, install=None, *, ipad_tag="r1"):
    volume = source / "payload/payload.img"
    meta = json.loads((source / "payload/payload.json").read_text())
    expected = install[0] if install else IMAGES[key]
    if ipad_tag != "r1":
        require(
            key == "ipados" and install is None and ipad_tag in SAMPLERS,
            "unexpected sampler",
        )
        expected = SAMPLERS[ipad_tag]
    require(
        sha(volume) == expected == meta["payload_sha256"]
        and volume.stat().st_size == meta["payload_bytes"],
        "unexpected payload",
    )
    require(
        sha(source / "kernel/kernel.macho") == meta["kernel_sha256"], "wrong kernel"
    )

    def read(name):
        return subprocess.check_output(["mtype", "-i", volume, "::/EFI/UniXNU/" + name])

    launch = entry(tomllib.loads(read("unixnu.toml").decode()), "xnu")
    args = launch["args"]
    require(
        launch["type"] == "xnu"
        and launch["path"] == "Payloads/kernel.macho"
        and launch["initrd"] == "Payloads/scratch-data.img"
        and args == meta["kernel_args"],
        "wrong entry",
    )
    require(
        not any(t.startswith(("data-reset", "ufs-bench")) for t in args.split()),
        "install or benchmark arguments",
    )
    target.mkdir(parents=True)
    for name in LIMITS:
        file = target / name
        file.write_bytes(read("Payloads/" + name))
        if name in PAYLOAD_HASHES:
            require(sha(file) == meta[PAYLOAD_HASHES[name]], "changed " + name)
        if name == "kernel.macho.vroot" or (
            key == "ipados" and name not in ("kernel.macho", "kernel.macho.adt")
        ):
            require(sha(file) == sha(old / name), "runtime mismatch " + name)
    check(key, target, root, data_gib=disks("ratio")[key].data_gib)
    if install:
        require(key == "macos", "local account only on macOS")
        seed = target / "scratch-data.img"
        require(
            sha(seed) == install[1] and b".skipbuddy" in seed.read_bytes(),
            "unexpected local Data template",
        )
    compare_tree(
        (old / "kernel.macho.adt").read_bytes(),
        (target / "kernel.macho.adt").read_bytes(),
    )
    return args


def existing_menu(text):
    """Remove first-install permission from a validated personal menu."""
    parsed = tomllib.loads(text)
    mac = entry(parsed, "macos")
    old, title = mac["args"], mac["title"]
    tokens = old.split()
    require(
        [t for t in tokens if t.startswith("mac-empty")] == ["mac-empty=1"]
        and [t for t in tokens if t.startswith("build-tag=")] == ["build-tag=m4"]
        and [t for t in tokens if t.startswith("data-persist=")] == ["data-persist=2"]
        and not any(t.startswith("data-reset") for t in tokens)
        and title == "macOS 27.3 (first use)"
        and text.count(old) == text.count(title) == 1,
        "invalid first-install menu",
    )
    tokens.remove("mac-empty=1")
    mac.update(args=" ".join(tokens), title="macOS 27.3")
    result = text.replace(old, mac["args"]).replace(title, mac["title"])
    require(tomllib.loads(result) == parsed, "unexpected reopen edit")
    return result


def keyboard_test_menu(text, kernel):
    """Keep the m6 reopen configuration and distinguish the layout trial in logs."""
    require(
        hashlib.sha256(text.encode()).hexdigest() == M6_CONFIG,
        "keyboard trial requires the unmodified m6 reopen menu",
    )
    require(kernel.count(LAYOUT_FEATURE) == 1, "unexpected keyboard layout descriptor")
    parsed = tomllib.loads(text)
    mac = entry(parsed, "macos")
    tokens = mac["args"].split()
    require(
        parsed["boot"]["default"] == "macos"
        and parsed["boot"]["timeout"] == 8
        and tokens.count("keyboard=1") == tokens.count("data-persist=2") == 1
        and tokens.count("build-tag=m4") == text.count("build-tag=m4") == 1
        and not any(
            t.startswith(("mac-empty", "data-reset", "autoreset", "ufs-bench"))
            for t in tokens
        ),
        "invalid keyboard trial settings",
    )
    mac["args"] = mac["args"].replace("build-tag=m4", "build-tag=m9")
    output = text.replace("build-tag=m4", "build-tag=m9")
    require(tomllib.loads(output) == parsed, "unexpected keyboard trial edit")
    return output


def return_test_menu(text, *, existing):
    """Bound a private macOS RAM test without changing the argument length."""
    parsed = tomllib.loads(text)
    mac = entry(parsed, "macos")
    old = mac["args"]
    title = mac["title"]
    tokens = old.split()
    expected = [
        "sheng-os=73",
        "log-reserve=1024",
        "data-persist=2",
        "build-tag=m4",
        "log=1",
        "log-sys=1",
        "uefi-watchdog=1",
        "fingerprint=1",
    ]
    fields = {v.split("=")[0] for v in expected}
    require(
        parsed["boot"]["default"] == "macos"
        and parsed["boot"]["timeout"] == 8
        and mac["type"] == "xnu"
        and mac["path"] == "Payloads/macos/kernel.macho"
        and mac["initrd"] == "Payloads/macos/scratch-data.img"
        and title == ("macOS 27.3" if existing else "macOS 27.3 (first use)")
        and [t for t in tokens if t.startswith("mac-empty")]
        == ([] if existing else ["mac-empty=1"])
        and sorted(t for t in tokens if t.split("=")[0] in fields) == sorted(expected)
        and not any(
            t.startswith(
                ("autoreset", "data-reset", "ufs-bench", "diag=", "diag-export")
            )
            for t in tokens
        )
        and "autoreset" not in text
        and len(old.encode()) < 1000
        and text.count(old) == text.count(title) == 1,
        "unexpected macOS return test settings",
    )
    # The board's fingerprint probe is optional. Both tokens use 13 bytes.
    tokens[tokens.index("fingerprint=1")] = "autoreset=180"
    mac.update(args=" ".join(tokens), title="macOS test (reboot in 3 min)")
    result = text.replace(old, mac["args"]).replace(title, mac["title"])
    require(
        len(old.encode()) == len(mac["args"].encode())
        and tomllib.loads(result) == parsed,
        "unexpected return test menu edit",
    )
    return result


def config(original, ipad, mac, default, *, mac_tag="m2", ipad_tag="r1"):
    require(hashlib.sha256(original.encode()).hexdigest() == CONFIG, "unknown menu")
    template = tomllib.loads(original)
    require(mac_tag in ("m2", "m4"), "unknown ratio kernel tag")
    require(
        ipad_tag == "r1" or (ipad_tag in SAMPLERS and default == "ipados"),
        "unexpected iPadOS trial",
    )
    for key, args in (
        ("ipados", ipad),
        ("macos", mac + f" build-tag={mac_tag} log-sys=1"),
    ):
        before = entry(template, key)["args"]
        old_tag, new_tag = ("h7", ipad_tag) if key == "ipados" else ("m1", mac_tag)
        require(
            sorted(
                before.replace("build-tag=" + old_tag, "build-tag=" + new_tag).split()
            )
            == sorted(args.split()),
            "unexpected args " + key,
        )
        require(
            len(args.encode()) < 1000 and original.count(before) == 1,
            "invalid argument string",
        )
        entry(template, key)["args"] = args
        original = original.replace(before, args)
    require(default in ("android", "ipados", "macos"), "invalid default")
    if default != "android":
        # Used for temporary single-shot trials only.
        template["boot"].update(default=default, timeout=8)
        original = original.replace(
            'default = "android"', f'default = "{default}"'
        ).replace("timeout = 60", "timeout = 8")
    require(tomllib.loads(original) == template, "unexpected menu edit")
    return original


def esp4k(stage, image, files):
    subprocess.run(
        [
            "mformat",
            "-C",
            "-F",
            "-S",
            "5",
            "-M",
            "4096",
            "-c",
            "1",
            "-T",
            "524288",
            "-v",
            "SHENGESP",
            "-N",
            "53484e47",
            "-i",
            image,
            "::",
        ],
        check=True,
    )
    subprocess.run(["mcopy", "-i", image, "-s", "-Q", stage / "EFI", "::/"], check=True)
    with image.open("rb") as f:
        boot = f.read(4096)
        f.seek(struct.unpack_from("<H", boot, 50)[0] * 4096)
        require(
            f.read(4096) == boot
            and struct.unpack_from("<HB", boot, 11) == (4096, 1)
            and boot[82:90] == b"FAT32   "
            and boot[510:512] == b"\x55\xaa"
            and image.stat().st_size
            == struct.unpack_from("<I", boot, 32)[0] * 4096
            == 2 << 30,
            "invalid ESP geometry",
        )
    verify_listing(
        subprocess.check_output(
            ["mdir", "-a", "-b", "-/", "-i", image, "::/"], text=True
        ).splitlines(),
        files,
    )
    for name, value in files.items():
        raw = subprocess.check_output(["mtype", "-i", image, "::/" + name])
        require(hashlib.sha256(raw).hexdigest() == value, "ESP readback " + name)
    return sha(image)


def build(
    core,
    work,
    trial,
    reference,
    p9,
    ipados,
    macos,
    out,
    default,
    install=None,
    existing=False,
    use_p9=False,
    sampler=None,
    macos_return_test=False,
    macos_keyboard_test=False,
):
    require(
        not macos_keyboard_test
        or (
            default == "macos"
            and existing
            and install is not None
            and not macos_return_test
            and not use_p9
            and sampler is None
        ),
        "keyboard test requires a dedicated macOS reopen trial",
    )
    require(
        not macos_return_test
        or (
            default == "macos"
            and install is not None
            and not use_p9
            and sampler is None
        ),
        "return test requires a dedicated local macOS RAM image",
    )
    require(
        not existing or install is not None, "reopen requires the pinned local seed"
    )
    require(not out.exists() and not out.is_symlink(), "new output directory required")
    ipad_tag = "r1"
    ipad_output = sampler if sampler is not None else trial / "ipad/out"
    ipad_source = ipad_output / "sheng" / OS["ipados"] / "sheng_ipados27"
    ipad_reference = p9
    if sampler is not None:
        ipad_tag = sampler_tag(
            sha(ipad_source / "payload/payload.img"),
            default,
            use_p9=use_p9,
            first_install=install is not None and not existing,
        )
        ipad_reference = p9.parent / ipad_tag
    sys.path.insert(0, str(core / "scripts"))
    from unixnu import bootimg, payload, ramdisk

    fw = work / "fw"
    fd = work / "install/ramonly/fw.fd"
    board = read_conf(BOARD / "board.toml")
    boot = board["bootimg"]
    boot["max_image_bytes"] = min(
        boot.get("max_image_bytes", MAX_BOOT),
        board["os_overrides"][OS["macos"]]["bootimg"]["max_image_bytes"],
    )
    require(
        boot["max_image_bytes"] == MAX_BOOT
        and boot["image"]["ramdisk_max_bytes"] == MAX_PACKED,
        "changed board limits",
    )
    dtb = work / "build-fw/sheng" / OS["ipados"] / "sheng_ipados27/tree" / boot["dtb"]
    require(sha(reference / "boot.img") == M1, "reference transport")
    known, _, _ = roundtrip(reference, fd, fw, ramdisk)
    with tempfile.TemporaryDirectory(dir=out.parent) as td:
        root = Path(td)
        stage = root / "stage"
        base = stage / "EFI/UniXNU"
        m1 = reference / "stage/EFI/UniXNU"
        i = extract(
            "ipados",
            ipad_source,
            base / "Payloads/ipados",
            ipad_reference / "stage/EFI/UniXNU/Payloads",
            ipados,
            ipad_tag=ipad_tag,
        )
        m = extract(
            "macos",
            trial / "mac/out/sheng" / OS["macos"] / "sheng_macos",
            base / "Payloads/macos",
            m1 / "Payloads/macos",
            macos,
            install,
        )
        menu = config(
            (m1 / "unixnu.toml").read_text(),
            i,
            m,
            default,
            mac_tag="m4" if install else "m2",
            ipad_tag=ipad_tag,
        )
        if existing:
            menu = existing_menu(menu)
        if macos_keyboard_test:
            menu = keyboard_test_menu(
                menu, (base / "Payloads/macos/kernel.macho").read_bytes()
            )
        if macos_return_test:
            menu = return_test_menu(menu, existing=existing)
        if use_p9:
            require(
                install is None or existing, "cannot mix first use and graphics test"
            )
            menu = p9_menu(menu, sha(base / "Payloads/ipados/kernel.macho.gpuaddon"))
        (base / "unixnu.toml").write_text(menu)
        image = root / "disk.img"
        payload.write_volume(stage, image, "SHENGESP", FAT_MIB)
        bootimg.build(
            SimpleNamespace(board=board, work=root),
            fw,
            fd,
            dtb,
            ramdisk=image,
            output=root / "boot.img",
        )
        got, files, packed = roundtrip(root, fd, fw, ramdisk)
        require(got == known and len(files) == 13, "unexpected transport")
        result = dict(
            default=default,
            files=files,
            packed=packed,
            boot_bytes=(root / "boot.img").stat().st_size,
            boot_sha256=sha(root / "boot.img"),
            profile="ratio",
            macos_create=not existing,
            hardware_tested=False,
        )
        if macos_return_test:
            result["macos_return_seconds"] = 180
        if macos_keyboard_test:
            result["macos_keyboard_trial"] = "m9"
        if use_p9:
            result["graphics_trial"] = "p9"
        if sampler is not None:
            result["graphics_trial"] = ipad_tag
        if default == "android":
            result["esp_sha256"] = esp4k(stage, root / "esp-fat32.img", files)
        (root / "menu.json").write_text(
            json.dumps(result, indent=2, sort_keys=True) + "\n"
        )
        require(not out.exists() and not out.is_symlink(), "target appeared")
        root.rename(out)
        print(
            "PASS 13 files, firmware, ADT, seeds, roots and transport",
            default,
            result["boot_bytes"],
            result["boot_sha256"],
            result.get("esp_sha256", ""),
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--macos-keyboard-test",
        action="store_true",
        help="Package the m9 keyboard layout trial with the m6 reopen settings",
    )
    parser.add_argument(
        "--macos-return-test",
        action="store_true",
        help="RAM trial only. Request a reboot to Fastboot after 180 seconds of macOS log time",
    )
    parser.add_argument(
        "--sampler",
        type=Path,
        help="Use a verified q2 or q3 ratio output for a RAM-only iPadOS trial",
    )
    parser.add_argument(
        "--use-p9",
        action="store_true",
        help="Enable the p9 display transform on a RAM-only iPadOS trial",
    )
    parser.add_argument(
        "--install", nargs=2, metavar=("MAC_PAYLOAD_SHA256", "NEW_SEED_SHA256")
    )
    parser.add_argument(
        "--existing",
        action="store_true",
        help="Use the same seed and disable Data creation",
    )
    for name in ("core", "work", "trial", "reference", "p9", "ipados", "macos", "out"):
        parser.add_argument(name, type=Path)
    parser.add_argument(
        "--default", choices=("android", "ipados", "macos"), default="android"
    )
    build(**vars(parser.parse_args()))
