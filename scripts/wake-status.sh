#!/bin/sh
# SPDX-License-Identifier: BSD-2-Clause-Patent
# Run on sheng via an authenticated connection. No configuration changes.
set -eu
export LC_ALL=C
if [ "$(uname -s)" != Darwin ]; then
    echo 'Requires the macOS target' >&2
    exit 2
fi
case $(sysctl -n kern.bootargs 2>/dev/null) in
  *sheng-os=73*) ;;
  *) echo 'No sheng macOS profile detected' >&2; exit 2 ;;
esac
case $(stat -f %u /dev/console) in
    0) echo console=loginwindow ;;
    *) echo console=user ;;
esac
if launchctl print-disabled system | grep -q '"com.openssh.sshd" => enabled'; then
    echo ssh_override=enabled
else
    echo ssh_override=unknown
fi
if ipconfig getifaddr en0 >/dev/null 2>&1; then
    echo en0_ipv4=yes
else
    echo en0_ipv4=no
fi
pmset -g log 2>/dev/null | awk '
  /Entering Sleep state/ {s=$1 " " $2}
  /Wake from|DarkWake to FullWake/ {w=$1 " " $2}
  END {print "last_sleep=" (s?s:"unknown"); print "last_wake=" (w?w:"unknown")}'
if logbuf=$(sysctl -n kern.unixnu_wifi_log 2>/dev/null) && [ -n "$logbuf" ]; then
    printf '%s\n' "$logbuf" | awk '
      /wifi-net: event 55 / {r++}
      /wlan0: associated/ {a++}
      /wifi-net: join finished/ {j++}
      /wifi-net: radio on after sleep/ {w++}
      END {printf "ring_events ready=%d associated=%d join_finished=%d radio_resume=%d\n",r,a,j,w}'
else
    echo ring_events=unknown
fi
if resume=$(sysctl -n kern.unixnu_resume_diag 2>/dev/null); then
    printf 'board_resume=%s\n' "$resume"
    sysctl kern.boottime kern.unixnu_wake_once
fi
