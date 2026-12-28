# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Build and verify an offline, temporary sheng boot menu with two embedded payloads."""

import argparse
import hashlib
import json
import shutil
import struct
import subprocess
import sys
import tempfile
import tomllib
import zlib
from collections import Counter
from pathlib import Path
from types import SimpleNamespace

from check_data_order import check_build, check_sources
from check_motion_adt import read_tree
from esp import LIMITS, check
from prepare import BOARD, PROFILES, edit, menu
from roots import OS

# Independent pins for the iPadOS transports and the archived ESP.
IPAD_BOOT = "f359664793c1224f39b860fb6b1502c45fc6cb75e67f473f2ed4ed7cd83b561f"
IPAD_BUILDS = {
    IPAD_BOOT: "gt",
    "fc75645a2a2622062ed4de8330422dfd01d9717943311c018b5d3bbd6fcebf61": "h7",
}
ESP_REPORT = "6c62855175a882cc2b683b4f5f0614d52cd40d5b603cacf03b222c4fe5f718ad"
# Local 26C5035r payload built with sheng v1.0.0 / UniXNU 24d4779e and the
# dedicated macos UFS overlay. The upstream single-system image is not a substitute.
MAC_VOLUME = "04bf969ad1ae1a6cae2ca2c48f74b367fb88ddbae8719dd937ef0c2a79e1a359"
MAC_REPORT = "f947da9dcd96c2d21d016e4fe482771e7c9a9464174869ccf7e2f2fa992b50c6"
MAC_ARGS = "72a9b1958970c6788e1de9c00ff22af6f55f86d834fa5bb4fccf056dbc8182c8"
MAC_EMPTY_VOLUME = "c3a02e9699c961687de969497cb6b16455f038688fc3611c019872b767e770e4"
MAC_EMPTY_REPORT = "13bb91fffa91415ef11a27d23c0a808ef8e0a3811ce0813b03e8efaeead3a540"
MAC_EMPTY_ARGS = "017111d9070b3b19e2395e1ae7501a4da43192c0b013ea2ece3f254e2d33b8b6"
MAC_EMPTY_NAME = "macOS 27.3 (first use)"
MAC_LOG_ARGS = " build-tag=m1 log-sys=1"
FAT_MIB = 352
SHIM = 336
MAX_PACKED = 199229440
MAX_BOOT = 202375168
PAYLOAD_HASHES = {
    "kernel.macho": "payload_kernel_sha256",
    "kernel.macho.adt": "adt_sha256",
    "kernel.macho.gpuaddon": "gpu_addon_sha256",
    "kernel.macho.trustcache": "trust_cache_sha256",
    "scratch-data.img": "data_ramdisk_sha256",
}


def require(condition, what):
    if not condition:
        raise ValueError(what)


def sha(path):
    require(path.is_file(), "Expected regular file")
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def read_conf(path):
    return tomllib.loads(path.read_text())


def check_data_driver(single, tree, work, tag):
    # The original gt trial gates publication on its own label. Any later
    # build must carry the profile-based policy in both driver objects.
    if tag == "gt":
        return
    trial = single / "src/board/drivers/ShengUfs"
    header = trial / "ShengDataOrder.h"
    original = work / "overlay-final/ipados/drivers/ShengUfs"
    require(header.is_file(), "Missing profile-based Data policy")
    code = check_sources(original, trial)
    require(
        "build-tag" not in code and "215ULL << 30" in code,
        "Data publication depends on the build label or the wrong disk",
    )
    check_build(tree, trial)


def entry(conf, name):
    matches = [e for e in conf["entry"] if e["id"] == name]
    require(len(matches) == 1, f"Expected one {name} entry")
    return matches[0]


def mac_tree(original, candidate):
    """Keep the device identity, volume matching and DarwinBoot layout intact."""
    a, b = map(read_tree, (original, candidate))
    key = "darwinboot-memory-outside-kept"
    chosen = [p for p in a if p[-1] == "chosen" and key in a[p]]
    require(len(chosen) == 1 and chosen[0] in b, "Missing reservation table")
    before, after = a[chosen[0]], b[chosen[0]]
    require(
        before[key] == struct.pack("<QQ", 0xD0000000, 0x11000)
        and after.get(key) == struct.pack("<QQ", 0xD0000000, 0x70000),
        "Unexpected DMA reservation",
    )
    require(
        "random-seed" in before
        and len(before["random-seed"]) == len(after.get("random-seed", b"")) > 0,
        "Unexpected seed layout",
    )
    before[key] = after[key]
    before["random-seed"] = after["random-seed"]
    require(a == b, "Unexpected macOS device tree change")


def mac_flags(old, new, mac_empty=False):
    if mac_empty:
        require(
            hashlib.sha256(new.encode()).hexdigest() == MAC_EMPTY_ARGS
            and new.split().count("mac-empty=1") == 1,
            "Unexpected first-use arguments",
        )
        new = edit(new, " mac-empty=1", "")
    require(
        hashlib.sha256(new.encode()).hexdigest() == MAC_ARGS
        and not any(x.startswith("mac-empty") for x in new.split())
        and len(new.encode()) < 1000
        and not Counter(old.split()) - Counter(new.split())
        and len(new.split()) == len(old.split()) + 3
        and len(new.split()) == len({arg.partition("=")[0] for arg in new.split()}),
        "Unexpected release arguments",
    )


def unpack_macos(source, old, target, mac_empty=False):
    """Extract only the six runtime files and normal boot args. Never copy install."""
    image, report = source / "payload.img", source / "payload.json"
    volume_id, report_id = (
        (MAC_EMPTY_VOLUME, MAC_EMPTY_REPORT) if mac_empty else (MAC_VOLUME, MAC_REPORT)
    )
    require(sha(image) == volume_id and sha(report) == report_id, "Unknown macOS build")
    meta = json.loads(report.read_text())
    require(meta["payload_sha256"] == volume_id, "Stale macOS report")
    require(
        sha(source.parent / "kernel/kernel.macho") == meta["kernel_sha256"]
        and image.stat().st_size == meta["payload_bytes"],
        "Missing or mismatched release kernel",
    )

    def read(name):
        return subprocess.check_output(["mtype", "-i", image, "::/EFI/UniXNU/" + name])

    item = entry(tomllib.loads(read("unixnu.toml").decode()), "xnu")
    require(
        item["type"] == "xnu"
        and item["path"] == "Payloads/kernel.macho"
        and item["initrd"] == "Payloads/scratch-data.img"
        and item["args"] == meta["kernel_args"],
        "Nonstandard macOS entry",
    )
    target.mkdir(parents=True, exist_ok=False)
    for name in LIMITS:
        out = target / name
        out.write_bytes(read("Payloads/" + name))
        if name in PAYLOAD_HASHES:
            require(
                sha(out) == meta[PAYLOAD_HASHES[name]], f"Changed release file {name}"
            )
    for name in ("scratch-data.img", "kernel.macho.vroot"):
        require(sha(target / name) == sha(old / name), f"Changed macOS {name}")
    mac_tree(*[(p / "kernel.macho.adt").read_bytes() for p in (old, target)])
    return item["args"]


def verify_menu(
    result, canonical, ipad_args, default, ipad_tag="gt", mac_args=None, mac_empty=False
):
    expected = tomllib.loads(canonical)
    require(default in ("android", "ipados"), "Unexpected automatic boot target")
    expected["boot"].update(default=default, timeout=15 if default == "ipados" else 60)
    entry(expected, "android").update(action="reset", title="HyperOS (restart)")
    entry(expected, "ipados")["args"] = ipad_args
    require(ipad_tag in IPAD_BUILDS.values(), "Unsupported iPadOS tag")
    if mac_empty:
        require(
            default == "android" and mac_args is not None and ipad_tag == "h7",
            "First-use menu requires h7, a pinned macOS build and HyperOS timeout",
        )
        entry(expected, "macos")["title"] = MAC_EMPTY_NAME
        # An absent physical input protocol otherwise enables 2 s rotation.
        # The picker returns its current highlight on a firmware wait error.
        expected["boot"]["rotate"] = 120
    if mac_args is not None:
        mac_flags(entry(expected, "macos")["args"], mac_args, mac_empty)
        entry(expected, "macos")["args"] = mac_args + (
            MAC_LOG_ARGS if mac_empty else ""
        )
    require(tomllib.loads(result) == expected, "Unexpected menu change")
    for key, (_, marker, _) in PROFILES.items():
        item = entry(expected, key)
        args = item["args"]
        require(
            item["path"] == f"Payloads/{key}/kernel.macho"
            and item["initrd"] == f"Payloads/{key}/scratch-data.img",
            "Mixed payloads",
        )
        require(len(args.encode()) < 1000, "Boot arguments too long")
        require(
            [x for x in args.split() if x.startswith("mac-empty")]
            == (["mac-empty=1"] if key == "macos" and mac_empty else []),
            "Unexpected Data creation request",
        )
        flags = {"data-persist": "2", "log-reserve": "1024", "sheng-os": str(marker)}
        if key == "ipados":
            flags.update(
                {"srot": "270", "build-tag": ipad_tag, "audio": "0", "log-sys": "1"}
            )
        for name, value in flags.items():
            require(
                [v for v in args.split() if v.split("=")[0] == name]
                == [f"{name}={value}"],
                f"Unexpected {key} {name}",
            )
        require(
            not any(v.startswith(("data-reset", "ufs-bench")) for v in args.split()),
            "Destructive or benchmark option",
        )


def configuration(
    canonical,
    archived,
    ipad_args,
    default,
    ipad_tag="gt",
    mac_args=None,
    mac_empty=False,
):
    # The ESP uses the earlier board audio setting.
    require(edit(archived, "audio=12", "audio=0") == canonical, "Archived menu changed")
    previous = entry(tomllib.loads(canonical), "ipados")["args"]
    text = edit(canonical, 'action = "android"', 'action = "reset"')
    text = edit(text, 'title = "HyperOS"', 'title = "HyperOS (restart)"')
    text = edit(
        text, "args = " + json.dumps(previous), "args = " + json.dumps(ipad_args)
    )
    if mac_args is not None:
        current = entry(tomllib.loads(canonical), "macos")["args"]
        text = edit(
            text,
            "args = " + json.dumps(current),
            "args = " + json.dumps(mac_args + (MAC_LOG_ARGS if mac_empty else "")),
        )
    if mac_empty:
        text = edit(
            text, 'title = "macOS 27.3"', "title = " + json.dumps(MAC_EMPTY_NAME)
        )
    if default == "ipados":
        text = edit(text, 'default = "android"', 'default = "ipados"')
        text = edit(text, "timeout = 12", "timeout = 15")
    else:
        text = edit(text, "timeout = 12", "timeout = 60")
    if mac_empty:
        text = edit(text, "timeout = 60", "timeout = 60\nrotate = 120")
    verify_menu(text, canonical, ipad_args, default, ipad_tag, mac_args, mac_empty)
    return text


def transport(image, fd, dtb):
    # Header v4 has a zero-length Android ramdisk and an empty signature area.
    n = struct.unpack_from("<I", image, 8)[0]
    signature = struct.unpack_from("<I", image, 1580)[0]
    tail = 4096 + n
    require(
        image[:8] == b"ANDROID!"
        and struct.unpack_from("<I", image, 40)[0] == 4
        and struct.unpack_from("<I", image, 12)[0] == 0
        and struct.unpack_from("<I", image, 20)[0] == 1584
        and signature == 4096
        and len(image) == ((tail + 4095) & ~4095) + signature
        and len(image) <= MAX_BOOT
        and not any(image[tail:]),
        "Unexpected boot v4 layout",
    )
    stream = zlib.decompressobj(31)
    full = stream.decompress(image[4096:tail], SHIM + len(fd) + MAX_PACKED + 4096)
    require(stream.eof and stream.unused_data == dtb, "Appended DTB changed")
    require(
        full[56:60] == b"ARMd"
        and struct.unpack_from("<Q", full, 16)[0] == len(full)
        and full[SHIM : SHIM + len(fd)] == fd,
        "BootShim length or firmware changed",
    )
    start = SHIM + len(fd)
    fat = full[start:]
    require(
        fat.startswith(b"UNXNFAT1") and len(fat) % 4096 == 0 and len(fat) <= MAX_PACKED,
        "Unexpected packed volume",
    )
    # Only kernel_size and ARM64 image_size vary when embedding another volume.
    constant = image[:8] + image[12:4096] + full[:16] + full[24:SHIM]
    return constant, fat


def verify_listing(entries, files):
    """Reject unexpected, hidden or duplicate paths on the decoded volume."""
    allowed = set()
    for name in files:
        path = Path(name)
        require(
            not path.is_absolute() and ".." not in path.parts and path.parts,
            "Invalid file path",
        )
        allowed.add("::/" + name)
        for parent in path.parents:
            if parent.parts:
                allowed.add("::/" + parent.as_posix() + "/")
    require(
        Counter(entries) == Counter(allowed),
        "FAT entries differ from the staged files",
    )


def roundtrip(folder, fd_path, fw, ramdisk):
    boot = folder / "boot.img"
    report = json.loads((folder / "boot.json").read_text())
    require(
        sha(boot) == report["image_sha256"]
        and boot.stat().st_size == report["image_bytes"]
        and sha(fd_path) == report["fd_sha256"] == report["selected_fd_sha256"]
        and report["shim_bytes"] == SHIM
        and report["ramdisk_encoding"] == "uefi-chunks",
        "Transport manifest mismatch",
    )
    image = boot.read_bytes()
    unpack = zlib.decompressobj(31)
    n = struct.unpack_from("<I", image, 8)[0]
    unpack.decompress(
        image[4096 : 4096 + n], SHIM + fd_path.stat().st_size + MAX_PACKED + 4096
    )
    dtb = unpack.unused_data
    require(
        dtb[:4] == bytes.fromhex("d00dfeed")
        and struct.unpack_from(">I", dtb, 4)[0] == len(dtb)
        and hashlib.sha256(dtb).hexdigest() == report["dtb_sha256"],
        "Invalid device tree",
    )
    fixed, packed = transport(image, fd_path.read_bytes(), dtb)
    volume = folder / "disk.img"
    require(
        volume.stat().st_size == report["ramdisk_decoded_bytes"],
        "Volume length mismatch",
    )
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / "embedded"
        dest = Path(tmp) / "verified"
        src.write_bytes(packed)
        ramdisk.decode(src, dest, fw)
        require(sha(dest) == sha(volume), "Decoded FAT differs")
        files = {}
        stage = folder / "stage"
        for path in sorted(stage.rglob("*")):
            require(not path.is_symlink(), "Symbolic link in stage")
            if path.is_file():
                name = path.relative_to(stage).as_posix()
                raw = subprocess.check_output(["mtype", "-i", dest, "::/" + name])
                files[name] = sha(path)
                require(
                    hashlib.sha256(raw).hexdigest() == files[name],
                    f"FAT mismatch {name}",
                )
        listing = subprocess.check_output(
            ["mdir", "-a", "-b", "-/", "-i", dest, "::/"], text=True
        )
        verify_listing(listing.splitlines(), files)
    return fixed + dtb, files, len(packed)


def build(
    core,
    work,
    single,
    ipados_root,
    macos_root,
    out,
    default,
    mac_release=None,
    mac_empty=False,
):
    require(not out.exists() and not out.is_symlink(), "New output directory required")
    require(
        not mac_empty or (mac_release is not None and default == "android"),
        "First-use requires a separate macOS payload and a HyperOS timeout",
    )
    sys.path.insert(0, str(core / "scripts"))
    from unixnu import bootimg, payload, ramdisk

    archive = work / "esp-4k"
    fw = work / "fw"
    fd = work / "install/ramonly/fw.fd"
    board = read_conf(BOARD / "board.toml")
    # Apply the stricter macOS image cap to the combined iPadOS transport.
    boot = board["bootimg"]
    mac_limit = board["os_overrides"][OS["macos"]]["bootimg"]["max_image_bytes"]
    boot["max_image_bytes"] = min(boot.get("max_image_bytes", MAX_BOOT), mac_limit)
    require(
        board["bootimg"]["image"]["ramdisk_max_bytes"] == MAX_PACKED
        and board["bootimg"]["max_image_bytes"] == MAX_BOOT,
        "Device limits changed",
    )
    dtb = (
        work
        / "build-fw/sheng"
        / OS["ipados"]
        / "sheng_ipados27/tree"
        / board["bootimg"]["dtb"]
    )
    ipad_boot = sha(single / "boot.img")
    require(
        ipad_boot in IPAD_BUILDS and sha(archive / "report.json") == ESP_REPORT,
        "Unexpected input revision",
    )
    archived = json.loads((archive / "report.json").read_text())
    require(
        archived["sector_bytes"] == 4096
        and sha(archive / "esp-fat32.img") == archived["esp_sha256"],
        "Archived ESP mismatch",
    )
    print("Verifying the original RAM boot and archived menu", flush=True)
    transport_id, _, _ = roundtrip(single, fd, fw, ramdisk)
    old = archive / "stage/EFI/UniXNU"
    tested = single / "stage/EFI/UniXNU"
    for name in ["unixnu.toml", *["Payloads/macos/" + k for k in LIMITS]]:
        require(
            sha(old / name) == archived["files"]["UniXNU/" + name],
            f"Archive mismatch {name}",
        )
    p = single / "out/sheng" / OS["ipados"] / "sheng_ipados27"
    check_data_driver(single, p / "tree", work, IPAD_BUILDS[ipad_boot])
    meta = json.loads((p / "payload/payload.json").read_text())
    require(
        sha(p / "kernel/kernel.macho") == meta["kernel_sha256"]
        and sha(p / "payload/payload.img") == meta["payload_sha256"],
        "iPadOS build mismatch",
    )
    for name, key in PAYLOAD_HASHES.items():
        require(sha(tested / "Payloads" / name) == meta[key], f"iPadOS mismatch {name}")
    args = entry(read_conf(tested / "unixnu.toml"), "xnu")["args"]
    require(
        sorted(args.split()) == sorted(meta["kernel_args"].split()),
        "iPadOS flags changed",
    )
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        root = Path(tmp)
        stage = root / "stage"
        base = stage / "EFI/UniXNU"
        release_args = None
        for key, source, image in (
            ("ipados", tested / "Payloads", ipados_root),
            ("macos", old / "Payloads/macos", macos_root),
        ):
            target = base / "Payloads" / key
            if key == "macos" and mac_release is not None:
                release_args = unpack_macos(mac_release, source, target, mac_empty)
            else:
                target.mkdir(parents=True)
                for name in LIMITS:
                    shutil.copyfile(source / name, target / name)
            check(key, target, image)
        config = configuration(
            menu(board),
            (old / "unixnu.toml").read_text(),
            args,
            default,
            IPAD_BUILDS[ipad_boot],
            release_args,
            mac_empty,
        )
        (base / "unixnu.toml").write_text(config)
        print("Both roots, Data seeds and launch arguments verified", flush=True)
        disk = root / "disk.img"
        payload.write_volume(stage, disk, "SHENGESP", FAT_MIB)
        bootimg.build(
            SimpleNamespace(board=board, work=root),
            fw,
            fd,
            dtb,
            ramdisk=disk,
            output=root / "boot.img",
        )
        print("Verifying the embedded volume in the final boot image", flush=True)
        candidate, files, packed = roundtrip(root, fd, fw, ramdisk)
        require(
            transport_id == candidate and len(files) == 13,
            "Transport or file count changed",
        )
        result = dict(
            boot_sha256=sha(root / "boot.img"),
            boot_bytes=(root / "boot.img").stat().st_size,
            packed_bytes=packed,
            fat_sha256=sha(disk),
            files=files,
            ipad_boot=ipad_boot,
            ipad_tag=IPAD_BUILDS[ipad_boot],
            macos_release_payload=(
                MAC_EMPTY_VOLUME
                if mac_empty
                else MAC_VOLUME
                if mac_release is not None
                else None
            ),
            macos_first_use=mac_empty,
            esp_report=ESP_REPORT,
            default=default,
            temporary_only=True,
            hardware_tested=False,
        )
        (root / "menu.json").write_text(
            json.dumps(result, indent=2, sort_keys=True) + "\n"
        )
        require(not out.exists(), "Output appeared during build")
        root.rename(out)
        print(result["boot_bytes"], result["boot_sha256"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("core", "work", "single", "ipados_root", "macos_root", "out"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--default", choices=["android", "ipados"], default="android")
    parser.add_argument(
        "--mac-release", type=Path, help="Pinned sheng v1.0.0 macOS payload directory"
    )
    parser.add_argument(
        "--mac-empty",
        action="store_true",
        help="Manual first use with guarded blank Data creation",
    )
    build(**vars(parser.parse_args()))
