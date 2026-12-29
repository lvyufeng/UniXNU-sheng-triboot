# UniXNU-sheng-triboot

Experimental triple boot for the Xiaomi Pad 6S Pro 12.4 (sheng, SM8550).
[中文说明](README.zh-CN.md)

This repository contains source tools, tests and patches for a 1 TB test tablet.
It does not contain system images, credentials, firmware or a turnkey installer.
Do not flash a RAM menu to boot. The Android return path assumes a stock boot
chain. A wrong layout or image can destroy data or prevent the tablet from booting.

| Target | Evidence on this tablet |
| --- | --- |
| HyperOS OS3.0.306.0.WNXCNXM | Stock boot and ADB used for staging. Other ROMs require new kernel and recovery checks. |
| iPadOS 27.0.1 (24A446) | Desktop, touch, rotation and GPU wallpaper observed in trials. Portrait widget corners and glass artifacts remain. |
| macOS 27.3 (26C5035r) | Home directory survived reboot. Cover keyboard and trackpad worked. Two mh boots reached Wi-Fi and SSH before GUI login. Two ml boots reached [wired SSH](USB.md) and reported zero top inset. Both SSH paths returned after [an overnight power-key wake on mn and a timed wake on mo](MACOS.md#mn-and-mo). The [mp scan trial](src/mac_wifi/README.md#mp-channel-coverage) rejoined channel 149 after a radio cycle and timed wake. Photos recovered on mo. Its initial stall remains unexplained. |
| T8 combined selector | Offline only. 57 emulated paths and 1,208 key intervals checked. Physical selection and recovery still need validation. |

## Host checks

Use Python 3.11+ and a C compiler. Run from the repository root.
The first command needs no device, images or network.

```sh
./scripts/check.sh
```

To test the standalone mh Wi-Fi change, use a clean, disposable checkout.
The driver posts availability once the framework has queried it and the
interface is ready. The gate resets on wake. No network names or passwords
are built in. This test exercises code from the patched source.

```sh
git clone https://github.com/UniXNU/UniXNU-sheng.git ../sheng-wifi-check
git -C ../sheng-wifi-check checkout --detach 68e4e530477c6629341bcb4603cd3306bd337d9f
git -C ../sheng-wifi-check apply "$PWD/patches/sheng-macos-wifi-ready.patch"
./scripts/check.sh ../sheng-wifi-check
```

See [Wi-Fi diagnostics](src/mac_wifi/README.md). For device builds select the
local Ath12kWifi driver with both ATH12K_WIFI_DIR and the UniXNU local module
override. A passing host test alone does not prove a running image uses it.
The other macOS patches include independent display experiments. Do not
apply the entire directory as a series.

See [macOS trials and Photos diagnostics](MACOS.md) for the mh and mi comparison.

## Architecture and inputs

* The physical space remaining after fixed partitions is split approximately
  2:1:1 for macOS, iPadOS and Android. The two Apple systems have separate
  Data storage. Filesystem capacity differs from partition size.
* See src/capacity_plan.py for layout constraints, src/roots.py for the
  sibling UniXNU-sheng policy files and src/rollback.py for stock checks.
  Use your own verified inputs. Keep your own backup outside the tablet.
* src/ram_menu.py prepares temporary menu inputs. src/menu_launcher.py
  combines a stock Android kernel with a selector and an existing RAM menu.
  src/ram_fastboot.py pins specific trial images and device checks.
  A digest mismatch must be investigated before testing.
* Packaging requires matching external UniXNU-core tools, signed board
  firmware, OS payloads, selector sources and the original stock archive.
  Host integration tests also use generated headers and upstream drivers.
  For an existing combined output directory, install Unicorn in an isolated
  Python environment and run
  `python3 src/check_menu_selector.py OUTPUT --timing`.
  This does not exercise physical buttons, charger boot or Android recovery.

## Credits and license

BSD-2-Clause-Patent for original contributions. Upstream files and changes
retain their original notices. See [LICENSE](LICENSE) and [selector credits](NOTICE.md).
Thanks to [UniXNU](https://github.com/UniXNU), [mccding's sheng selector and packaging reference](https://github.com/mccding/UniXNU-xiaomipad6spro/tree/242116d15b6a59a606b51a2c4f05ef2c7b4d0ddd),
lenzhang and ALXP-DANIEL. This is an independent experimental project.

See [power measurements](CHARGING.md) for the read-only current check and its limits.
The [mq trial](CHARGING.md#mq-weak-usb-trial) corrects near-empty gauge units
and low-battery flags on a draining USB data port. It also reduces repeat
Wi-Fi scans in a host replay. Hardware power measurements are pending.
