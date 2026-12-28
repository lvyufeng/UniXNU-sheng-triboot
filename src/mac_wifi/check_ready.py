"""Compile the readiness gate from a patched WifiNet.cpp and test its transitions."""

from pathlib import Path
import re
import subprocess
import sys
import tempfile


def main(path):
    source = path.read_text()
    start = source.index("enum { kEvDriverAvailable")
    gate = source[start : source.index("#endif", start)]
    awdl = path.with_name("WifiAwdlCore.h").read_text()
    code = re.search(r"SHENG_A80211_EV_DRIVER_AVAILABLE\s*=\s*(\d+)", awdl)
    assert code and int(code[1]) == 55
    assert (
        source.count("post_event(kEvDriverAvailable, &available, sizeof available)")
        == 1
    )
    assert "availabilitySleep(sleeping != 0)" in source
    test = r"""
#include <cassert>
#include <atomic>
#include <thread>
#include <vector>
int main() {
    static_assert(kEvDriverAvailable == 55);
    assert(!claimAvailability(true));
    availabilityQuery();
    assert(!claimAvailability(false));
    assert(claimAvailability(true));
    for (int n = 0; n < 1000; ++n) {
        availabilityQuery();
        assert(!claimAvailability(true));
    }
    availabilitySleep(true);
    availabilityQuery();
    assert(!claimAvailability(true));
    assert(!claimAvailability(false));
    availabilitySleep(false);
    std::atomic<unsigned> winner{0};
    std::vector<std::thread> pool;
    for (int n = 0; n < 16; ++n)
        pool.emplace_back([&]{ if (claimAvailability(true)) ++winner; });
    for (auto &t : pool) t.join();
    assert(winner == 1);
    assert(!claimAvailability(false));
    assert(claimAvailability(true));
    assert(!claimAvailability(true));
}
"""
    with tempfile.TemporaryDirectory() as td:
        binary = Path(td) / "ready"
        subprocess.run(
            [
                "clang++",
                "-std=c++17",
                "-Wall",
                "-Wextra",
                "-Werror",
                "-fsanitize=address,undefined",
                "-x",
                "c++",
                "-",
                "-o",
                binary,
            ],
            text=True,
            input=gate + test,
            check=True,
        )
        subprocess.run([binary], check=True)
    print("PASS: boot, power, sleep, wake, repeated queries and concurrent claims")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
