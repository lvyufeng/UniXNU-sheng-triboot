// SPDX-License-Identifier: BSD-2-Clause-Patent
// Replay a settled link with one wildcard query every five seconds.
#include <assert.h>
#include <stdio.h>
#include "ShengBattmgr.h"
#include "WifiScanPolicy.h"

static unsigned replay(bool drain, bool named)
{
    struct sheng_wifi_air air = {0};
    const uint32_t mhz = 5745;
    unsigned scans = 0;
    uint64_t previous = 0, deadline = 0;
    for (unsigned elapsed = 0; elapsed < 180000; elapsed += 5000) {
        const uint64_t now = 60000 + elapsed;
        if (elapsed % 10000 == 0)
            deadline = sheng_weak_usb_deadline(&previous, drain, now);
        const uint32_t window = sheng_wifi_rescan_window(false, named, now, deadline);
        if (sheng_wifi_scan_on_air_window(&air, ShengWifiLinkUp, now, true, &mhz, 1, now, window)) {
            ++scans;
            if (!named) sheng_wifi_air_mark(&air, &mhz, 1, now);
        }
    }
    return scans;
}

int main(void)
{
    const unsigned normal = replay(false, false), draining = replay(true, false);
    assert(normal == 9 && draining == 4);
    assert(replay(false, true) == replay(true, true));
    printf("Simulated 36 requests over 180 s, %u normal scans and %u with sustained drain\n", normal, draining);
    return 0;
}
