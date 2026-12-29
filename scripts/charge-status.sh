#!/bin/sh
# SPDX-License-Identifier: BSD-2-Clause-Patent
# Run locally on macOS sheng, or feed captured diagnostics via --stdin.
# Never change input limits, thermal controls, firmware or settings.
set -eu
export LC_ALL=C
# --watch runs locally on the tablet. No power assertions or scheduled wake.
snapshot() (
if [ "${1:-}" = --stdin ]; then
    source_data=$(cat)
else
    source_data=$(sysctl -n kern.unixnu_charger_diag)
fi
printf '%s\n' "$source_data" | awk '
function require_int(group, field) {
    if (v[group,field] !~ /^-?[0-9]+$/) bad=1
}
$1 ~ /^(battery:|battery-raw:|charger:|charger-thermal:)$/ {
    if (++seen[$1] != 1) bad=1
    for (i=2; i<=NF; ++i) {
        if (split($i,p,"=") == 2) {
            if (++keys[$1,p[1]] != 1) bad=1
            v[$1,p[1]]=p[2]
        }
    }
}
END {
    b="battery:"; c="charger:"; g="battery-raw:"; t="charger-thermal:"
    require_int(b,"cyc"); require_int(b,"ma"); require_int(b,"pct")
    require_int(b,"mv"); require_int(g,"cur"); require_int(c,"on")
    if (bad || v[b,"cyc"] <= 0 || v[b,"mv"] <= 0 || v[g,"cur"] == -999999 || v[c,"on"] !~ /^[01]$/ ||
        int(-v[g,"cur"]/1000) != v[b,"ma"] || v[b,"pct"]<0 || v[b,"pct"]>100) {
        print "battery snapshot unavailable or inconsistent"; exit 2
    }
    ma=v[b,"ma"]+0
    printf "cycle=%d battery=%d%% net=%+dmA flow=%s", v[b,"cyc"],v[b,"pct"],ma,
        (ma < -50 ? "discharge" : ma > 50 ? "charge" : "near-zero")
    if (v[g,"g1"] ~ /^[0-9]+\/[1-9][0-9]*$/ && v[g,"g2"] ~ /^[0-9]+\/[1-9][0-9]*$/) {
        split(v[g,"g1"],a,"/"); split(v[g,"g2"],d,"/")
        # Match ShengBattmgr. The full scale stays stable below 100 mAh.
        if (a[1]+0<=a[2]+0 && d[1]+0<=d[2]+0 && ((a[2]+0>100000)==(d[2]+0>100000)))
            printf " gauges=%.1fmAh", (a[1]+d[1])/(a[2]+0>100000 ? 1000 : 1)
    }
    if (v[c,"on"]==0) {print " input=offline"; exit}
    require_int(c,"adap"); require_int(c,"mv"); require_int(c,"ma")
    if (bad || v[c,"mv"]<=0 || v[c,"ma"]<0) {print " input=unknown"; exit 2}
    printf " adapter=%d input=%dmV/%dmA (%.2fW)",v[c,"adap"],v[c,"mv"],v[c,"ma"],v[c,"mv"]*v[c,"ma"]/1000000
    if (v[c,"icl"] ~ /^[0-9]+$/) printf " limit=%dmA",v[c,"icl"]
    if (v[t,"fault"] ~ /^[0-9]+$/) printf " thermal_fault=%d",v[t,"fault"]
    print ""
}'
)

watch_samples() {
    start=$(date +%s)
    last=
    while :; do
        now=$(date +%s)
        if [ "$now" -ge "$((start + $1))" ] || [ "$now" -lt "$start" ]; then break; fi
        if line=$(snapshot); then
            cycle=${line%% *}
            if [ "$cycle" != "$last" ]; then
                panel=$(sysctl -n kern.unixnu_cpufreq 2>/dev/null |
                    awk 'NR==1 {for(i=1;i<=NF;i++) if($i ~ /^panel_off=[01]$/) print $i}')
                printf '%s %s %s\n' "$now" "${panel:-panel_off=unknown}" "$line"
                last=$cycle
            fi
        else
            printf '%s unavailable\n' "$now"
        fi
        sleep 5
    done
}

case ${1:-} in
    --watch)
        case ${2:-} in
            ''|0*|*[!0-9]*|?????*) echo "Expected 1 to 7200 seconds" >&2; exit 2 ;;
        esac
        [ "$#" -eq 2 ] && [ "$2" -le 7200 ] || exit 2
        watch_samples "$2"
        ;;
    --stdin|'') [ "$#" -le 1 ] || exit 2; snapshot "$@" ;;
    *) echo "Usage: charge-status.sh [--stdin | --watch SECONDS]" >&2; exit 2 ;;
esac
