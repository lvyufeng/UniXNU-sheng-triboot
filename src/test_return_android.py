# SPDX-License-Identifier: BSD-2-Clause-Patent
from pathlib import Path
import plistlib
import subprocess
import unittest

BASE = Path(__file__).resolve().parents[1] / "macos"


class PowerReturn(unittest.TestCase):
    def decide(self, pct=15, ma=-105, cycle=123, online=1, damaged=False, **kwargs):
        args = dict(age=60, last=122, same=1, prev="warn", cooldown=0)
        args.update(kwargs)
        cmd = ["awk"]
        for k, v in args.items():
            cmd.extend(["-v", f"{k}={v}"])
        cmd.extend(["-f", BASE / "power-policy.awk"])
        data = (f"battery: st=4 pct={pct} mv=3665 ma={ma} cyc={cycle}\n"
                f"battery-raw: g1={pct*40000}/4000000 g2={pct*50000}/5000000 cur={-1000*ma}\n"
                f"charger: on={online} adap=1 st=1\n")
        if damaged:
            data = data.replace("g1=", "unknown=")
        run = subprocess.run(cmd, input=data, text=True, capture_output=True)
        self.assertEqual(run.returncode, 2 if damaged else 0, run.stderr)
        return run.stdout.split()[0] if run.stdout else None

    def test_two_low_readings(self):
        self.assertEqual(self.decide(prev="idle"), "warn")
        self.assertEqual(self.decide(), "restart")
        self.assertEqual(self.decide(pct=8, online=0), "restart")
        self.assertEqual(self.decide(pct=0), "restart")

    def test_charge_cancels_restart(self):
        for ma in (0, 562):
            self.assertEqual(self.decide(ma=ma), "idle")
        self.assertEqual(self.decide(pct=16), "idle")
        self.assertEqual(self.decide(pct=66), "idle")

    def test_stale_and_rebooted(self):
        self.assertEqual(self.decide(cycle=122), "wait")
        self.assertEqual(self.decide(age=10), "wait")
        self.assertEqual(self.decide(age=220), "warn")
        self.assertEqual(self.decide(age=-2), "warn")
        self.assertEqual(self.decide(same=0), "warn")
        self.assertEqual(self.decide(cycle=1), "warn")
        self.assertIsNone(self.decide(damaged=True))
        self.assertEqual(self.decide(cooldown=520), "cooldown")

    def test_agent(self):
        p = next(BASE.glob("*.plist"))
        config = plistlib.loads(p.read_bytes())
        self.assertEqual(config["Label"], p.stem)
        self.assertEqual(config["StartInterval"], 60)
        self.assertTrue(config["RunAtLoad"])
        script = BASE / "return-to-android.sh"
        self.assertIn(script.name, config["ProgramArguments"][-1])
        subprocess.run(["/bin/sh", "-n", script], check=True)

    def test_agent_sequence_with_stubbed_os(self):
        import os
        import tempfile

        # The actual notification/restart tool is never invoked by the test.
        with tempfile.TemporaryDirectory() as root:
            dest = Path(root) / "Library/Application Support/ShengPower"
            dest.mkdir(parents=True)
            (dest / "power-policy.awk").write_bytes((BASE / "power-policy.awk").read_bytes())
            script = (BASE / "return-to-android.sh").read_text()
            prefix = r"""
uname() { echo Darwin; }
id() { echo 501; }
stat() { echo 501; }
date() { echo "$NOW"; }
sysctl() {
    case "$2" in
        kern.bootargs) echo "sheng-os=73 data-persist=2 build-tag=$TAG" ;;
        kern.bootsessionuuid) echo 00000000-0000-0000-0000-000000000000 ;;
        kern.unixnu_charger_diag)
            echo "battery: st=4 pct=12 mv=3710 ma=$MA cyc=$CYCLE"
            echo "battery-raw: cur=$((-1000*MA)) g1=600000/5000000 g2=600000/5000000" ;;
        *) exit 2 ;;
    esac
}
fake_event() { echo "$2" >>requests; }
"""
            script = script.replace("osascript", "fake_event")
            def run(now, cycle, current=-122, tag="mj"):
                env = dict(os.environ, HOME=root, NOW=str(now), CYCLE=str(cycle),
                           MA=str(current), TAG=tag)
                return subprocess.run(["/bin/sh", "-c", prefix + script], env=env).returncode

            self.assertEqual(run(100, 1, tag="unknown"), 2)
            self.assertFalse((dest / "requests").exists())
            self.assertEqual(run(100, 1, tag="mr"), 2)
            self.assertEqual(run(100, 1, tag="mk"), 0)
            self.assertEqual(run(160, 2, current=350, tag="ml"), 0)
            self.assertEqual(run(220, 3, tag="mn"), 0)
            self.assertEqual(run(280, 3, tag="mo"), 0)
            self.assertEqual(run(340, 4, tag="mp"), 0)
            self.assertEqual(run(400, 5, tag="mq"), 0)
            events = (dest / "requests").read_text()
            self.assertEqual(events.count("display notification"), 2)
            self.assertEqual(events.count("to restart"), 1)
            self.assertIn("cooldown", (dest / "status").read_text())
