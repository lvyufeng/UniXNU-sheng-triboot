# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Run on the backup used by launcher.py. Only reads regular files."""

import sys
from pathlib import Path

from rollback import boot_size, check_archive

core, folder, stock = map(Path, sys.argv[1:])
sys.path.insert(0, str(core / "scripts"))
raw = stock.read_bytes()
result = check_archive(folder, raw)
assert result["metadata_differs"] and result["archived_partitions"] == 14
assert result["boot_b_partition_bytes"] == 192 << 20


def reject(fun, *args):
    try:
        fun(*args)
    except ValueError:
        return
    raise RuntimeError("Invalid input accepted")


head, tail = [
    (folder / f"prior-boot/sde-{key}.bin").read_bytes() for key in ("head", "tail")
]
for part, offset in [(0, 4112), (0, 8192), (1, 0), (1, len(tail) - 4096 + 16)]:
    blocks = [bytearray(head), bytearray(tail)]
    blocks[part][offset] ^= 1
    reject(boot_size, *blocks)
reject(boot_size, head, tail[4096:])
reject(check_archive, folder, raw + raw)
reject(check_archive, folder, raw[:4096] + bytes([raw[4096] ^ 1]) + raw[4097:])
print("Rollback archive matched. Seven invalid cases refused.")
