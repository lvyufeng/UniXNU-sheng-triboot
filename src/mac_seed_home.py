# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Check an offline sheng installation template without reading login records."""

import os
from pathlib import Path
import plistlib
import re
import stat
import subprocess
import tempfile
from xml.parsers.expat import ExpatError

from capacity_plan import require

SHENG_KEYBOARD = "163-5593-0"  # Decimal HID product, vendor, country.
ANSI = 40
KEYBOARD_OPTION = f"--keyboard-type {SHENG_KEYBOARD}={ANSI}"


def check_short_name(name):
    require(
        bool(re.fullmatch(r"[A-Za-z_][A-Za-z0-9_.-]{0,31}", name))
        and name.lower() not in ("root", "daemon", "nobody"),
        "invalid local short name",
    )


def check_home(root, name):
    """Check the files produced by the UniXNU single-user seed builder."""
    check_short_name(name)
    users = root / "Users"
    db = root / "private/var/db"
    for directory in (users, root / "private", root / "private/var", db):
        require(
            stat.S_ISDIR(directory.lstat().st_mode), "unexpected template directory"
        )
    homes = {p.name for p in users.iterdir()} - {"Shared", ".localized"}
    require(homes == {name}, "expected one matching home directory")
    home = users / name
    for path, kind, owner, mode in (
        (db / ".AppleSetupDone", stat.S_ISREG, (0, 0), 0o644),
        (home, stat.S_ISDIR, (501, 20), 0o750),
        (home / ".skipbuddy", stat.S_ISREG, (501, 20), None),
    ):
        s = path.lstat()
        require(kind(s.st_mode), "unexpected marker or home type")
        require((s.st_uid, s.st_gid) == owner, "wrong installation owner")
        if mode is not None:
            require(stat.S_IMODE(s.st_mode) == mode, "wrong installation permissions")


def check_keyboard(root):
    """Only validate the original cover in a freshly generated Data template."""
    prefs = root / "Library/Preferences"
    path = prefs / "com.apple.keyboardtype.plist"
    try:
        for parent in (root / "Library", prefs):
            require(
                stat.S_ISDIR(parent.lstat().st_mode), "unexpected preferences directory"
            )
        info = path.lstat()
    except FileNotFoundError as exc:
        raise ValueError(
            f"missing keyboard plist in new seed, use {KEYBOARD_OPTION}"
        ) from exc
    require(stat.S_ISREG(info.st_mode), "unexpected keyboard plist type")
    require((info.st_uid, info.st_gid) == (0, 0), "wrong keyboard plist owner")
    require(stat.S_IMODE(info.st_mode) == 0o644, "wrong keyboard plist permissions")
    require(0 < info.st_size <= 1 << 20, "unexpected keyboard plist size")
    try:
        prefs_data = plistlib.loads(path.read_bytes())
    except (plistlib.InvalidFileException, ValueError, ExpatError) as exc:
        raise ValueError("invalid keyboard plist") from exc
    types = prefs_data.get("keyboardtype") if isinstance(prefs_data, dict) else None
    layout = types.get(SHENG_KEYBOARD) if isinstance(types, dict) else None
    require(
        type(layout) is int and layout == ANSI,
        f"missing Xiaomi Keyboard ANSI preset in new seed, use {KEYBOARD_OPTION}",
    )


def verify_home(parent, logical, regions, name, *, verify_sheng_keyboard=False):
    """Mount a private sparse copy of a digest-checked template on the build Mac."""
    check_short_name(name)
    folder = Path(tempfile.mkdtemp(prefix="check-home-", dir=parent)).resolve()
    image = folder / "seed.dmg"
    mount = folder / "check"
    tool = "/usr/sbin/diskutil"
    try:
        with image.open("xb") as out:
            os.fchmod(out.fileno(), 0o600)
            out.truncate(logical)
            for start, data in regions:
                out.seek(start)
                out.write(data)
        mount.mkdir(mode=0o700)
        info = subprocess.check_output(
            [
                tool,
                "image",
                "attach",
                "--readOnly",
                "--nobrowse",
                "--mountOptions",
                "owners,noexec,nodev,nosuid",
                "--plist",
                "--mountPoint",
                mount,
                image,
            ],
            stdin=subprocess.DEVNULL,
        )
        mounted = [
            v for v in plistlib.loads(info)["system-entities"] if v.get("mount-point")
        ]
        require(
            len(mounted) == 1
            and mounted[0].get("filesystem-type") == "apfs"
            and mount.samefile(mounted[0]["mount-point"])
            and mount.is_mount()
            and os.statvfs(mount).f_flag & os.ST_RDONLY,
            "expected one read-only APFS template",
        )
        check_home(mount, name)
        if verify_sheng_keyboard:
            check_keyboard(mount)
    finally:
        # Never walk a mount after a failed eject. Keep the private copy on error.
        if mount.is_mount():
            subprocess.run(
                [tool, "eject", mount],
                check=True,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
            )
        require(not mount.is_mount(), "template still mounted")
        if mount.exists():
            mount.rmdir()
        image.unlink(missing_ok=True)
        folder.rmdir()
