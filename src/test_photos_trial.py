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
pgrep() { [ "$1" = "-u" ]; }
open() { printf '%s\\n' "$@"; exit 0; }
exit_if_missing_open() { exit 8; }
"""


class LibraryLaunch(unittest.TestCase):
    def probe(self, home, mode):
        # Stop before any real process sampling or attempts to quit.
        source, _ = SCRIPT.read_text().split("\nsleep 12\n", 1)
        return subprocess.run(
            ["/bin/sh", "-c", STUBS + source + "\nexit_if_missing_open"],
            env={"HOME": str(home), "SHENG_PHOTOS_OPEN": mode},
            capture_output=True, text=True,
        )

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
