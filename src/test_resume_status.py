# SPDX-License-Identifier: BSD-2-Clause-Patent
from pathlib import Path
import subprocess
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "scripts/resume-status.sh"


def probe(log, result=0):
    prelude = """
sysctl() {
    case "$2" in
        kern.bootargs) echo "sheng-os=73 build-tag=mn";;
        kern.unixnu_wifi_log) cat; return %d;;
        *) echo counters;;
    esac
}
ifconfig() { echo "status: active"; }
""" % result
    return subprocess.run(["sh", "-c", prelude + SCRIPT.read_text()],
                          text=True, input=log, capture_output=True)


class ResumeStatus(unittest.TestCase):
    def test_last_cycle_only(self):
        cycle = "wifi-net: radio off for sleep\nwifi-net: radio on after sleep\n"
        event = "wlan0: authentication with private-peer timed out\n"
        link = "wlan0: associated\nwifi-net: join finished: 0\n"
        run = probe(cycle + event + cycle + link)
        self.assertEqual(run.returncode, 0)
        self.assertNotIn("private-peer", run.stdout)
        self.assertIn("radio_on=1 associations=1 joins_ok=1 timeouts=0", run.stdout)
        run = probe(cycle + link + cycle + event)
        self.assertNotIn("private-peer", run.stdout)
        self.assertIn("radio_on=1 associations=0 joins_ok=0 timeouts=1", run.stdout)

    def test_incomplete(self):
        self.assertIn("no sleep boundary", probe("wlan0: associated").stdout)
        self.assertIn("radio_on=0", probe("radio off for sleep").stdout)
        self.assertNotEqual(probe("wlan0: associated", 1).returncode, 0)
