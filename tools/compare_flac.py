"""Generate nonmusical FLAC streams and compare Blood, miniaudio and the source PCM."""

import argparse
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile

from compare import TOOLS, build_reference

# kind, channels, bit depth, sample rate, frames and FFmpeg compression level
CASES = (
    ("impulse", 1, 16, 8000, 257, 0),
    ("silence", 2, 24, 48000, 4977, 5),
    ("noise", 1, 24, 44100, 9217, 8),
    ("paired", 2, 16, 44100, 12299, 8),
    ("paired", 2, 24, 48000, 11201, 12),
    ("steps", 2, 16, 32000, 6655, 5),
    ("noise", 4, 16, 48000, 5005, 5),
    ("steps", 6, 24, 48000, 4643, 5),
    ("left_side", 2, 16, 48000, 5099, 5),
    ("right_side", 2, 24, 44100, 6127, 5),
    ("mid_side", 2, 24, 44100, 9287, 5),
)


def signal(kind, channels, bits, frames):
    edge = 1 << (bits - 1)
    state = 0x1234ABCD
    raw = bytearray()
    floats = bytearray()
    for i in range(frames):
        state = (state * 1664525 + 1013904223) & 0xFFFFFFFF
        for c in range(channels):
            if kind == "silence":
                x = 0
            elif kind == "impulse":
                x = {0: -edge, 17: edge - 1, frames - 1: edge // 2}.get(i, 0)
            elif kind == "steps":
                x = ((i // 47 + c * 3) % 17 - 8) * (edge // 16)
            elif kind == "paired" or kind.endswith("_side"):
                x = (state >> (34 - bits)) - edge // 4 + c * ((i * 13 + 19) % 101)
                if kind.endswith("_side"):
                    x = -x if i % 2 == 0 else x
            else:
                x = ((state ^ (c * 0x7F4A7C15)) & (2 * edge - 1)) - edge
            raw.extend(x.to_bytes(bits // 8, "little", signed=True))
            floats.extend(struct.pack("<f", x / edge))
    return raw, floats


def verify(case, directory, ffmpeg, candidate, reference):
    kind, channels, bits, rate, frames, level = case
    name = f"{kind}-{channels}ch-{bits}bit-{rate}Hz"
    path = directory / f"{name}.flac"
    pcm, expected = signal(kind, channels, bits, frames)
    layout = {1: "mono", 2: "stereo", 4: "quad", 6: "5.1"}[channels]
    decorrelation = ["-ch_mode", kind] if kind.endswith("_side") else []
    subprocess.run([
        ffmpeg, "-nostdin", "-v", "error", "-f", f"s{bits}le", "-ar", str(rate), "-ac", str(channels),
        "-channel_layout", layout, "-i", "pipe:0", "-map_metadata", "-1", "-threads", "1",
        "-c:a", "flac", *decorrelation, "-compression_level",
        str(level), "-flags:a", "+bitexact", "-f", "flac", path.name,
    ], input=pcm, cwd=directory, check=True, timeout=30)
    actual = subprocess.check_output([candidate], input=path.read_bytes(), timeout=30)
    other = subprocess.check_output([reference, path], timeout=30)
    for label, output in (("Blood", actual), ("miniaudio", other)):
        if len(output) != len(expected):
            raise ValueError(f"{name} {label} returned {len(output)} bytes, expected {len(expected)}")
        if output != expected:
            at = next(i for i, (a, b) in enumerate(zip(output, expected)) if a != b) // 4
            frame, channel = divmod(at, channels)
            raise ValueError(f"{name} {label} differs from source PCM at frame {frame}, channel {channel}")
    print(f"PASS {name}: {frames * channels} float samples, bit exact", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidate", required=True, type=Path)
    parser.add_argument("--header", type=Path)
    parser.add_argument("--ffmpeg", default="ffmpeg")
    parser.add_argument("--clang", default="clang")
    args = parser.parse_args()
    clang, ffmpeg = shutil.which(args.clang), shutil.which(args.ffmpeg)
    if not clang or not ffmpeg:
        parser.error("this optional check requires Clang and an FFmpeg build with the FLAC encoder")
    if sys.byteorder != "little":
        parser.error("the reference program writes native little-endian floats")
    target = TOOLS.parent / "target"
    target.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target, prefix="flac-") as directory:
        root = Path(directory)
        reference = build_reference(root, args.header, Path(clang).resolve(), False, "decoder")
        for case in CASES:
            verify(case, root, ffmpeg, args.candidate.resolve(), reference)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        sys.exit(f"compare_flac: {error}")
