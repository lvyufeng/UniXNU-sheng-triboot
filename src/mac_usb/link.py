#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Open SSH on one pinned, directly attached macOS NCM interface (Linux)."""
import ipaddress
import os
from pathlib import Path
import re
import sys
import time


def target(port, address, bus=Path("/sys/bus/usb/devices")):
    if not re.fullmatch(r"[0-9]+-[0-9]+(?:[.][0-9]+)*", port):
        raise ValueError("expected a physical USB port")
    peer = ipaddress.IPv6Address(address)
    if not peer.is_link_local or peer.scope_id is not None:
        raise ValueError("provide the tablet's unscoped link-local IPv6 address")
    root = bus / port
    if not root.is_dir():
        return None
    ids = tuple((root / key).read_text().strip() for key in ("idVendor", "idProduct"))
    if ids != ("05ac", "1905"):
        raise ValueError("unexpected USB device on this port")
    ctrl = root / (port + ":1.0")
    if not (ctrl / "driver").exists():
        return None
    if (ctrl / "driver").resolve().name != "cdc_ncm":
        raise ValueError("unexpected driver")
    interfaces = list((ctrl / "net").iterdir())
    if not interfaces:
        return None
    if len(interfaces) != 1:
        raise ValueError("ambiguous network interface")
    nic = interfaces[0]
    if (nic / "carrier").read_text().strip() != "1":
        return None
    return f"{peer}%{nic.name}"


def main():
    if len(sys.argv) != 3:
        sys.exit("usage: link.py USB_PORT LINK_LOCAL_IPV6")
    for _ in range(40):
        try:
            address = target(*sys.argv[1:])
        except OSError:
            # USB binding and the udev interface rename happen separately.
            address = None
        except ValueError as exc:
            sys.exit(str(exc))
        if address:
            os.execvp("nc", ["nc", "-6", address, "22"])
        time.sleep(0.25)
    sys.exit("no active macOS USB link on this port")


if __name__ == "__main__":
    main()
