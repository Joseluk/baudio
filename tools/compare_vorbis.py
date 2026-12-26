"""Compare baudio.vorbis with FFmpeg using only generated, in-memory signals."""

import argparse
import math
from pathlib import Path
import random
import struct
import subprocess
import sys
import tempfile

PEAK_LIMIT = 2e-6
RMS_LIMIT = 2e-7

# Signal, sample rate, channels, frames, libvorbis quality.
CASES = (
    ("noise", 8000, 1, 2021, 2),
    ("silence", 16000, 2, 4033, 0),
    ("noise", 22050, 2, 5507, 5),
    ("impulses", 44100, 1, 12347, 3),
    ("impulses", 48000, 2, 17873, 6),
    ("noise", 44100, 2, 52321, 4),
    ("noise", 48000, 1, 9287, 8),
    ("noise", 48000, 2, 9733, 10),
)


def run(command, data):
    result = subprocess.run(command, input=data, capture_output=True, timeout=30)
    if result.returncode:
        reason = result.stderr.decode(errors="replace").strip()
        raise ValueError(f"{command[0]} exited with {result.returncode} {reason}")
    return result.stdout


def signal(kind, channels, frames):
    samples = [0.0] * (frames * channels)
    if kind == "noise":
        rng = random.Random(4901)
        samples = [rng.uniform(-0.2, 0.2) for _ in samples]
    elif kind == "impulses":
        samples[channels * (frames // 4)] = 0.75
        samples[channels * (3 * frames // 4) + channels - 1] = -0.5
    return struct.pack(f"<{len(samples)}f", *samples)


def final_granule(data):
    at = 0
    while at + 27 <= len(data):
        if data[at:at + 4] != b"OggS":
            raise ValueError("invalid page capture")
        start = at + 27
        end = start + data[at + 26]
        next_page = end + sum(data[start:end])
        if data[at + 5] & 4 and next_page == len(data):
            return struct.unpack_from("<Q", data, at + 6)[0]
        at = next_page
    raise ValueError("missing final page")


def unpack_wave(data, rate, channels):
    if data[:4] != b"RIFF" or data[8:12] != b"WAVE" or len(data) != 8 + struct.unpack_from("<I", data, 4)[0]:
        raise ValueError("expected one WAVE result")
    at = 12
    fmt = None
    while at + 8 <= len(data):
        tag, size = struct.unpack_from("<4sI", data, at)
        at += 8
        if at + size > len(data):
            raise ValueError("truncated WAVE chunk")
        if tag == b"fmt " and size >= 16:
            fmt = struct.unpack_from("<HHIIHH", data, at)
        if tag == b"data":
            if fmt != (3, channels, rate, 4 * channels * rate, 4 * channels, 32):
                raise ValueError(f"unexpected float format {fmt}")
            return data[at:at + size]
        at += size + size % 2
    raise ValueError("missing data chunk")


def compare(args, kind, rate, channels, frames, quality):
    ffmpeg = [args.ffmpeg, "-nostdin", "-v", "error", "-threads", "1"]
    # Multiple audio pages let FFmpeg determine the exact end trim even
    # for streams shorter than the muxer's default page interval.
    ogg = run(ffmpeg + [
        "-f", "f32le", "-ar", str(rate), "-ac", str(channels), "-i", "pipe:0",
        "-c:a", "libvorbis", "-q:a", str(quality), "-threads", "1",
        "-fflags", "+bitexact", "-page_duration", "20000", "-f", "ogg", "pipe:1",
    ], signal(kind, channels, frames))
    if final_granule(ogg) != frames:
        raise ValueError("encoder granule disagrees with source length")
    if args.vorbisfile:
        with tempfile.TemporaryDirectory(dir=args.candidate.parent) as tmp:
            path = Path(tmp) / "signal.ogg"
            path.write_bytes(ogg)
            reference = run([args.vorbisfile, path], b"")
    else:
        reference = run(ffmpeg + [
            "-c:a", args.decoder, "-i", "pipe:0", "-f", "f32le", "pipe:1",
        ], ogg)
    actual = unpack_wave(run([args.candidate], ogg), rate, channels)
    if len(actual) != 4 * channels * frames or len(reference) != len(actual):
        raise ValueError(f"expected {frames} frames, got {len(actual) // (4 * channels)} "
                         f"from Blood and {len(reference) // (4 * channels)} from FFmpeg")

    count = frames * channels
    got = struct.unpack(f"<{count}f", actual)
    wanted = struct.unpack(f"<{count}f", reference)
    if not all(map(math.isfinite, got)) or not all(map(math.isfinite, wanted)):
        raise ValueError("nonfinite PCM")
    if not args.vorbisfile and args.decoder == "libvorbis" and kind == "noise" and all(
        (x * 32768).is_integer() for x in wanted
    ):
        raise ValueError("this FFmpeg libvorbis wrapper returns 16-bit PCM, use --vorbisfile for float output")
    if kind == "silence" and any(got):
        raise ValueError("nonzero silence")
    if kind != "silence" and not any(got):
        raise ValueError("unexpected silence")
    if kind == "impulses" and channels == 2:
        for c, location in enumerate((frames // 4, 3 * frames // 4)):
            peak_at = max(range(frames), key=lambda i: abs(got[2 * i + c]))
            if peak_at != location:
                raise ValueError(f"wrong channel or impulse position {c=} {peak_at=} {location=}")
    errors = [abs(a - b) for a, b in zip(got, wanted)]
    peak = max(errors)
    rms = math.sqrt(math.fsum(e * e for e in errors) / count)
    print(f"{kind:8} {rate:5} Hz {channels}ch q{quality:<2} {frames:5} frames "
          f"peak {peak:.3g} rms {rms:.3g}")
    if peak > PEAK_LIMIT or rms > RMS_LIMIT:
        raise ValueError(f"tolerance exceeded at interleaved index {errors.index(peak)}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidate", required=True, type=Path)
    parser.add_argument("--ffmpeg", default="ffmpeg")
    reference = parser.add_mutually_exclusive_group()
    reference.add_argument("--decoder", choices=["vorbis", "libvorbis"], default="vorbis")
    reference.add_argument("--vorbisfile", type=Path, help="path to the compiled tools/reference/vorbis.c driver")
    args = parser.parse_args()
    args.candidate = args.candidate.resolve()
    for case in CASES:
        try:
            compare(args, *case)
        except (ValueError, OSError, subprocess.TimeoutExpired) as exc:
            print(f"failed {case} {exc}", file=sys.stderr)
            return 1
    label = "libvorbisfile" if args.vorbisfile else f"FFmpeg {args.decoder}"
    print(f"passed {len(CASES)} cases against {label}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
