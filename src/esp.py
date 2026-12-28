# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Combine two built payload directories in a new offline directory."""

import argparse
import shutil
import struct
import tempfile
from pathlib import Path

import tomllib

from prepare import PROFILES, menu
from roots import BOARD, MIB, OS, POLICY, inspect

LIMITS = {
    "kernel.macho": 256,
    "kernel.macho.adt": 16,
    "kernel.macho.trustcache": 16,
    "kernel.macho.gpuaddon": 64,
    "kernel.macho.vroot": 128,
    "scratch-data.img": 256,
}


def seed(key, path, *, data_gib=None):
    expected = PROFILES[key][2]
    if data_gib is not None and data_gib != expected:
        from capacity_plan import PROFILES as capacities

        if key != "macos" or data_gib not in {v[2] for v in capacities.values()}:
            raise ValueError("Unsupported capacity")
        expected = data_gib
    if not path.is_file() or path.stat().st_size > 256 * MIB:
        raise ValueError("Data seed unavailable or too large")
    with path.open("rb") as f:
        magic, v, b, size, count = struct.unpack("<8sIIQQ", f.read(32))
        if (magic, v, b, size) != (
            b"DBRDISK1",
            1,
            4096,
            expected << 30,
        ) or not 0 < count <= 65536:
            raise ValueError(f"Wrong Data seed for {key}")
        end = 0
        total = 32 + 16 * count
        for _ in range(count):
            at, n = struct.unpack("<QQ", f.read(16))
            if not n or (at | n) & 4095 or at < end or at + n > size:
                raise ValueError("Invalid Data extent")
            end = at + n
            total += n
        if total != path.stat().st_size:
            raise ValueError("Invalid Data length")


def policy(key):
    names = ["OS", "SystemOS"] + (["App"] if key == "macos" else [])
    headers = [
        (POLICY / OS[key] / name / "manifest.header.bin").read_bytes() for name in names
    ]
    base = 32 + 16 * len(names)
    offsets = b"".join(
        struct.pack("<QQ", base + i * 544, 544) for i in range(len(names))
    )
    return (
        struct.pack("<8sQQQ", b"VROOTB01", 1, len(names), base + 544 * len(names))
        + offsets
        + b"".join(headers)
    )


def check(key, folder, root, *, data_gib=None):
    header, _ = inspect(key, root)
    for name, limit in LIMITS.items():
        path = folder / name
        if not path.is_file() or not 0 < path.stat().st_size <= limit * MIB:
            raise ValueError(f"{path} missing or outside firmware size limits")
    seed(key, folder / "scratch-data.img", data_gib=data_gib)
    kernel = (folder / "kernel.macho").read_bytes()
    if (
        kernel[:4] != bytes.fromhex("cffaedfe")
        or header[-32:] not in kernel
        or b"sheng-os\0" not in kernel
    ):
        raise ValueError(f"Kernel missing {key} storage binding")
    if (folder / "kernel.macho.vroot").read_bytes() != policy(key):
        raise ValueError(f"{key} root policies differ from device headers")
    if (folder / "kernel.macho.gpuaddon").open("rb").read(8) != b"NGPUADD2":
        raise ValueError("Invalid GPU addon")


def assemble(inputs, dest):
    if dest.exists():
        raise FileExistsError(dest)
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        base = Path(tmp) / "EFI/UniXNU"
        for key, (folder, root) in inputs.items():
            output = base / "Payloads" / key
            output.mkdir(parents=True)
            for name, limit in LIMITS.items():
                path = folder / name
                if not path.is_file() or not 0 < path.stat().st_size <= limit * MIB:
                    raise ValueError(f"Invalid input {path}")
                shutil.copyfile(path, output / name)
            check(key, output, root)
        (base / "unixnu.toml").write_text(
            menu(tomllib.loads((BOARD / "board.toml").read_text()))
        )
        (Path(tmp) / "EFI").rename(dest)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for key in PROFILES:
        p.add_argument(
            "--" + key, nargs=2, type=Path, metavar=("PAYLOADS", "ROOT"), required=True
        )
    p.add_argument("--output-efi", type=Path, required=True)
    args = p.parse_args()
    assemble({key: getattr(args, key) for key in PROFILES}, args.output_efi)
