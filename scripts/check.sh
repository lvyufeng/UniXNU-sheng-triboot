#!/bin/sh
# SPDX-License-Identifier: BSD-2-Clause-Patent
set -eu
cd "$(dirname "$0")/.."
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
python3 -B -m unittest discover -s src
cc -std=c11 -Wall -Wextra -Werror src/mac_wifi/test_candidate.c -o "$tmp/check"
"$tmp/check"
if [ "$#" -gt 0 ]; then
  python3 -B src/mac_wifi/check_ready.py "$1/package/WifiNet.cpp"
  if [ -f "$1/package/ShengBattmgr.h" ] && grep -q 'sheng_weak_usb_deadline' "$1/package/ShengBattmgr.h"; then
    cc -std=c11 -Wall -Wextra -Werror -I "$1/package" src/test_weak_usb.c -o "$tmp/weak-usb"
    "$tmp/weak-usb"
  fi
fi
