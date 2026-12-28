# SPDX-License-Identifier: BSD-2-Clause-Patent
# Pure decision function. Input is one sheng battery manager report.
# Output: action cycle pct net_mA. No system commands.
$1 == "battery:" || $1 == "battery-raw:" {
    if (++seen[$1] != 1) bad=1
    for (i=2; i<=NF; ++i) {
        if (split($i,p,"=")==2) {
            if (++keys[$1,p[1]] != 1) bad=1
            v[$1,p[1]]=p[2]
        }
    }
}
END {
    b="battery:"; r="battery-raw:"
    pct=v[b,"pct"]; ma=v[b,"ma"]; cyc=v[b,"cyc"]; cur=v[r,"cur"]
    if (bad || v[b,"st"]!="4" || cyc !~ /^[1-9][0-9]*$/ ||
        pct !~ /^[0-9]+$/ || pct>100 || ma !~ /^-?[0-9]+$/ ||
        v[b,"mv"] !~ /^[0-9]+$/ || v[b,"mv"]<=0 ||
        cur !~ /^-?[0-9]+$/ || cur==-999999 || int(-cur/1000)!=ma ||
        v[r,"g1"] !~ /^[0-9]+\/[1-9][0-9]*$/ ||
        v[r,"g2"] !~ /^[0-9]+\/[1-9][0-9]*$/) exit 2
    split(v[r,"g1"],a,"/"); split(v[r,"g2"],d,"/")
    if (a[1]+0>a[2]+0 || d[1]+0>d[2]+0 ||
        int(0.5+100*(a[1]+d[1])/(a[2]+d[2])) != pct) exit 2
    action="idle"
    if (pct<=15 && ma<0) {
        action="warn"
        if (same && prev=="warn" && age>=30 && age<=210 && cyc+0>last+0)
            action="restart"
        if (same && prev=="warn" && (age<30 || cyc+0==last+0) && age>=0 && age<=210)
            action="wait"
    }
    if (same && cooldown>0 && cooldown<=600) action="cooldown"
    print action,cyc,pct,ma
}
