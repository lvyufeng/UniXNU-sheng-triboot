# SPDX-License-Identifier: BSD-2-Clause-Patent
from pathlib import Path
import subprocess
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "scripts/photos-trial.sh"
STUBS = """
id() { echo 501; }
uname() { echo Darwin; }
stat() { echo 501; }
sysctl() { echo sheng-os=73; }
ioreg() {
    [ "$SESSION" != missing ] || return 0
    echo '"IOConsoleUsers"=({"kCGSSessionOnConsoleKey"=Yes})'
    [ "$SESSION" != locked ] || echo '"CGSSessionScreenIsLocked"=Yes'
    [ "$SESSION" != failed ]
}
pgrep() { [ "$1" = "-u" ]; }
open() { printf '%s\\n' "$@"; exit 0; }
exit_if_missing_open() { exit 8; }
"""


class LibraryLaunch(unittest.TestCase):
    def probe(self, home, mode, session="unlocked"):
        # Stop before any real process sampling or attempts to quit.
        source, _ = SCRIPT.read_text().split("\nsleep 12\n", 1)
        return subprocess.run(
            ["/bin/sh", "-c", STUBS + source + "\nexit_if_missing_open"],
            env={"HOME": str(home), "SHENG_PHOTOS_OPEN": mode, "SESSION": session},
            capture_output=True, text=True,
        )

    def test_session_required(self):
        with tempfile.TemporaryDirectory() as home:
            for state in ("locked", "missing", "failed"):
                with self.subTest(state=state):
                    run = self.probe(home, "default", state)
                    self.assertEqual(run.returncode, 2)
                    self.assertIn("skipping Photos", run.stdout)
                    self.assertNotIn("IOConsoleUsers", run.stdout + run.stderr)

    def test_standard_only(self):
        with tempfile.TemporaryDirectory() as home:
            root = Path(home) / "Pictures"
            root.mkdir()
            library = root / "Photos Library.photoslibrary"
            self.assertEqual(self.probe(home, "default").stdout.splitlines(),
                             ["-gj", "-a", "Photos"])
            self.assertEqual(self.probe(home, "existing").returncode, 2)
            self.assertFalse(library.exists())
            library.mkdir()
            self.assertEqual(self.probe(home, "existing").stdout.splitlines(),
                             ["-gj", "-a", "Photos", str(library)])
            other = root / "Other.photoslibrary"
            other.mkdir()
            self.assertEqual(self.probe(home, "existing").returncode, 2)
            library.rmdir()
            library.symlink_to(home)
            other.rmdir()
            self.assertEqual(self.probe(home, "existing").returncode, 2)
            self.assertEqual(self.probe(home, "invalid").returncode, 2)
