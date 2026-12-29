# Wired SSH on sheng macOS 27.3

On the 1 TB sheng test tablet, build ml exposed a CDC-NCM Ethernet link on
both RAM boots. Use the existing macOS Remote Login service over this link.
SSH still authenticates the server and user. There is no new console service.
Use a trusted USB host and a private login credential.

## What changed

- mk added `com.apple.driver.AppleUSBDeviceNCM` to the macOS prelink roots.
  The closure also gained `com.apple.driver.usb.networking`. With
  `standardMuxOnly` the controller stayed Disconnected. User-space description
  requests returned `0xe00002c1`.
- ml selects `ncmBringup` on the controller provider. The native
  IOUSBDeviceConfigurator matched and published AppleUSBNCMControl and
  AppleUSBNCMData. The original controller and USB policy remain in charge.
  The [Pad 8 Pro driver](https://github.com/lenzhang/UniXNU-xiaomipad8pro/blob/db63836ae7da5cd70731462f93905010d8fcd364/docs/drivers/usb-device-debug.md)
  is a reference for wired networking on a different SoC. This build uses
  QcomDwc3 and the stock macOS networking implementation.

## Build delta

Use an isolated [UniXNU-sheng checkout](https://github.com/UniXNU/UniXNU-sheng/tree/57c106525f340cb869d4f6f98501bc7a1fcbc054)
with the existing mj runtime, drivers, partition layout and matching files.
These steps describe the USB changes only. They do not prepare an installation.

1. In a separate copy of [QcomDwc3](https://github.com/UniXNU/QcomDwc3/tree/61dec8a73bf578217fca406339cb4948a5466fa8),
   apply `patches/sheng-macos-ncm-probe.patch`. Leave the iPadOS checkout intact.
2. Apply `patches/sheng-macos-ncm-build.patch` in the isolated board checkout.
   Export `SHENG_MACOS_NCM_DIR` pointing at the patched driver. The adapter
   selects the same source as the lab build and checks its digest.
3. Run `python3 src/mac_usb_profile.py /path/to/UniXNU` from this repo with
   [UniXNU 24d4779](https://github.com/UniXNU/UniXNU/tree/24d4779e28a6536f18d42bdcb1ea5ce8f5a09009).
   Append the emitted prelink table once to the isolated board.toml.
4. Rebuild the kernel and payload for macos-27.3-26C5035r. Check the new
   prelink closure and the ncmBringup string in the native USB object. The ml
   display changes are described in [MACOS.md](MACOS.md). Keep the same
   persistent Data volume. Use a verified RAM menu with a stock Android return
   path. The recorded image digests are specific to the lab tablet.

## Host setup

Use a Linux host or guest with USB passthrough, the kernel's cdc_ncm driver,
Python 3.11 or later and OpenBSD netcat. If the driver is missing, install
the extra modules corresponding to that host kernel. On the test guest
the tablet appeared as 05ac:1905 with a communications interface and CDC data.

1. Find the interface under the tablet's USB port in
   `/sys/bus/usb/devices/PORT/PORT:1.0/net/`. Check the driver with
   `readlink /sys/class/net/INTERFACE/device/driver`.
2. For systemd-networkd, get the interface path with
   `udevadm info --query=property --property ID_PATH --value /sys/class/net/INTERFACE`.
   Replace `@USB_PATH@` in [network.in](src/mac_usb/network.in) with that
   exact value. Install the result as `/etc/systemd/network/78-sheng-usb.network`
   on a dedicated unmanaged USB link. Reload networkd and confirm the match
   with `networkctl status INTERFACE`. This config enables IPv6 link-local
   only. It provides no default route, DNS, DHCP, forwarding or sharing.
   To undo, remove that file, reload networkd and reconnect the tablet.
3. Read the tablet's link-local address with `ifconfig` on the tablet.
   Identify the NCM interface in IORegistry. In the test it was en1.
   Use the address without the percent sign and interface suffix.
4. Copy [link.py](src/mac_usb/link.py) to the Linux host. In a local
   OpenSSH profile use the existing verified tablet host key and a command
   like the following. Replace each uppercase placeholder. If using a
   passthrough guest, run the helper there via an authenticated SSH hop.

```sshconfig
Host sheng-usb
    User TABLET_USER
    StrictHostKeyChecking yes
    HostKeyAlias VERIFIED_TABLET_ALIAS
    ServerAliveInterval 15
    ProxyCommand python3 /path/to/link.py USB_PORT TABLET_LINK_LOCAL_IPV6
```

The helper checks the physical port, device ID, driver and carrier. It
scopes the destination to that one interface, including after a Linux
interface rename. It cannot route to Wi-Fi. Verify the host key independently
before the first connection. Update the profile if the port or peer changes.

## Device results

Both boots reached Finder. The second recovered the link automatically
after a normal macOS restart, Android staging and a second RAM boot.
`ssh sheng-usb 'echo "$SSH_CONNECTION"'` showed both endpoints scoped to en1.
An 8 MiB random file uploaded and downloaded by SCP matched SHA-256 on the
tablet and the original bytes on the host. The USB bus negotiated 480 Mb/s.
After 828 seconds of idle sleep on ml, the power key woke the same session.
The USB link disappeared during sleep. USB re-enumerated after wake and a
new SSH connection succeeded before Wi-Fi rejoined. The driver did not
keep the previous SSH session alive. Repeated cycles, lid wake, sustained
throughput, other cables and SuperSpeed remain unverified.
The computer port still supplied less than the awake tablet consumed.

Run a live check from the repository with your SSH profile.

```sh
ssh sheng-usb 'sh -s' < scripts/usb-status.sh
```

The check requires an active NCM interface under the native controller
and both SSH endpoints on that interface. It returns an error on a
wireless session even if the USB cable is attached.

## Timer and full wake

On both mm and mn, 45-second one-shot tests disconnected the USB device
for 45.33 seconds as measured by the host controller. The platform entry
count increased, the boot time stayed constant, and the timer returned
to zero. A new wired SSH session reached the background wake. A two-second
`caffeinate -u` request promoted it to full wake. The screen lock remained
active. The timer has no role in a normal unarmed power-key wake.
On mn a separate unarmed sleep lasted over eight hours. The host
observed USB disconnect and return about 31,219 seconds apart. After a
power-key wake, wired and wireless SSH both reached the same boot. The
mo image repeated the 45-second timed test with its default radio policy.
See [the radio comparison](MACOS.md#mn-and-mo) for the exact scope.
