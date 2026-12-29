# Measuring power on macOS

Run `ssh TABLET_ALIAS 'sh -s' < scripts/charge-status.sh` with an existing
trusted SSH configuration. The script reads driver telemetry. It does not
change the port, battery or thermal settings. Use several distinct cycle
numbers after the adapter settles. Do not mix data from before and after
a cable change.

- Input watts use the observed USB millivolts and milliamps. A charger
  rating, current limit or maximum power field is not a measurement.
- Positive battery current means net charge. Negative means net drain.
  The script treats values within 50 mA of zero as inconclusive. Check
  the sum of the two remaining-capacity gauges over a longer interval.
- The adapter field is the battery manager's adapter type. The USB type
  alone can remain 1 on a PD supply. A fault or a missing reading needs
  investigation before using a sample.

## Observations on one mj boot

A standard PC data port reported adapter 1, 500 mA input limit and about
4.95 V at 450 mA (2.2 W). With the screen on, net battery current was
roughly -500 to -630 mA. After display sleep, while the CPU remained
awake, readings settled around -120 to -160 mA. A temporary low-power
mode test did not reverse the drain. The previous mode was restored.
The driver reported no thermal fault or configured charge limit.

Do not increase the input current by overriding USB port detection.
A different power source must be measured separately. These readings
do not establish the behavior of a dedicated charger or USB PD supply.
See [USB-IF power rules](https://compliance.usb.org/index.asp?Format=Standard&UpdateFile=Policies)
and the [Xiaomi device FAQ](https://www.mi.com/global/support/faq/details/KA-118747/).

## Measuring a sleep interval

Run the following on the tablet if a network interruption is expected.
The optional watcher exits after the requested elapsed time, rounded up to
a sampling interval. It creates no power assertion or scheduled wake.

```sh
./scripts/charge-status.sh --watch 1800
```

It samples every five seconds and reports a new battery-manager cycle
only once. Each line starts with Unix time and the display state. Display
standby alone does not imply system sleep. Confirm sleep and wake timestamps
with `pmset -g log`. A long sample gap alone is not proof of sleep.

Compare the last remaining-capacity sum before sleep and the first fresh
one after wake. Use the same power source, adapter type and limit. The
difference includes the sleep and wake transitions and any delay before
the first new reading. A small difference can reflect gauge rounding.
The current listed after wake measures the awake tablet only.

### Sleep and wake on the same PC port

The first 292-second idle sleep showed 67% at both transitions. A second
304-second idle sleep showed 66% at both transitions. Both events were
reported as AC. On the second cycle, the last snapshot at sleep entry
(cycle 134) was 6068 mAh. The first reading available over SSH, 25 seconds
after wake (cycle 146), was 6052 mAh. Adapter 1 and the 500 mA limit were
unchanged. The combined interval lost 16 mAh. That is not an isolated
measurement of sleep current. The post-wake reading was -1317 mA and
display standby later reduced net discharge to -151 mA. For finer timing,
start the watcher locally before sleep instead of waiting for Wi-Fi.

## Optional low-battery return to Android

The agent accepts m9 through mq. The mq image retains the same RAM-only
menu and Android reboot path as mp. Its first device test is pending.
Verify that an ordinary restart boots stock Android before using the agent. Do not install this policy
if your boot menu automatically selects macOS after restart. Check the
fallback again before adding future build tags.

Run `sh macos/install.sh` on the tablet as the logged-in desktop user.
This installs a per-user LaunchAgent and two small files under
`~/Library/Application Support/ShengPower`. No credentials or administrator
service are used. The agent starts on GUI login and samples once a minute
while awake. It does not wake a sleeping tablet.

At 15% or less and negative net current, the first valid reading requests
a notification. A second fresh reading in the same session, 30 to 210 seconds
later, requests an ordinary restart through System Events. A weak computer
port can qualify. A positive or zero net reading cancels the pending restart.
A blocked restart has a ten-minute cooldown. Save work on the first alert.
Applications can block logout. A connected power source is still required to
charge in Android. This agent does not run in iPadOS, Android or recovery.

Read the last decision and stop the agent with the following commands.
Remove the second line if you only need to check the current state.

```sh
cat "$HOME/Library/Application Support/ShengPower/status"
launchctl bootout "gui/$(id -u)/org.unixnu.sheng.return-to-android"
```

For permanent removal, move the plist out of `~/Library/LaunchAgents`
after bootout, then move the ShengPower folder out of Application Support.

## mq weak USB trial

Apply [the board patch](patches/sheng-macos-weak-usb.patch) after the
[mp scan changes](src/mac_wifi/README.md#mp-channel-coverage). It leaves
current limits, charge control, temperature thresholds and USB roles alone.

For the host tests on UniXNU-sheng at `57c1065`, apply these patches from
this repository in the following order. Set `TRIBOOT` to its absolute path.

```sh
for name in wifi-ready wifi-sleep scan-coverage weak-usb; do
  git -C "$BOARD" apply "$TRIBOOT/patches/sheng-macos-$name.patch" || exit 1
done
```

### Battery reporting

The old code selected the gauge units from remaining capacity. A pair of
gauges with 9,000,000 µAh at full charge and 100,000 µAh left could report
100,000 mAh. The driver now selects units from the full scales. Both
must be positive and agree on the unit. Invalid gauges fall back to the
battery properties. A valid empty reading publishes zero. The read-only
status script uses the same full-scale test and omits mixed-unit totals.

A standard data port remains connected when the pack supplies more than
50 mA. The battery driver now reports the 10% warning and 2% critical
flags in that case. Neither flag requests a restart. The optional desktop
agent has a separate 15% policy. Test these thresholds on the host with
the scripted firmware. There is no need to deplete a real battery.

### Repeat scans

Two consecutive refreshes, at most 30 seconds apart, must report adapter 1,
a positive input limit of at most 500 mA and net battery current below
−50 mA. This temporarily extends the macOS cache window for covered
channels from 20 to 45 seconds for unnamed requests. The hint expires
after 30 seconds without a fresh reading. Sleep, wake, loss of the DSP
transport or a nonqualifying sample clears it. The existing rules for
named requests, missing channels, joins, disconnected links and explicit
power saving still apply.

Run these checks with the patched device checkout in `BOARD`.

```sh
python3 -B "$BOARD/scripts/check-battery-host.py"
python3 -B "$BOARD/scripts/check-wifi-scan-policy-host.py"
./scripts/check.sh "$BOARD"
```

The host replay uses a settled link and one wildcard request on 5745 MHz
every five seconds for 180 seconds. All simulated scans succeed. The
36 requests required nine scans under the ordinary policy and four with
sustained drain. This measures scan decisions only.

For the device comparison, keep the same port, screen brightness and
associated channel. Compare distinct battery cycles and scan counters
with the display awake, then with only the display asleep. Treat full
system sleep as a separate interval. Confirm that new channels are
visible and that USB and Wi-Fi return after wake. These checks are pending.
