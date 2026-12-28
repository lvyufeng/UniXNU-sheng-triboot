#!/bin/sh
# SPDX-License-Identifier: BSD-2-Clause-Patent
# Run on sheng macOS from an authenticated SSH connection.
set -eu
export LC_ALL=C
nic=$(ioreg -r -n QcomDwc3Xdci -w0 -l | awk '
    /"ConfigurationType" = "ncmBringup"/ { profile = 1 }
    /"CurrentState"/ && /"OnBus"=Yes/ && /"DeviceState"="Configured"/ { bus = 1 }
    /[+]-o AppleUSBDeviceNCM11Control@/ { control = 1 }
    /[+]-o AppleUSBDeviceNCM11Data / { data = 1 }
    data && /"BSD Name" = "en[0-9]+"/ { split($0,field,"\""); print field[4]; count++ }
    END { if (!(profile && bus && control && data && count == 1)) exit 1 }
') || { echo "No unique configured sheng NCM interface" >&2; exit 1; }
if ! printf '%s\n' "${SSH_CONNECTION:-}" | awk -v nic="$nic" '
    NF == 4 && $1 ~ ("^fe80::[a-f0-9:]+%" nic "$") &&
        $3 ~ ("^fe80::[a-f0-9:]+%" nic "$") && $4 == "22" {ok=1}
    END {exit !ok}
'; then
    echo "This session is not using the USB link" >&2
    exit 1
fi
printf 'Wired SSH confirmed on %s\n' "$nic"
netstat -bI "$nic" | awk 'NR <= 2 {print $1,$2,$5,$6,$7,$8,$9,$10}'
pmset -g batt | tail -1
