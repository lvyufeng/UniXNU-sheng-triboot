# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Create a private RamBlock source tree for a blank sheng macOS Data trial."""

import argparse
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from esp import seed
from prepare import edit
from ram_menu import require, sha

RAM = "847e7207056bd9d2b93543b43cc272fdf6ebf57d"
MAC_SEED = "94e379659ca320b0555ca0997fef2d76034e1257a45eb93eee6a6d76561af74f"
DRIVER = "ff0d0beb7d01d66326e68b4f32603de5982b4f1f74d2ae3d00e6d92976424280"
PERSIST = "090b8e97cfc056619ab8621d8f4b5e7e20025753d29f958a42a4cdaf0b832b2d"


def transform(src):
    src = edit(
        src,
        '#include "PersistOverlay.h"',
        '''#include "PersistOverlay.h"
#ifndef XNU_TARGET_OS_OSX
#error This private RamBlock build requires macOS
#endif
#include "ShengMacData.h"
#include "ShengMacSeed.h"''',
    )
    start = src.index("  // Called once, before the Data volume is mounted")
    end = src.index("  void attachStore() {", start)
    src = (
        src[:start]
        + """  // The dedicated 210 GiB sheng Data device requires a writable store.
  // Keep the original attachment lock and the direct I/O path.
"""
        + src[end:]
    )
    begin = src.index("        persist::Open result = overlayBits && stage")
    end = src.index("        native_data_persist_header =", begin)
    src = (
        src[:begin]
        + """        static_assert(kStagePages >= 2, "Two header buffers required");
        unsigned os = 0, reserve = 0, create = 0, reset = 0;
        PE_parse_boot_argn("sheng-os", &os, sizeof(os));
        PE_parse_boot_argn("log-reserve", &reserve, sizeof(reserve));
        PE_parse_boot_argn("mac-empty", &create, sizeof(create));
        const bool hasReset = PE_parse_boot_argn("data-reset", &reset, sizeof(reset));
        const shengMacData::Request request = {
          os, mode, reserve, create, hasReset, native_data_persist_gpt == 0, first, pages
        };
        persist::Open result = shengMacData::attach(
          overlay, ops, request, seedHash, kShengMacSeed, overlayBits, stage,
          []() { return native_ufs_store_gpt_check() == 0; });
        IOLog("NativeRamBlock: sheng macOS Data open=%u create=%u\\n",
              static_cast<unsigned>(result), create);
"""
        + src[end:]
    )
    start = src.index('          IOLog("NativeRamBlock: the persistent store holds')
    end = src.index("        } else if (result == persist::Open::Fresh)", start)
    src = (
        src[:start]
        + '          IOLog("NativeRamBlock: macOS Data left untouched\\n");\n'
        + src[end:]
    )
    require("discardRequested" not in src, "Legacy reset policy present")
    return src


def expected_seed(core, packed):
    require(sha(packed) == MAC_SEED, "Expected the original 210 GiB macOS seed")
    seed("macos", packed)
    sys.path.insert(0, str(core / "drivers/DarwinBoot/Test"))
    import packed_ramdisk

    logical, regions = packed_ramdisk.regions(packed.read_bytes())
    require(logical == 210 << 30, "Changed seed size")
    return bytes.fromhex(packed_ramdisk.seed_identity(logical, regions))


def prepare(core, packed, out):
    source = core / "drivers/RamBlock"
    require(not out.is_symlink() and not out.exists(), "New output directory required")
    require(not out.resolve().is_relative_to(source.resolve()), "Output inside source")
    require(
        subprocess.check_output(
            ["git", "-C", source, "rev-parse", "HEAD"], text=True
        ).strip()
        == RAM
        and not subprocess.check_output(["git", "-C", source, "status", "--porcelain"])
        and sha(source / "NativeRamBlock.cpp") == DRIVER
        and sha(source / "PersistOverlay.h") == PERSIST,
        "Unexpected RamBlock source",
    )
    identity = expected_seed(core, packed)
    require(len(identity) == 32, "Unexpected identity length")
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        target = Path(tmp) / "RamBlock"
        shutil.copytree(source, target, ignore=shutil.ignore_patterns(".git"))
        driver = target / "NativeRamBlock.cpp"
        driver.write_text(transform(driver.read_text()))
        shutil.copyfile(
            Path(__file__).with_name("ShengMacData.h"), target / "ShengMacData.h"
        )
        values = ", ".join(f"0x{x:02x}" for x in identity)
        (target / "ShengMacSeed.h").write_text(
            "#pragma once\nstatic constexpr uint8_t kShengMacSeed[32] = {"
            + values
            + "};\n"
        )
        with (target / "README.md").open("a") as doc:
            doc.write("""
## Private sheng macOS Data trial

Use this build only with the pinned 210 GiB seed and dedicated UFS window.
With mac-empty=1 the first boot can create a header over an empty header
and bitmap. Existing valid overlays reopen normally. A reset argument,
stale header, nonzero uninitialized bitmap or I/O error prevents creation.
Keep the generated seed header local.
""")
        require(not out.is_symlink() and not out.exists(), "Output appeared")
        target.rename(out)
    print("PASS private macOS RamBlock tree, fixed seed and guarded creation")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("core", "packed", "out"):
        parser.add_argument(name, type=Path)
    prepare(**vars(parser.parse_args()))
