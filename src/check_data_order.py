"""Validate sheng Data ordering against the original triple boot overlay."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile


def check_sources(original, trial):
    for name in ("RootLayout.h", "RootPublication.h", "RootWindowRead.h"):
        if (trial / name).read_bytes() != (original / name).read_bytes():
            raise ValueError(f"Unexpected window change in {name}")
    layout = (original / "RootLayout.h").read_text()
    if 'static const char wanted[] = "ipados";' not in layout or "67108864ULL" not in layout:
        raise ValueError("Expected the 256 GiB ipados overlay")
    base = (original / "NativeUfs.cpp").read_text()
    if "blocks != 56362681ULL" not in base:
        raise ValueError("Expected the 215 GiB Data layout")
    src = (trial / "NativeUfs.cpp").read_text()
    header = trial / "ShengDataOrder.h"
    if header.exists() and header.read_bytes() != Path(__file__).with_name(header.name).read_bytes():
        raise ValueError("Stale Data publication header")
    start = src.index('#include "ShengDataOrder.h"' if header.exists() else "// The gt RAM trial")
    end = src.index("static void publishThread (void *, wait_result_t)\n{", start)
    # Nothing changes in the transport, window sizes or publication sequence.
    restored = (src[:start] + src[end:]).replace("  shengDataOrder::beforeRoots ();\n", "", 1)
    restored = restored.replace("#include <libkern/c++/OSBoolean.h>\n", "", 1)
    if restored != base or not src[end:].split("{\n", 1)[1].startswith("  shengDataOrder::beforeRoots ();\n"):
        raise ValueError("Unexpected driver change outside the publication delay")
    return header.read_text() if header.exists() else src[start:end]


def check_build(tree, trial):
    path = trial / "NativeUfs.cpp"
    for area in ("sheng-source-drivers", "sheng-source-storage"):
        build = tree / "build" / area
        args = json.loads((build / "NativeUfs.command.json").read_text())
        inputs = [Path(s) for s in args if s.endswith("/NativeUfs.cpp")]
        if len(inputs) != 1 or inputs[0].resolve() != path.resolve():
            raise ValueError(f"Stale source selection in {area}")
        record = build / "NativeUfs.inputs.json"
        if record.exists():
            sha = hashlib.sha256(path.read_bytes()).hexdigest()
            hashes = [v for k, v in json.loads(record.read_text()).items()
                      if k.endswith("/NativeUfs.cpp")]
            if hashes != [sha]:
                raise ValueError(f"Stale source digest in {area}")
        header = trial / "ShengDataOrder.h"
        if header.exists():
            deps = (build / "NativeUfs.d").read_text().replace("\\ ", " ").split()
            actual = [Path(f).resolve() for f in deps if f.endswith("/ShengDataOrder.h")]
            if actual != [header.resolve()]:
                raise ValueError(f"Stale Data publication dependency in {area}")
            if record.exists():
                hashes = [v for k, v in json.loads(record.read_text()).items()
                          if k.endswith("/ShengDataOrder.h")]
                if hashes != [hashlib.sha256(header.read_bytes()).hexdigest()]:
                    raise ValueError(f"Stale Data publication digest in {area}")
        if not (build / "NativeUfs.o").is_file():
            raise ValueError(f"Missing driver object in {area}")
    print("PASS both NativeUfs compile commands select the trial")


def check_policy(code, directory, trial, tag):
    # Compile the same request gate, polling loop and timeout as the kernel.
    gate = code[code.index("static bool requested"):code.index("static bool dataPublished")]
    wait = code[code.index("template <class Operations>"):code.index("static void beforeRoots")]
    before = code[code.index("static void beforeRoots"):code.rindex("\n}")]
    source = directory / "order.cpp"
    unit = r'''
#include <cassert>
#include <cstring>
static unsigned ticks = 0, probes = 0, readyAt = 0, os = 27, persist = 2;
static const char *tag = "TRIAL";
static const char *missing = "";
static bool PE_parse_boot_argn(const char *name, void *out, unsigned size) {
    if (!strcmp(name, missing)) return false;
    if (!strcmp(name, "build-tag")) {
        assert(strlen(tag) < size);
        strcpy(static_cast<char *>(out), tag);
    } else {
        assert(size == sizeof(unsigned));
        assert(!strcmp(name, "sheng-os") || !strcmp(name, "data-persist"));
        *static_cast<unsigned *>(out) = !strcmp(name, "sheng-os") ? os : persist;
    }
    return true;
}
static void IOSleep(unsigned n) {assert(n == 10); ++ticks;}
static bool dataPublished() {return probes++ >= readyAt;}
static void IOLog(const char *, unsigned ready, unsigned pauses) {
    assert(ready == (readyAt < 50) && pauses == ticks);
}
''' + gate + wait + before + r'''
static void disabled() {beforeRoots(); assert(ticks == 0 && probes == 0);}
int main() {
    if (TRIAL_GATE) {
        tag = "gq"; disabled();
        tag = "TRIAL2"; disabled();
        tag = "TRIAL";
        missing = "build-tag"; disabled();
        missing = "";
    }
    os = 73; disabled();
    os = 0; disabled();
    os = 17; disabled();
    os = 27; persist = 1; disabled();
    persist = 0; disabled();
    persist = 2; missing = "sheng-os"; disabled();
    missing = "data-persist"; disabled();
    missing = "";
    for (readyAt = 0; readyAt < 100; ++readyAt) {
        probes = 0; ticks = 0; beforeRoots();
        assert(ticks == (readyAt < 50 ? readyAt : 50));
        assert(probes == (readyAt < 50 ? readyAt + 1 : 50));
    }
}
'''
    if tag == "profile":
        if "build-tag" in code or "215ULL << 30" not in code:
            raise ValueError("Unexpected dependency on a trial tag or changed size")
    unit = unit.replace("TRIAL_GATE", "false" if tag == "profile" else "true")
    source.write_text(unit.replace("TRIAL", tag))
    tests = [source, trial / "tests/RootPublication.cpp"]
    if tag == "profile":
        # Host doubles implement the IOKit types used by the actual header.
        stub = directory / "libkern/c++/OSBoolean.h"
        stub.parent.mkdir(parents=True)
        stub.touch()
        tests.append(Path(__file__).with_name("test_data_order.cpp"))
    for src in tests:
        binary = directory / src.stem
        subprocess.run(["clang++", "-std=c++17", "-Wall", "-Wextra",
                        "-fsanitize=address,undefined", "-fno-omit-frame-pointer",
                        "-I", str(directory), str(src), "-o", str(binary)], check=True)
        subprocess.run([str(binary)], check=True)
    print(f"PASS {tag} gates, 100 arrival times, bounded timeout and unchanged root policy")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("original", type=Path)
    parser.add_argument("trial", type=Path)
    parser.add_argument("--tree", type=Path)
    parser.add_argument("--tag", choices=("gt", "gv", "profile"), default="gt")
    args = parser.parse_args()
    functions = check_sources(args.original, args.trial)
    with tempfile.TemporaryDirectory() as temp:
        check_policy(functions, Path(temp), args.trial, args.tag)
    if args.tree:
        check_build(args.tree, args.trial)
