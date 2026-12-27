"""Compare offline PCM, mixing and spatial outputs with pinned miniaudio."""

import argparse
import hashlib
import math
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
import urllib.request

TOOLS = Path(__file__).resolve().parent
REVISION = "877ea4a7c2601c7b0f2a44e83dfac42e6470fea6"
URL = f"https://raw.githubusercontent.com/mackron/miniaudio/{REVISION}/miniaudio.h"
SHA256 = "6b376c7fbb1352ba1e0e432ab66069b335ea9405e45cb6c30b97ef0f3c9c3e0e"
TOLERANCE = 1e-6

# Expected order, frames and interleaved channels for both executables.
CASES = [
    ("silence", 53, 2),
    ("mono", 53, 1),
    ("balance", 53, 2),
    ("pan", 53, 2),
    ("quad", 53, 4),
    ("mix", 53, 2),
    ("impulse", 53, 2),
    ("space", 9, 3),  # left, right, Doppler ratio
    *((f"map{n}", 4, n) for n in range(1, 9)),
    ("movement", 25, 2),
    *((f"matrix{n}", 44, n) for n in range(1, 9)),
    ("upsample", 53, 2),
    ("downsample", 53, 2),
    ("filtered-up", 53, 2),
    ("filtered-down", 53, 2),
]
for encoding in ("u8", "s16", "s24", "s32", "f32"):
    CASES.extend([(f"packed-{encoding}", 53, 1), (f"decoded-{encoding}", 53, 1)])


def pinned_header(header):
    revision = TOOLS.parent / "pkg" / "baudio" / "lib.blood"
    if f'MINIAUDIO_REVISION: str = "{REVISION}"' not in revision.read_text(encoding="utf-8"):
        raise ValueError("the reference commit differs from baudio.MINIAUDIO_REVISION")
    cached = TOOLS.parent / "target" / f"miniaudio-{REVISION}.h"
    if header is not None:
        data = header.read_bytes()
    elif cached.exists():
        data = cached.read_bytes()
    else:
        with urllib.request.urlopen(URL, timeout=30) as response:
            data = response.read()
    digest = hashlib.sha256(data).hexdigest()
    if digest != SHA256:
        raise ValueError(f"miniaudio.h SHA-256 mismatch: expected {SHA256}, got {digest}")
    if header is None and not cached.exists():
        cached.parent.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=cached.parent) as tmp:
            path = Path(tmp) / "miniaudio.h"
            path.write_bytes(data)
            path.replace(cached)
    return data


def build_reference(directory, header, clang, native, driver="mixer"):
    (directory / "miniaudio.h").write_bytes(pinned_header(header))

    source = TOOLS / "reference" / f"{driver}.c"
    exe = directory / (driver + (".exe" if os.name == "nt" else ""))
    command = [clang, "-std=gnu11", "-I", directory, source, "-o", exe]
    if not native:
        # ma_rsqrtf otherwise uses approximate RSQRTSS on x86, even for unit vectors.
        command.extend(["-DMA_NO_SSE2", "-DMA_NO_AVX2", "-DMA_NO_NEON"])
        if driver == "mixer":
            # Use miniaudio's explicitly named scalar PCM reference functions.
            command.append("-DMA_USE_REFERENCE_CONVERSION_APIS")
    if os.name != "nt":
        command.append("-lm")
    env = dict(os.environ, TMP=str(directory), TEMP=str(directory), TMPDIR=str(directory))
    subprocess.run(command, cwd=directory, env=env, check=True)
    return exe


def run(executable, source):
    command = [executable]
    if executable.suffix == ".wasm":
        command = ["node", TOOLS / "wasi.mjs", executable]
    output = subprocess.check_output(command, timeout=30)
    lines = iter(output.splitlines())
    samples = {}
    for name, frames, channels in CASES:
        samples[name] = []
        for i in range(frames * channels):
            where = f"{source} {name} sample {i}"
            line = next(lines, None)
            if line is None:
                raise ValueError(f"{where}: output ended early, expected {frames * channels} samples")
            label, _, digits = line.partition(b" ")
            if label != name.encode() or not digits.isdigit() or len(digits) > 10:
                raise ValueError(f"{where}: expected '{name} <u32>', got {line!r}")
            bits = int(digits)
            if bits > 0xFFFFFFFF:
                raise ValueError(f"{where}: {bits} exceeds u32 range")
            if name.startswith("packed-"):
                samples[name].append(bits)
                continue
            value, = struct.unpack("<f", struct.pack("<I", bits))
            if not math.isfinite(value):
                raise ValueError(f"{where}: non-finite value {value}")
            samples[name].append(value)
    extra = next(lines, None)
    if extra is not None:
        raise ValueError(f"{source}: unexpected output after the last sample: {extra!r}")
    return samples


def compare(reference, candidate):
    failed = False
    for name, frames, channels in CASES:
        errors = [abs(a - b) for a, b in zip(reference[name], candidate[name])]
        worst = max(errors)
        packed = name.startswith("packed-")
        limit = 0 if packed else TOLERANCE
        units = "words" if packed else "values"
        summary = f"{name}: {frames * channels} {units}, max absolute error {worst:.9g}"
        if worst > limit:
            failed = True
            i = errors.index(worst)
            frame, channel = divmod(i, channels)
            print(f"FAIL {summary} > {limit:g} at frame {frame}, channel {channel}: "
                  f"miniaudio {reference[name][i]}, candidate {candidate[name][i]}")
        else:
            print(f"PASS {summary}")
    return int(failed)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidate", required=True, type=Path, help="native executable or WASI .wasm (Node 22+)")
    parser.add_argument("--header", type=Path, help="use a local copy of the pinned miniaudio.h")
    parser.add_argument("--clang", default="clang", help="path to Clang (default: clang on PATH)")
    parser.add_argument("--native-reference", action="store_true",
                        help="diagnose native math and PCM packing with the same strict limits (can fail on x86)")
    args = parser.parse_args()
    clang = shutil.which(args.clang)
    if not clang:
        parser.error(f"cannot find {args.clang!r}, specify the compiler with --clang")
    target = TOOLS.parent / "target"
    target.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target, prefix="reference-") as directory:
        exe = build_reference(Path(directory), args.header, Path(clang).resolve(), args.native_reference)
        reference = run(exe, "miniaudio")
    candidate = run(args.candidate.resolve(), "candidate")
    mode = "CPU-specific" if args.native_reference else "portable scalar"
    print(f"miniaudio {REVISION[:7]} ({mode}), {len(CASES)} cases")
    return compare(reference, candidate)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        sys.exit(f"compare: {error}")
