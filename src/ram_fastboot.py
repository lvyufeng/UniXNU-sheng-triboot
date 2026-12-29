# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Verify a local sheng trial and optionally send one RAM boot from Fastboot."""

import argparse
import hashlib
from pathlib import Path
import re
import subprocess
import sys

# Local, device-specific artifacts. The pictures, Apple files and keys stay outside git.
BUILDS = {
    "mj": (
        132595712,
        "4de3ddb809dcc5b33874904a5201a7107ff6ec3c6a530005640e50c5436a04c8",
    ),
    "mk": (
        132599808,
        "efb6a05a3f84af8b204090c37c2f9381c3c6f9b45593b3458861e054ba7a331e",
    ),
    "ml": (
        132599808,
        "17e2dc4bfc0b9e56f9353618431a7a832eefcfc503bece1107246560f3c09d7f",
    ),
    "mm": (
        132599808,
        "1e634830681311a8b9bb61a2e52b468f777c695e16f4a1a7a8c3a33faf15cc1f",
    ),
    "mn": (
        132599808,
        "528a13c5d36606d49329d228d42f612d10cd682b7a349e0d1216f377a9b71764",
    ),
    "mq": (
        132599808,
        "dab2b2415c2edab492e3c5b52b9f1aa931f97ab8fdcae2049c6a5934828eee04",
    ),
    "mp": (
        132599808,
        "6c7de860d6a9a7968bff83842319ad5e08f8738cb7ad41fca1ca0b1e94a093e6",
    ),
    "mo": (
        132599808,
        "bc59daa5730815dd50b473884524e311b9c6e3298214f467f862610de0701cef",
    ),
    "mi": (
        132595712,
        "d7ca81bddf36c8b56e15d9636b823cac4e4445c380ad026d62ad32d2ae5e4d46",
    ),
    "mh": (
        132583424,
        "f30040e83d803ba5b32e24328b2f6cd8d5d469d55eaf46d7ab6835b3be4bc8f5",
    ),
    "mg": (
        132583424,
        "cbef77126661568c9b84544225201e6cbbb238bb26d04d6e546af3e58b25daac",
    ),
    "mf": (
        132583424,
        "bc4916314612dea1fcf03db035a9cd3f58d45f225dbb2947c7c73b94da609016",
    ),
    "me": (
        132583424,
        "b519fa24bdc68c2aa8bcf3ce67f41f11040852955fd9bfa2ae70c0d3fd75ea59",
    ),
    "md": (
        132583424,
        "a49c9fd805375b7fb75186823c98f3ac178ff580bc4ebbebeef51a51de131bba",
    ),
    "mc": (
        132579328,
        "3421128d015cff3aaff55cc26747a6c3bf7504ea9e60999136654309394c5912",
    ),
    "ma": (
        132571136,
        "8614bd1b93d9ff105836077c86d381a96a64a5d14a27ab1a7be18e40ca62eb27",
    ),
    "mb": (
        132579328,
        "9ecccf31f51c0c73b4e60f07b7086babba429178a4f92ef340bb3e4859632b52",
    ),
    "m9": (
        132571136,
        "e67dc8903c6d543f86c0514571c69e89a19e1863fd23d7d2351ded8af05d47a1",
    ),
    "r6": (
        132571136,
        "e765e1c5b296ef2d7eb540acce2545f8833dec3825c0025038e547cee3d26828",
    ),
    "m8": (
        132571136,
        "d13af2a8f46d0b3b92f72d98a14ef4f58f767e3a02dcd23cc6bbad66fda35f3f",
    ),
    "m7": (
        132571136,
        "6b0ecf5d24d67dc00fb18f09e43339cbc465095147f8883ffe40ff4952367275",
    ),
    "m6": (
        132571136,
        "32e774b1d401895afd818c5737a2768d4b2260dde258d044cb3d0d229a25d79d",
    ),
    "m4": (
        132571136,
        "5a3a016c08dff665047436961380b2d16b3a0011262b2f1674e064e03e942c4b",
    ),
    "m5": (
        132571136,
        "24cb9e137213a2635fdaca5db46cb2d9030a04833dfd3a26f5de899ef8c1c993",
    ),
    "r2": (
        132571136,
        "e741f537a01b5082402c2043e19a930c08e88e2be3aa761c5cabbe677173bf90",
    ),
    "t2": (
        183394304,
        "86b38bea331e92e7856cbcd8c58b712c47d7a28056f04748fffb15420f160c88",
    ),
    "t1": (
        183394304,
        "e6206565dc7b02910389528f6dd344f1730b6766ffcc090f206585538c204245",
    ),
    "t5": (
        183394304,
        "ab07ac30b17458348eddffef42931a1c1894428a47d37082b8bad6a9ad5ad237",
    ),
    "t8": (
        183656448,
        "c3c792de54e70a2824b22442b2d56c16e9cc5f05c0bcc8b4bacbd501696f4693",
    ),
    "t7": (
        183644160,
        "6bb2e6c68f055f352f6e1b6262a836b778ee8ec60d3fc465881185ff0580a39f",
    ),
    "t6": (
        183394304,
        "d0331eb7ee15a8f1f803797ee9edaecff7c8edccd64d7ce68b46ba5c66823c54",
    ),
    "m2": (
        132329472,
        "93a16df9e2e58f8b149303d6a27b3c11079ff10af23312711492a5e18c4c07aa",
    ),
    "m3": (
        132329472,
        "7244b2fca8072a9046f0f0f1c8cf44a371ac9489dd2090b34de467f0ef6340ed",
    ),
    "r3": (
        132329472,
        "fcd269fe6af099cbdfd24dc5ee6d502c503779e8feb7c81076904f0c74c22103",
    ),
    "r4": (
        132349952,
        "5edbb27dda4ebc3a550d7e458a5ae364dc09e980c279a97caa94b77a783b6024",
    ),
    "r5": (
        132337664,
        "548eb5f75019e068b3798a4b9204b982a130877380a174457b0e01923fc73b94",
    ),
    "r1": (
        132329472,
        "f713904054f4f08207ac4fe61aadefefa93b4c54c10a7fb529a5dd3e7c25da97",
    ),
    "m1": (
        132300800,
        "356ee1bde6761de68182ae95a2c5793f35f4ad46222cb646f11115bfa27f965e",
    ),
    "ha": (
        132313088,
        "c39fc22b05f0a220b54efe9b9f8a205ee049111140692f06ada20dacf26222c5",
    ),
    "j1": (
        62861312,
        "5053ebe9fffb10030cee649ce49bf7d409e320a07b9c8b35e155f8f1e2b22802",
    ),
    "j2": (
        62861312,
        "b0c25a0323ba00eb84ae0a1c46e9a803e5f7ac3ca22e824e8666c3a6324da6fe",
    ),
    "j6": (
        62857216,
        "6dc93740e6349007a2b1aa935262d4b9ca6e2285e6adefbdaecef6cc6a4d04c9",
    ),
    "j7": (
        62873600,
        "9df98716d30f0cdfce4947597567a9a60a0048f4fff1617062f7c47f471de29e",
    ),
    "j8": (
        62873600,
        "eb91e17960a24f202fb5caed79756c24723bd01745cd847230d292366efba206",
    ),
    "j9": (
        62885888,
        "cd2515f05fd6e972a6a1b499f70701f2a79f3a32a77043b75dfb9705a84dd6dc",
    ),
    "k1": (
        62881792,
        "376fa223b2307f4e7591737b4b826ef6c1a74c2cd2bff557c99b36aed19bb889",
    ),
    "k2": (
        62881792,
        "363f1cd2e7a69f0cd1fc292275fc74e1f416c029129d1f5a81dece2c18446159",
    ),
    "k3": (
        62881792,
        "e27643de9e2627a99cfbfa00b36695459133bf1652e32f0be4ba986ea8b61727",
    ),
    "k4": (
        62865408,
        "e2615f5314cfb2cf24d33e04e6bf748f32de44895da3ba78a5faa3ff1f9aac6e",
    ),
    "k5": (
        62865408,
        "c49fa27794321d6697c2c1feb479fd64cd02552ec2d1ffbf6a78c7e385ac8842",
    ),
    "k6": (
        62885888,
        "e41524190a060b6552e5e9c737edb5941a3faeda4df333ec518ceb3f21d822e6",
    ),
    "k7": (
        62865408,
        "e766d266984f87366707fe8f30680d46b6d0aca85a4b631af5fbd1f81b46d4be",
    ),
    "k8": (
        62857216,
        "efc4c5a742a848e37efa9defae49cf429f0756de971674ecf111b653c6964b7d",
    ),
    "k9": (
        62877696,
        "4459854b126fa6192e045cd4624079049667d736b6cacc5e30a17c9bf8a8da31",
    ),
    "l1": (
        62881792,
        "2c315af4f6738b7ce2cfcda78f4df9044dcfa1e50662ef4b180a41e40301d849",
    ),
    "l2": (
        62861312,
        "57de0632454001f44af3c885501966534c2fa913281cababac5d70b8f237a504",
    ),
    "l3": (
        62889984,
        "2794c22d55fbdfa6c8057d9b2213f8a999825ccf13d852e76168a6beec35869b",
    ),
    "l4": (
        62898176,
        "199a830c2f369330f335e63d76e3473850cf5d8ec1dbe767c6fd885f81951741",
    ),
    "l5": (
        62865408,
        "266b3fa0027186b85d163a8cd32c3502c393bc667c94a0bd6dec4686259213be",
    ),
    "l6": (
        62885888,
        "2b134bab195522406911c42cd299a57b22ad27798afe2e4bd917aa5b72ac8f53",
    ),
    "l7": (
        62889984,
        "8fcbbeef8d7e40de1fd0b0fa07cb2b4d5ddd30e48879247e89780d4588dca77c",
    ),
    "l8": (
        62865408,
        "15f768943b6c93e3485ba038d4e0cdd30f1d9929686766a68adf04b90428098c",
    ),
    "l9": (
        62881792,
        "e36fb968622a558b94e8f495510e82eb4681194ac80332b19f988130091d7dee",
    ),
    "n1": (
        62861312,
        "71385567e8d9d15412935aaeb2fddaafac33de4f111c39b4287ff833a14f25cb",
    ),
    "n2": (
        62885888,
        "6e94afb9f88cd55f0be9976c4225eff1ae5fc664d777d8fcb14cbc971a0e877c",
    ),
    "n3": (
        62885888,
        "c9b38904a77e604d77892ad6f4a0c23cd5fc69ace9aad17d90543ebaecf852c5",
    ),
    "n4": (
        62869504,
        "faab5c4e8b4fb7e898b1d3d8c20e448d18aa34b13c59efd5a2561197045654f2",
    ),
    "n5": (
        62869504,
        "a71f86e5fd49d9ef775338a42c56ac8710bf0b3dc5075d5d359be8280562e54f",
    ),
    "n6": (
        62885888,
        "72a41420718856900f2aa8c5f45ebc08f658c06ee34286ab953193af7757f884",
    ),
    "n7": (
        62873600,
        "d69daf164101b93da82f0ee38db32d62c7ae119d4e8ef32200f94caf675bdbfe",
    ),
    "n8": (
        62869504,
        "298dada435cdf78b471b99e625951d20bca0da08ea79cd89b0d217e92b3675c1",
    ),
    "n9": (
        62889984,
        "4f57597374a7fdf67c46e89835121756d8fef5fa046cfda64cbfcc987084447e",
    ),
    "p1": (
        62881792,
        "db3928de82428157a1cf70426d6943a7c45be4529cf83b4177502bcc44b4184b",
    ),
    "p2": (
        62881792,
        "73255079fc580e595da2eb41ef27ae30f7a3bbf4e58dd0de5b572ee484dfbd75",
    ),
    "p3": (
        62881792,
        "5e46fe0340d37b87fe43d434fa60cc1402cced03d68a1cbb5b36d45c0a4382d2",
    ),
    "p4": (
        62885888,
        "e83f34532c58b5b4cb1346c12d55959615f7fe68dde211c071bfebca609e7ff2",
    ),
    "p5": (
        62877696,
        "322941a5fd7d13e3276bf54d9c5b3027ce5fdd3d26e8330492c0571952db0d13",
    ),
    "p6": (
        62885888,
        "390338ad8e46efcbda3b7a494b8e261b5e965191096e23c12dab4bc3bc66a8bc",
    ),
    "p8": (
        62885888,
        "6658e235c110834521318b88523ff93537abf23af73f12a2d2e661123bf9c8bb",
    ),
    "p9": (
        62873600,
        "b96fe754f715e5a138a885074d842075b0d89f130ec8e390db830b439ad99ca8",
    ),
    "q1": (
        62873600,
        "c443402572d1cb094b2d57efaa67fc6c9f89b9c2202aeb9fe28d1d1adb70a906",
    ),
    "q2": (
        62898176,
        "46564764c8bcc154f6d6e74ac0201df7924d27780c29a9d2bffb0c262f1b7dc5",
    ),
    "q3": (
        62877696,
        "f35658d8fded01ae7696ee9c81208696aae8d61246964fa57c449d2262441949",
    ),
    "j0": (
        62861312,
        "8dd21122212a5babde02906bd69737651fe136b9a0a1808dc7d41f4c86ebeed9",
    ),
    "h9": (
        62857216,
        "05b9082202b6e0e0bdbe1655a55ac84cc94276e2afa464e18d743219281b8588",
    ),
    "h8": (
        62857216,
        "f8d5cb136a90f85daa38b45cf24ff07b548ab6d367608dd379ca833f325f197d",
    ),
}
PARTITION_BYTES = 256 * 1024**3
COMBINED_BUILDS = {"t1", "t2", "t5", "t6", "t7", "t8"}
RATIO_BUILDS = {
    "m2",
    "m3",
    "r1",
    "r3",
    "r4",
    "r5",
    "r6",
    "m4",
    "m5",
    "r2",
    "m6",
    "m7",
    "m8",
    "m9",
    "ma",
    "mb",
    "mj",
    "mk",
    "ml",
    "mm",
    "mn",
    "mq",
    "mp",
    "mo",
    "mi",
    "mh",
    "mg",
    "mf",
    "me",
    "md",
    "mc",
} | COMBINED_BUILDS
RATIO_BYTES = {
    "userdata": 260225892352,
    "esp": 2147483648,
    "ipados": 260226154496,
    "macos": 520451260416,
}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def check_image(path, build):
    size, digest = BUILDS[build]
    require(path.is_file() and path.stat().st_size == size, "Incorrect image size")
    with path.open("rb") as stream:
        require(stream.read(8) == b"ANDROID!", "Missing Android boot header")
        stream.seek(0)
        h = hashlib.sha256()
        while block := stream.read(1024 * 1024):
            h.update(block)
    require(h.hexdigest() == digest, "Image checksum mismatch")


def invoke(*args):
    boot = args[2:3] == ("boot",)
    if boot:
        stage = "boot transfer or start (outcome uncertain, do not retry automatically)"
    elif args[2:3] == ("getvar",):
        stage = "read " + args[3]
    else:
        stage = "device enumeration"
    try:
        result = subprocess.run(
            ["fastboot", *args],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            timeout=75 if boot else 10,
            text=True,
            errors="replace",
        )
    except subprocess.TimeoutExpired:
        raise ValueError("Fastboot timed out during " + stage) from None
    require(result.returncode == 0, "Fastboot failed during " + stage)
    return result.stdout


def one_device(command):
    lines = [line.split() for line in command("devices").splitlines() if line.strip()]
    require(
        len(lines) == 1
        and len(lines[0]) == 2
        and lines[0][1] == "fastboot"
        and re.fullmatch("[a-zA-Z0-9_-]+", lines[0][0]),
        "Connect only the target tablet in Fastboot",
    )
    return lines[0][0]


def read_var(command, serial, name):
    text = command("-s", serial, "getvar", name)
    values = re.findall(
        r"^(?:\(bootloader\) *)?" + re.escape(name) + r": *(\S+)[ \t]*\r?$", text, re.M
    )
    require(len(values) == 1, "No unique value for " + name)
    return values[0]


def number(text):
    require(
        re.fullmatch(r"(?:0[xX][0-9a-fA-F]+|\d+)", text), "Invalid numeric variable"
    )
    return int(text, 16 if text[:2].lower() == "0x" else 10)


def run(path, build, send=False, command=invoke):
    path = path.resolve(strict=True)
    check_image(path, build)
    serial = one_device(command)
    for name, expected in (
        ("product", "sheng"),
        ("unlocked", "yes"),
        ("current-slot", "b"),
    ):
        require(read_var(command, serial, name) == expected, "Unexpected " + name)
    sizes = (
        RATIO_BYTES
        if build in RATIO_BUILDS
        else dict.fromkeys(("ipados", "macos"), PARTITION_BYTES)
    )
    if build in COMBINED_BUILDS:
        sizes = dict(sizes, boot_b=192 << 20)
    for name, expected in sizes.items():
        value = read_var(command, serial, "partition-size:" + name)
        require(number(value) == expected, "Unexpected size for " + name)
    limit = number(read_var(command, serial, "max-download-size"))
    require(limit >= BUILDS[build][0], "Insufficient download limit")
    mv = number(read_var(command, serial, "battery-voltage"))
    require(3700 < mv < 5000, "Charge in HyperOS or check battery reading")
    require(one_device(command) == serial, "USB device changed")
    if send:
        check_image(path, build)
        text = command("-s", serial, "boot", str(path))
        require(
            "FAILED" not in text and "OKAY" in text and "Booting" in text,
            "RAM boot result uncertain. Check the screen and USB state before retrying",
        )
    return mv, limit


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("build", choices=BUILDS)
    parser.add_argument("image", type=Path)
    parser.add_argument(
        "--boot",
        action="store_true",
        help="Send a single fastboot boot after verification",
    )
    args = parser.parse_args()
    try:
        mv, limit = run(args.image, args.build, args.boot)
    except (ValueError, OSError) as exc:
        sys.exit(str(exc))
    layout = "2:1:1" if args.build in RATIO_BUILDS else "two 256 GiB windows"
    print(args.build, "sheng b unlocked,", layout, mv, "mV, limit", limit)
    print(
        "RAM boot accepted. OS startup still needs verification"
        if args.boot
        else "Checked only"
    )
