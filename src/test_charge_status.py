# SPDX-License-Identifier: BSD-2-Clause-Patent
from pathlib import Path
import subprocess
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "charge-status.sh"
SAMPLE = """battery: cyc=45 pct=67 ma=-572 mv=4045
battery-raw: cur=572000 g1=3077000/4534000 g2=3030000/4607000
charger: on=1 type=1 adap=1 mv=4935 ma=450 icl=500 max=500 st=1 w=33
charger-thermal: fault=0
"""


class ChargeStatus(unittest.TestCase):
    def report(self, data=SAMPLE, expected=0):
        run = subprocess.run([SCRIPT, "--stdin"], input=data, capture_output=True, text=True)
        self.assertEqual(run.returncode, expected, run.stdout + run.stderr)
        return run.stdout

    def test_firmware_charging_with_net_drain(self):
        line = self.report()
        for token in ("flow=discharge", "net=-572mA", "2.22W", "6107.0mAh", "limit=500mA"):
            self.assertIn(token, line)
        self.assertNotIn("33W", line)

    def test_pd_and_flow(self):
        data = SAMPLE.replace("adap=1", "adap=6").replace("ma=-572", "ma=812").replace(
            "cur=572000", "cur=-812999"
        )
        self.assertIn("flow=charge", self.report(data))
        self.assertIn("adapter=6", self.report(data))

    def test_invalid_snapshot(self):
        for data in ("", SAMPLE * 2, SAMPLE.replace("572000", "-999999"),
                     SAMPLE.replace("ma=-572", "ma=0"), SAMPLE.replace("mv=4935", "mv=-1")):
            self.report(data, expected=2)

    def test_offline_and_near_zero(self):
        data = SAMPLE.replace("on=1", "on=0").replace("-572", "-30").replace("572000", "30000")
        line = self.report(data)
        self.assertIn("near-zero", line)
        self.assertIn("input=offline", line)
        self.assertNotIn("2.22W", line)
