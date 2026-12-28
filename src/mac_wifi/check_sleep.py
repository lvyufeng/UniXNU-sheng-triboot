# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Test the board Wi-Fi sleep callback with simulated power requests."""
from pathlib import Path
import subprocess
import sys
import tempfile


STUBS = r"""
#include <cassert>
#include <cstdint>
#include <string>
#define SHENG_WIFI_ETHERNET XNU_TARGET_OS_OSX
static bool gPower = true;
static std::string trace;
void log(int, const char *, ...) {}
void availabilitySleep(bool) {}
void disconnect_user() { trace += 'd'; }
void nw_wifi_power(int on) { trace += on ? '+' : '-'; }
void (*sheng_wifi_awdl_radio_power)(int);
void sheng_wifi_wake() {}
bool wifiM3Available() { return true; }
bool nw_wifi_teardown_pending() { return false; }
void IOSleep(int) {}
enum { NW_M3_BUSY, NW_M3_SUSPENDED };
int nw_wifi_m3_state() { return -1; }
void nw_wifi_m3_request(int) { assert(false); }
"""

CHECKS = r"""
int main() {
    assert(sheng_wifi_sleep_off_enabled == XNU_TARGET_OS_OSX);
    auto sleep = [] { sheng_wifi_sleep_radio(1); };
    auto wake = [] { sheng_wifi_sleep_radio(0); };
    wake();
    sleep(); sleep(); wake(); wake();
    assert(trace == (XNU_TARGET_OS_OSX ? "d-+" : ""));
    trace.clear();
    sheng_wifi_sleep_off_enabled = 0;
    sleep(); wake();
    assert(trace.empty());
    sheng_wifi_sleep_off_enabled = 1;
    gPower = false;
    sleep(); wake();
    assert(trace.empty());
    gPower = true;
    sleep();
    gPower = false;
    wake();
    assert(trace == "d-");
    assert(!gSleepRadioOff && !sheng_wifi_sleep_stats[3]);
    gPower = true;
    sleep(); wake();
    assert(trace == "d-d-+");
}
"""


def main(path):
    text = path.read_text()
    anchor = text.index("// Wi-Fi across platform sleep")
    callback = text[anchor:text.index("#if !SHENG_WIFI_ETHERNET", anchor)]
    with tempfile.TemporaryDirectory() as td:
        binary = Path(td) / "radio"
        for mac in (0, 1):
            subprocess.run(
                ["c++", "-std=c++17", "-Wall", "-Wextra", "-Werror",
                 f"-DXNU_TARGET_OS_OSX={mac}", "-x", "c++", "-", "-o", binary],
                input=STUBS + callback + CHECKS, text=True, check=True,
            )
            subprocess.run([binary], check=True)
    print("PASS: both defaults, repeat callbacks, power changes and opt-out")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
