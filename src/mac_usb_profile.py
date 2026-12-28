# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Emit the additional prelink table for an isolated sheng macOS USB trial."""
import hashlib
import json
from pathlib import Path
import sys
import tomllib

PROFILE = "macos-27.3-26C5035r"
DIGEST = "6b1c6b053d768fb5a7d992f713fe115195f7d6cc4eb6bb922802fe423bfbbe80"
NCM = "com.apple.driver.AppleUSBDeviceNCM"


def override(data):
    if hashlib.sha256(data).hexdigest() != DIGEST:
        raise ValueError("unexpected UniXNU macOS profile")
    roots = tomllib.loads(data.decode())["kernel"]["prelink"]["roots"]
    if NCM in roots or not all(isinstance(r, str) for r in roots):
        raise ValueError("unexpected prelink roots")
    return (f'\n["os_overrides"."{PROFILE}"."kernel"."prelink"]\n'
            + 'roots = ' + json.dumps([*roots, NCM]) + '\n')


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("usage: mac_usb_profile.py PATH_TO_UNIXNU")
    profile = Path(sys.argv[1]) / "profiles" / "os" / PROFILE / "profile.toml"
    sys.stdout.write(override(profile.read_bytes()))
