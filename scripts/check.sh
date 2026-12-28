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
fi
