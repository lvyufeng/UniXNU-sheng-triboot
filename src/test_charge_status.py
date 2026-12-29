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

    def test_gauge_units_near_empty(self):
        for factor in (1, 1000):
            for left in (0, 99, 100, 101):
                data = SAMPLE.replace("pct=67", "pct=" + str(round(left/90)))
                data = data.replace("3077000/4534000", f"{(left//2)*factor}/{4500*factor}")
                data = data.replace("3030000/4607000", f"{(left-left//2)*factor}/{4500*factor}")
                self.assertIn(f"gauges={left}.0mAh", self.report(data))
        mixed = SAMPLE.replace("3077000/4534000", "3077/4534")
        self.assertNotIn("gauges=", self.report(mixed))

    def test_pd_and_flow(self):
        data = SAMPLE.replace("adap=1", "adap=6").replace("ma=-572", "ma=812").replace(
            "cur=572000", "cur=-812999"
        )
        self.assertIn("flow=charge", self.report(data))
        self.assertIn("adapter=6", self.report(data))

    def test_invalid_snapshot(self):
        for data in ("", SAMPLE * 2, SAMPLE.replace("572000", "-999999"),
                     SAMPLE.replace("cyc=45", "cyc=0"), SAMPLE.replace("on=1", "on=0 on=1"),
                     SAMPLE.replace("ma=-572", "ma=0"), SAMPLE.replace("mv=4935", "mv=-1")):
            self.report(data, expected=2)

    def test_offline_and_near_zero(self):
        data = SAMPLE.replace("on=1", "on=0").replace("-572", "-30").replace("572000", "30000")
        line = self.report(data)
        self.assertIn("near-zero", line)
        self.assertIn("input=offline", line)
        self.assertNotIn("2.22W", line)

    def test_watch_rejects_invalid_duration(self):
        for bad in ("0", "-2", "7201", "3.5", "1;echo", "0004"):
            result = subprocess.run([SCRIPT, "--watch", bad], capture_output=True, timeout=5)
            self.assertEqual(result.returncode, 2)

    def test_watch_resume_filters_stale_cycles(self):
        import os
        import tempfile
        with tempfile.TemporaryDirectory() as root:
            tmp = Path(root)
            def stub(name, body):
                target = tmp / name
                target.write_text("#!/bin/sh\n" + body + "\n")
                target.chmod(0o700)
            stub("date", "head -1 times; sed '1d' times >next; mv next times")
            stub("sleep", "true")
            stub("sysctl", """
if [ "$2" = kern.unixnu_cpufreq ]; then echo 'busy=1 panel_off=1'; exit; fi
head -1 cycles
sed '1d' cycles >next
mv next cycles
cat details
""")
            (tmp / "times").write_text("100\n100\n105\n350\n355\n361\n")
            first, details = SAMPLE.split("\n", 1)
            (tmp / "cycles").write_text((first + "\n") * 3 + first.replace("cyc=45", "cyc=46") + "\n")
            (tmp / "details").write_text(details)
            result = subprocess.run([SCRIPT, "--watch", "260"], cwd=tmp, text=True,
                                    env=dict(os.environ, PATH=root + ":/bin:/usr/bin"),
                                    capture_output=True, check=True, timeout=5)
            lines = result.stdout.splitlines()
            self.assertEqual(len(lines), 2)
            self.assertTrue(lines[0].startswith("100 panel_off=1 cycle=45 "))
            self.assertTrue(lines[1].startswith("355 panel_off=1 cycle=46 "))
