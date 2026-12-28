#!/bin/sh
# SPDX-License-Identifier: BSD-2-Clause-Patent
# Collect board counters without logging network identifiers or key events.
set -eu
export LC_ALL=C
case " $(sysctl -n kern.bootargs) " in
    *" sheng-os=73 "*) ;;
    *) exit 2 ;;
esac
sysctl kern.boottime kern.unixnu_resume_diag kern.unixnu_wake_once kern.unixnu_wifi_sleep_off
ifconfig en0 | awk '/status:/{print "en0", $2}'
{
    sysctl -n kern.unixnu_wifi_log && printf '\nEND_OF_WIFI_LOG\n'
} | awk '
    /radio off for sleep/ {off=1; on=0; assoc=0; ok=0; timeouts=0}
    off && /radio on after sleep/ {on=1}
    on && /wlan0: associated/ {assoc++}
    on && /join finished:/ && $NF=="0" {ok++}
    on && /authentication with .*timed out/ {timeouts++}
    /^END_OF_WIFI_LOG$/ {complete=1}
    END {
        if (!complete) {print "log unavailable"; exit 1}
        if (!off) {print "no sleep boundary in log"; exit 0}
        printf "radio_on=%d associations=%d joins_ok=%d timeouts=%d\n", on,assoc,ok,timeouts
    }'
