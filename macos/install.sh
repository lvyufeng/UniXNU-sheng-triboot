#!/bin/sh
# SPDX-License-Identifier: BSD-2-Clause-Patent
# First installation on a sheng macOS lab account. Do not replace an existing agent.
set -eu
umask 077
cd "$(dirname "$0")"
export PATH=/usr/bin:/bin:/usr/sbin:/sbin
uid=$(id -u)
[ "$uid" != 0 ] && [ "$(uname -s)" = Darwin ] && [ "$(stat -f %u /dev/console)" = "$uid" ] || exit 2
case " $(sysctl -n kern.bootargs) " in *" sheng-os=73 "*) ;; *) exit 2 ;; esac
launchctl print "gui/$uid" >/dev/null
label=org.unixnu.sheng.return-to-android
base="$HOME/Library/Application Support/ShengPower"
agent="$HOME/Library/LaunchAgents/$label.plist"
[ ! -e "$agent" ] && [ ! -L "$agent" ] && [ ! -e "$base" ] && [ ! -L "$base" ] || {
    echo 'Existing files found. Stop before replacing them.' >&2
    exit 1
}
plutil -lint "$label.plist"
sh -n return-to-android.sh
sysctl -n kern.unixnu_charger_diag | awk -f power-policy.awk
mkdir -p "$HOME/Library/LaunchAgents"
mkdir "$base"
install -m 600 power-policy.awk return-to-android.sh "$base/"
install -m 600 "$label.plist" "$agent"
launchctl bootstrap "gui/$uid" "$agent"
