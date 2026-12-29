# macOS scan probe

Build on the development Mac with Xcode.

```sh
clang -arch arm64 -Wall -Wextra -Werror -fobjc-arc -framework Foundation -framework CoreWLAN probe.m -o /tmp/sheng-probe
clang -Wall -Wextra -Werror -fsanitize=address,undefined test_candidate.c -o /tmp/sheng-check
/tmp/sheng-check
```

On the tablet, run the probe as the logged-in account with the preferred network name as its first argument. Append `all` for a wildcard scan. A useful comparison is wildcard, named, wildcard, spaced at least three seconds apart. A scan can briefly occupy the radio. The probe never requests association or handles passwords.

When profile_visible or visible is zero, CoreWLAN withheld the SSID. A zero exact match does not prove the profile is absent. The eligibility field models a disconnected interface. Do not infer actual association from it.

Record the boot tag, SSH reachability before and after login, driver scan counts, and any manual intervention. Keep network names and account credentials out of evidence.

## Wake comparison

From the repository root, use an existing trusted SSH host alias to run
`ssh TABLET_ALIAS 'sh -s' < scripts/wake-status.sh` once before sleep
and once after wake. Compare the sleep and wake timestamps. The counters
cover the current log ring only. A completed join may have failed. The
SSH override alone cannot establish reachability. A timeout while the
device is asleep does not establish a failed reconnect. Wait for a known
physical wake before measuring the reconnect delay. Avoid continuous
polling during the sleep interval.

## mp channel coverage

Apply `patches/sheng-macos-scan-coverage.patch` to the mo board package.
The radio and regulatory inputs stay the same. The change affects the macOS
Apple80211 scan path. Only completed, untargeted scans count as coverage of
the channels they visited. A sweep with no channel filter covers all bands.
A request containing an unseen channel can go to the radio even if another
batch just completed. Power saving uses a 45-second window. Normal mode
retains 20 seconds. Results older than 60 seconds are still filtered out.

During authentication and the first 15 seconds of a new link the board
retains its channel and the 2-second cache reply delay. A stable link
uses 500 ms for each cached reply. One CoreWLAN call can issue multiple
requests. The macOS change does not alter iPadOS throttling.

Run the sheng host checks with the pinned Ath12kWifi headers and package.

```sh
export ATH12K_INCLUDE="$ATH12K_WIFI_DIR/include"
for check in scan-policy scan scan-result link awdl
do
  python3 -B "scripts/check-wifi-$check-host.py" || exit 1
done
```

### Device comparison

On each build, leave the radio idle for at least 60 seconds after a join.
Use the same saved networks, order, interface and power mode. Request the
2.4 GHz profile, then 5 GHz, then all channels. Wait three seconds between
queries. Record CoreWLAN elapsed time and the cumulative driver scan count
after each query. Repeat promptly to check cache hits. Keep a wired session
available for link verification.

| macOS 27.3, power saving | Start | After 2.4 GHz | After 5 GHz | After all | Query times in seconds |
| --- | ---: | ---: | ---: | ---: | --- |
| mo | 16 | 17 | 17 | 17 | 3, 4, 4 |
| mp | 1 | 3 | 5 | 7 | 1, 1, 1 |
| mp, immediate repeat | 7 | 7 | 7 | 7 | 1, 1, 1 |

Time readings have one-second resolution. The tablet stayed on channel 149.
Both builds found the saved 5 GHz network. The old driver served the second
batch without a new radio scan. The mp full sweep reported 13 results in the 5 GHz band.
The immediate repeat returned the same count. Network counts
vary over time. This test addresses incomplete refresh and delay. It does
not establish range, roaming, throughput or compatibility with other APs.
