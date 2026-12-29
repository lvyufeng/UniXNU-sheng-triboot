#!/bin/sh
# SPDX-License-Identifier: BSD-2-Clause-Patent
# Per-user LaunchAgent for temporary sheng macOS boots with stock Android fallback.
set -eu
umask 077
export LC_ALL=C PATH=/usr/bin:/bin:/usr/sbin:/sbin
cd "$HOME/Library/Application Support/ShengPower"
[ "$(uname -s)" = Darwin ] && [ "$(id -u)" != 0 ] || exit 2
[ "$(stat -f %u /dev/console)" = "$(id -u)" ] || exit 0
args=" $(sysctl -n kern.bootargs) "
case "$args" in *" sheng-os=73 "*) ;; *) exit 2 ;; esac
case "$args" in *" data-persist=2 "*) ;; *) exit 2 ;; esac
case "$args" in *" data-reset="*|*" mac-empty="*|*" autoreset="*) exit 2 ;; esac
case "$args" in *" build-tag=m"[9a-q]" "*) ;; *) exit 2 ;; esac
boot=$(sysctl -n kern.bootsessionuuid)
[ "${#boot}" -eq 36 ] || exit 2
now=$(date +%s)
old=none stamp=0 prev=idle last=0 retry=0
if [ -f state ]; then
    read -r old stamp prev last retry <state || exit 2
fi
case "$stamp$retry" in *[!0-9]*) exit 2 ;; esac
same=0
if [ "$old" = "$boot" ]; then same=1; else retry=0; fi
diag=$(sysctl -n kern.unixnu_charger_diag)
record() {
    printf '%s %s %s %s %s\n' "$boot" "$now" "$1" "$2" "$3" >state.tmp
    mv -f state.tmp state
}
if ! result=$(printf '%s\n' "$diag" | awk -v same="$same" -v age="$((now-stamp))" \
        -v prev="$prev" -v last="$last" -v cooldown="$((retry-now))" -f power-policy.awk); then
    record idle 0 "$retry"
    echo "$now invalid-reading" >status
    exit 0
fi
read -r action cycle pct ma <<END
$result
END
printf '%s %s cycle=%s pct=%s ma=%s\n' "$now" "$action" "$cycle" "$pct" "$ma" >status
case "$action" in
    idle) record idle "$cycle" 0 ;;
    wait|cooldown) exit 0 ;;
    warn)
        record warn "$cycle" 0
        osascript -e 'display notification "电量已低至 15% 或以下。请保存工作，若下一次检查仍在放电，将重启到安卓充电。" with title "小米平板低电量"' || :
        ;;
    restart)
        # Request a normal GUI restart. Respect applications that block logout.
        record idle "$cycle" "$((now+600))"
        if ! osascript -e 'tell application "System Events" to restart'; then
            echo "$now restart-request-failed" >status
            exit 1
        fi
        ;;
    *) exit 2 ;;
esac
