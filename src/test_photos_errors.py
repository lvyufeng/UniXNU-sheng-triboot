# SPDX-License-Identifier: BSD-2-Clause-Patent
from pathlib import Path
import subprocess
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/photos-errors.sh"


def probe(lines, result=0):
    body = SCRIPT.read_text().replace("/usr/bin/log show", "sample_log show")
    shim = """
uname() { echo Darwin; }
id() { echo 501; }
sysctl() { echo 'sheng-os=73 build-tag=mm'; }
sample_log() {
    cat
    return %d
}
""" % result
    return subprocess.run(["sh", "-c", shim + body], input=lines, text=True,
                          capture_output=True, timeout=5)


class PhotosErrors(unittest.TestCase):
    def test_aggregate(self):
        run = probe("""
ScopedBookmarkAgent[1:0] _migrateAgentKey errSecInteractionNotAllowed private-path
ScopedBookmarkAgent[1:1] _fetchDataProtectionAgentKey -25308 private-path
secd[2:0] SecDbMetadataKeyStore -25308 private-path
secd[2:1] error -25291 private-path
securityd[3:0] dp_login failed to validate to keybag private-path
other[4:0] SecDbMetadataKeyStore -25308 private-path
""")
        self.assertEqual(run.returncode, 0)
        self.assertEqual(run.stdout.strip(),
                         "window_seconds=180 migration_retries=1 protected_read_errors=1 "
                         "metadata_errors=1 unavailable=1 login_errors=1")
        self.assertNotIn("private-path", run.stderr)

    def test_unavailable_not_quiet(self):
        quiet = probe("")
        self.assertEqual(quiet.returncode, 0)
        self.assertIn("migration_retries=0", quiet.stdout)
        failed = probe("private-path", 1)
        self.assertEqual(failed.returncode, 1)
        self.assertEqual(failed.stdout, "log_unavailable\n")
