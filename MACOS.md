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

Run `ssh TABLET_ALIAS 'sh -s' < scripts/photos-errors.sh` for aggregate
error counts from the last three minutes. The script prints no log text.
Use the same time window relative to login when comparing runs. The
three-minute window can span a restart. A quiet window or unavailable
log cannot confirm a repair.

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
The Photos hang was still present in this trial.

## mm diagnostic image

The mm RAM boot reached Finder and USB SSH. At the locked desktop the
device lock flag was set, the user entry count was zero, and the pending
and legacy slot flags were clear. The bookmark service reported -25308.
After a power-key wake and a confirmed interactive desktop unlock, all
four flags and counts stayed the same. A three-minute log window included a
login validation failure and a bookmark migration retry. A later window
contained three retries. The counters do not identify a password error.

On ml, Photos waited for the system library URL and
ScopedBookmarkAgent retried key migration every 60 seconds. The same error
recurred after a fresh agent started. securityd reported a login validation
failure and secd reported -25308 for class 11 on the data protection keychain.
This resembles [sheng issue 322](https://github.com/UniXNU/UniXNU-sheng/issues/322).
No credentials, library contents or keystore records are part of the patch.

Apply `armcpu-wake-once.patch` to an isolated ArmCpu 13a27d44 checkout and
`sheng-macos-mm-diagnostics.patch` to the ml board package. Set the ArmCpu
local module and the device package override together, retaining the ml NCM
and display changes. The optional sheng-macos-aks-test-stubs patch supplies
two missing process functions to the board's host test only.

- `kern.unixnu_bag_health` is read-only and requires root. It returns the
  device lock flag, user entry count, pending change flag and legacy slot
  flag. A device-wide flag cannot establish a particular user's unlock state.
- `kern.unixnu_resume_diag` reports board sleep transitions, including entry,
  lid and power wake counts. Use before and after the same sleep.
- `kern.unixnu_wake_once` defaults to zero. Root can schedule one timer
  for the next platform sleep with a delay of 15 to 120 seconds. Write zero
  to cancel. A request expires after 90 seconds awake. It uses WFI for
  that sleep to preserve the virtual timer. The watchdog tick and physical
  wake sources remain armed. No recurring wake or PSCI change is installed.

### Lab check

Save work and keep the power key accessible. Confirm the low-power return
agent accepts the mm build before a RAM trial. Check the connected USB
session first. Capture the boot time and counters. Arm one wake and request
sleep only with the test device in reach.

```sh
sysctl kern.boottime kern.unixnu_resume_diag
sudo sysctl kern.unixnu_bag_health
sudo sysctl kern.unixnu_wake_once=45 && sudo pmset sleepnow
```

After USB returns, establish a fresh SSH session and compare boot time,
entry and resume counts. Verify the timer is zero and rerun usb-status.sh.
A power-key wake, a reboot or a display-only sleep cannot confirm a timer
wake. Test an unarmed power-key and lid wake separately. The tablet may
require a physical key press if a sleep test fails.

## mn and mo

On mm a power-key wake after 281 seconds returned to the same boot. USB
SSH returned, but wireless authentication timed out. Cycling the radio
after the failure did not recover the link. A separate sleep request
recorded a keyboard activity assertion without another platform entry.
The timer stayed armed and was cancelled. The trace cannot distinguish a
press from a release.

Apply `patches/sheng-macos-keyboard-activity.patch` to the mm board for mn.
A released key or media button still reaches HID. Only a pressed key,
modifier, media usage, touchpad button or contact requests activity.
The WN8030 host suite passed 2,859 checks. Keyboard HID, service, link,
board sleep and lid suites also passed. New physical typing tests are pending.

On mn, Finder started and Wi-Fi associated before sleep. Over wired SSH
we set `sudo sysctl kern.unixnu_wifi_sleep_off=1` before the first sleep.
A single 45-second timer woke the same boot. USB returned during DarkWake.
After a wired user-activity request, the full-wake count advanced. One
radio off/on pair was followed by one successful association and no
authentication timeout. A second SSH connection over Wi-Fi confirmed
the same boot time and entry count.

A second sleep on the same mn boot used the default platform wait and
no timer. The power log recorded 8 h 40 min 30 s between sleep and wake.
One press of the power key restored the display. The operator unlocked
the desktop. A fresh wired login and a separate wireless login reported
the original boot second, two platform entries, one power-key wake and
two completed resumes. No radio cycle or manual network selection was
needed after wake. The Wi-Fi log had rotated, so this test cannot give
an association count. The tablet stayed on a PC USB port. The reported
battery level moved from 58% before sleep to 55% after unlock. This was
one connected trial. It cannot predict battery life without USB power.

For mo, also apply `patches/sheng-macos-wifi-sleep.patch`. On macOS the
board defaults to level 1. It leaves a disabled radio off and skips
MHI M3. Other targets retain level 0. To restore level 0 for this boot,
run `sudo sysctl kern.unixnu_wifi_sleep_off=0` while awake.

The mo RAM boot reached Finder, USB SSH and Wi-Fi. The initial radio
policy was 1 without any runtime write. In one 45-second WFI trial,
the USB host measured a 45.33-second gap. Wired SSH returned in DarkWake.
Following a user-activity request the resume count advanced, and the
radio log showed one successful join and no authentication timeout.
Wireless SSH reached the same boot. The low-battery agent also ran.
A long unarmed sleep on mo, lid wake and 5 GHz reliability remain open.

Run the following on the host with the patched board checkout.

```sh
python3 -B src/mac_wifi/check_sleep.py "$BOARD/package/WifiNet.cpp"
python3 -B src/mac_wifi/check_ready.py "$BOARD/package/WifiNet.cpp"
ssh sheng-usb 'sh -s' < scripts/resume-status.sh
```

The last command reads the device. Compare boot time, platform entry
count and full-wake count across a cycle. The radio summary starts at
the last off marker in the log ring. It may describe an earlier cycle
if the latest sleep had no radio transition. Verify a new connection.

### Photos launch comparison

Run `scripts/photos-remote.sh TABLET_ALIAS existing` only on a test desktop
with a single standard library. This asks Launch Services to open that
library directly. It skips a locked or unavailable desktop, an existing app, multiple visible libraries
under Pictures, a missing default library and symlinks at either path.
A launch can update normal app state. The script never creates, removes
or repairs a library.

On the unlocked mn desktop, opening the existing library explicitly
still left the Photos main thread waiting for the system library URL.
Samples during startup and again after more than a minute also found
ScopedBookmarkAgent in key migration. A normal quit request did not
close the test instance. Only that test instance was force-quit before reboot.

On mo, before launching Photos, one three-minute window reported two
bookmark migration retries, one protected read failure and one login
validation failure. The screen was locked when this window ended.
A separate sample found the bookmark agent still waiting while Photos was absent.
This does not establish library corruption. The next comparison uses
[Apple’s empty-library test](https://support.apple.com/en-ca/108793).
Keep the original system library selected for system services.

### Subsequent observations

After the long startup stall on mo, the operator reported that Photos
opened normally on the original account. A later sample no longer showed
the main-thread library wait or the bookmark migration wait. The test
account had no active desktop. There is no evidence that the account change
caused recovery. Photos was also running after the first mp restart and
showed neither wait in one sample. The initial cause remains open.

## mp Wi-Fi scan trial

Use the mo inputs with the [scan coverage patch and tests](src/mac_wifi/README.md#mp-channel-coverage).
The kernel component list stayed unchanged. The first RAM boot reached
Finder and associated on 5745 MHz. The power-saving comparison refreshed
both channel batches. During an immediate repeat the hardware scan counter
stayed at 7. The driver retained the new-link guard interval.

With wired SSH connected, switching the tablet radio off and on restored
an active interface with an IPv4 address in about one second. A wireless
session then confirmed channel 149. In a separate 45-second WFI cycle the
host measured a 45.33-second USB gap. The timer cleared, full wake completed
on user activity, and the driver recorded one join and zero authentication
timeouts after the radio came back. Both SSH paths reached the original boot.
The Photos process stayed open during this test.

A second, clean mp RAM boot cleared the temporary low-power test override.
Finder and automatic login returned with platform mode 0 and radio sleep
policy 1. The driver reported one association on 5745 MHz and no authentication
timeout in the startup log. Both USB and Wi-Fi SSH reached the new boot.

## mq power trial

Start from the mp board and apply the [power patch](patches/sheng-macos-weak-usb.patch).
Use the same patched Ath12kWifi source for the local driver override and
`ATH12K_WIFI_DIR`. The board archive reads the callback header from this
directory. Use the same USB source override and LCD profile as mp.

The macOS 27.3 kernel and RAM menu built successfully. The offline check
compared all 13 EFI files to mp. Ten were identical, including both Data
templates, the entire iPadOS payload and the macOS GPU add-on. The other
three changes were the macOS kernel, fresh device-tree entropy and the
menu build tag. The timeout and default entry stayed the same.

The [host comparison](CHARGING.md#mq-weak-usb-trial) covers battery reporting
and Wi-Fi scan scheduling. Boot, persistent storage, display, input, GPU,
wake and net charge still need device verification on mq.
