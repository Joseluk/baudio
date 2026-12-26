"""Compile the offline mixer for Android ARM64, without an NDK or an Android device."""

import argparse
import os
from pathlib import Path
import struct
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", help="optional Blood database path")
    parser.add_argument("--blood", default="blood")
    parser.add_argument("--clang", default="clang")
    parser.add_argument("--lld", default="ld.lld.exe" if os.name == "nt" else "ld.lld")
    args = parser.parse_args()
    target = ROOT / "target"
    target.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target, prefix="android-") as directory:
        build = Path(directory)
        ir = build / "samples.ll"
        command = [args.blood]
        if args.db:
            command.extend(["--db", args.db])
        subprocess.run(command + ["build", "samples.main", "--release", "--target", "android-arm64",
                                  "--emit", "ir", "-o", ir], cwd=ROOT, check=True)
        objects = []
        for shard in sorted(ir.glob("*.ll")):
            obj = shard.with_suffix(".o")
            subprocess.run([args.clang, "--target=aarch64-linux-android28", "-O2",
                            "-c", shard, "-o", obj], check=True)
            objects.append(obj)
        if not objects:
            raise SystemExit("Blood did not produce IR shards")
        out = build / "samples.o"
        subprocess.run([args.lld, "-r", "-m", "aarch64elf", "-o", out, *objects], check=True)
        data = out.read_bytes()
        if data[:6] != b"\x7fELF\x02\x01" or struct.unpack_from("<HH", data, 16) != (1, 183):
            raise SystemExit("expected a relocatable little-endian ARM64 ELF object")
        if b"baudio.Mixer.render" not in data:
            raise SystemExit("missing mixer render symbol")
        print(f"PASS Android API 28: {len(objects)} LLVM shards compiled and linked into an ARM64 object")


if __name__ == "__main__":
    main()
