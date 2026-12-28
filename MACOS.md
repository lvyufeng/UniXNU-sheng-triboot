# macOS 27.3 diagnostic builds

## mh and mi

Both use the same Data area, GPU add-on, network readiness change and
login service policy. Keep the existing device identity and login credentials.
The test does not initialize Data, change the login password or rebuild the library.

On mh, Photos waited for the system library URL via photolibraryd.
ScopedBookmarkAgent repeatedly waited in its migration routine.
The logs included error -25308. The wait continued after closing Photos.
This identifies the wait chain. It does not prove that a component update
will fix it.

The mi trial changes two inputs together, relative to mh.

1. Apply only the package/KeyStoreProbe.cpp change from
   [UniXNU-sheng e342411](https://github.com/UniXNU/UniXNU-sheng/commit/e342411498d96b2056e70bae8bcc5d041bda0e7a)
   to the local device package.
2. Select [AppleKeyStoreState 25b0619](https://github.com/UniXNU/AppleKeyStoreState/tree/25b0619fcd700be9e3d0289c7a6b7404a6f69df5)
   with the additional UniXNU option
   `--local-module "driver:AppleKeyStoreState=$CHECKOUT"` for tree, kernel and payload.
   Verify the generated tree points to this checkout before packaging.

The profile in src/mac_panel.py uses the m9 menu as a baseline. The only
changed files in its EFI volume are the macOS kernel, the associated
device tree and the menu configuration. The expected hashes identify the
specific local trials. Other hardware and rebuilds may have different hashes.

## Verification

Run `ssh TABLET_ALIAS 'sh -s' < scripts/photos-status.sh` from this directory
after desktop login and again after launching Photos. Use an already trusted
connection. The script samples the current user's processes and prints
only known wait indicators. It does not open a library or print stack traces.
An absent process or unavailable sample does not mean success. Verify that
the main window responds and the app quits normally before reporting a fix.

## Optional automatic login on a lab tablet

Anyone who starts macOS can use the selected account. Leave automatic login
off for shared devices or accounts with personal data. The image and menu
do not enable it. This is a per-installation setting on the macOS Data volume.
Use [Users & Groups](https://support.apple.com/102316) on the tablet.
Do not disable FileVault to run this test.

Check the setting on the tablet with `sysadminctl -autologin status`.
On mi, a plain SSH context could not reach SessionAgent and reported
error 22. A loginwindow preference alone did not prove success. Running
the system utility in the active graphical user's launchd context succeeded.
Keep passwords out of command arguments, scripts and build artifacts.
After a restart, verify the console owner and Finder before interacting
with the login screen. This check does not change wake authentication,
SSH authentication or boot menu selection.

On the second mi boot the console owner matched the selected account,
Finder and Dock were running, and SSH was available over Wi-Fi.

## mj and Photos

The mj trial reuses the complete mi kernel and device tree. It requests
per-user state reporting instead of the compatibility "not found" answer.
It removes two optional boot log flags to fit the menu. The boot arguments
total 998 bytes. Only the EFI menu file changed. Automatic login and SSH
worked, and runtime telemetry confirmed the requested mode. Photos still
waited for the library URL, the bookmark agent still waited during
migration, and the OS logged -25308. Do not treat this as a Photos fix.

For an unattended lab check with an existing SSH alias, run
`scripts/photos-remote.sh TABLET_ALIAS`. The script requires the active
desktop account on the macOS target. It skips an existing Photos instance.
It asks only its newly opened background instance to quit normally.
It does not force termination. A visible prompt or an app that remains
active needs separate inspection. No account or gallery reset is involved.

## mk and ml

[Wired SSH](USB.md) worked on ml. The tablet used macOS Remote Login over
USB Ethernet and kept its Wi-Fi service. The power guard accepts both builds.

The ml bezel experiment follows [sheng PR 302](https://github.com/UniXNU/UniXNU-sheng/pull/302).
Apply sheng-macos-unobstructed.patch to the baseline, then sheng-macos-bezel.patch.
It removes the two camera housing and rounded display attributes and sets
artwork-device-subtype to zero. On mk the main screen reported a top inset
of 41 points and a 59-point gap between the menu areas. On both ml boots
the top inset and auxiliary widths were zero at the same 1524 by 1016 points.
Visual confirmation and rotated full-screen behavior are still pending.
The Photos hang remains open.
