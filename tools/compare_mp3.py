"""Check synthetic Layer III streams against FFmpeg and the pinned miniaudio float decoder."""

import argparse
from dataclasses import dataclass
import math
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile

from compare import build_reference


@dataclass(frozen=True)
class Case:
    name: str
    rate: int
    channels: int
    signal: str
    bitrate: str
    joint: bool = True
    reservoir: bool = True
    xing: bool = True
    frames: int = 12731


CASES = [
    Case("silence", 44100, 1, "silence", "96k"),
    Case("one-impulse", 48000, 1, "impulse", "64k", frames=311),
    Case("impulses", 44100, 1, "impulse", "128k"),
    Case("left-right", 48000, 2, "impulse", "160k", joint=False),
    Case("mid-side", 44100, 2, "shared", "128k"),
    Case("independent", 32000, 2, "noise", "192k", joint=False, reservoir=False),
    Case("vbr", 48000, 2, "noise", "vbr"),
    Case("untagged", 44100, 2, "noise", "128k", xing=False),
    Case("mpeg2", 24000, 2, "shared", "64k"),
    Case("mpeg2-mono", 22050, 1, "noise", "48k"),
    Case("mpeg2-short", 16000, 1, "impulse", "32k"),
    Case("mpeg2.5", 12000, 2, "noise", "32k"),
    Case("mpeg2.5-mono", 11025, 1, "impulse", "24k"),
    Case("mpeg2.5-low", 8000, 1, "noise", "24k"),
]


def synthetic(case, frames):
    state = 0xBDC011

    def noise():
        nonlocal state
        state = (state * 1664525 + 1013904223) & 0xFFFFFFFF
        return (state / 2**32 - 0.5) * 0.45

    samples = []
    for i in range(frames):
        shared = noise()
        for channel in range(case.channels):
            x = 0.0
            if case.signal == "impulse":
                if i in (channel * 157, 1671 + channel * 313, frames - 1 - channel * 69):
                    x = 0.8 if channel == 0 else -0.75
            elif case.signal in ("shared", "noise") and (500 <= i < 3069 or i >= 4950):
                x = shared + 0.04 * noise() if case.signal == "shared" else noise()
            samples.append(x)
    return struct.pack(f"<{len(samples)}f", *samples)


def run(command, data=b""):
    result = subprocess.run(command, input=data, capture_output=True, timeout=30)
    if result.returncode:
        raise ValueError(f"{command[0]} exited {result.returncode}: {result.stderr.decode(errors='replace')}")
    return result.stdout


def intensity(block, midside, position):
    """Build MPEG-1 stereo spectral impulses in modes libmp3lame rarely selects."""
    frame = bytearray(417)
    frame[:4] = bytes([255, 251, 144, 0x70 if midside else 0x50])

    def put(at, width, value):
        for i in range(width):
            if value & (1 << (width - 1 - i)):
                frame[(at + i) // 8] |= 128 >> ((at + i) % 8)

    mixed = block == "mixed"
    # First granule. Book 1 opens at line 36 for mixed blocks.
    for channel in range(2):
        at = 52 + channel * 59
        if channel == 0:
            put(at, 12, 3)
            put(at + 12, 9, 19 if mixed else 1)
            put(at + 21, 8, 202)
            put(at + {"long": 34, "short": 37, "mixed": 42}[block], 5, 1)
        else:
            put(at, 12, {"long": 33, "short": 54, "mixed": 51}[block])
            put(at + 29, 4, 4)  # slen1=3, slen2=0
        if block != "long":
            put(at + 33, 4, 13 if mixed else 12)
    put(288, 3, 2)  # (+1, 0)
    put(291 + (24 if mixed else 0), 3, position)
    return frame + 2 * (frame[:4] + bytearray(413))


def inspect(data, case):
    """Report what libmp3lame actually encoded, independent of the requested flags."""
    features = set()
    at = 0
    if data.startswith(b"ID3"):
        at = 10 + sum(data[i] << (7 * (9 - i)) for i in range(6, 10))
    mpeg1 = case.rate >= 32000
    rates = ([0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320] if mpeg1 else
             [0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160])
    side_bytes = (17 if case.channels == 1 else 32) if mpeg1 else (9 if case.channels == 1 else 17)
    bitrates = set()
    audio_frames = 0
    while at < len(data):
        sync, flags, size, mode = data[at:at + 4]
        if sync != 255 or flags & 0xE7 != 0xE3 or size >> 4 in (0, 15):
            raise ValueError(f"unexpected generated frame header at {at}")
        bitrate = rates[size >> 4]
        padding = (size >> 1) & 1
        start = at + 4
        at += (144000 if mpeg1 else 72000) * bitrate // case.rate + padding
        if at > len(data):
            raise ValueError("truncated generated frame")
        if data[start + side_bytes:start + side_bytes + 4] in (b"Info", b"Xing"):
            continue
        audio_frames += 1
        bitrates.add(bitrate)
        if padding:
            features.add("padding")
        if mode & 0xE0 == 0x60:
            features.add("mid-side")
        if mode & 0xD0 == 0x50:
            features.add("intensity")
        if mode >> 6 == 0:
            features.add("stereo")
        bits = "".join(f"{n:08b}" for n in data[start:start + side_bytes])
        if int(bits[:9 if mpeg1 else 8], 2):
            features.add("reservoir")
        pos = (18 if case.channels == 1 else 20) if mpeg1 else 8 + case.channels
        for _ in range(case.channels * (2 if mpeg1 else 1)):
            switch = pos + (33 if mpeg1 else 38)
            kind = int(bits[switch + 1:switch + 3], 2) if bits[switch] == "1" else 0
            features.add(("long", "start", "short", "stop")[kind])
            if kind == 2 and bits[switch + 3] == "1":
                features.add("mixed")
            pos += 59 if mpeg1 else 63
    if len(bitrates) > 1:
        features.add("vbr")
    if case.name == "mid-side" and "mid-side" not in features:
        raise ValueError("encoder did not select mid-side coding")
    if not case.reservoir and "reservoir" in features:
        raise ValueError("unexpected reservoir use")
    return features, audio_frames * (1152 if mpeg1 else 576)


def encode(case, common, path):
    quality = ["-q:a", "3"] if case.bitrate == "vbr" else ["-b:a", case.bitrate]
    run(common + [
        "-f", "f32le", "-ar", str(case.rate), "-ac", str(case.channels), "-i", "pipe:0",
        "-c:a", "libmp3lame", *quality, "-joint_stereo", str(int(case.joint)),
        "-reservoir", str(int(case.reservoir)), "-write_xing", str(int(case.xing)),
        "-y", str(path),
    ], synthetic(case, case.frames))


def check_pcm(case, candidate, common, path, miniaudio):
    reference = run(common + ["-c:a", "mp3float", "-i", str(path), "-f", "f32le", "pipe:1"])
    data = path.read_bytes()
    features, raw_frames = inspect(data, case)
    result = run([candidate], data)
    rate, channels, count, delay, padding = struct.unpack_from("<IIQQQ", result)
    if (rate, channels) != (case.rate, case.channels):
        raise ValueError(f"wrong format {rate} Hz, {channels} channels")
    if len(reference) != len(result) - 32 or len(reference) != count * channels * 4:
        raise ValueError(f"size mismatch: {len(reference)} vs {len(result) - 32} bytes, {count} frames")
    if delay + count + padding != raw_frames:
        raise ValueError("gapless accounting disagrees with MPEG frame count")
    if case.xing and count != case.frames:
        raise ValueError(f"gapless length {count}, expected {case.frames}")
    if not case.xing and (delay or padding):
        raise ValueError("unexpected trimming")
    expected = struct.unpack(f"<{count * channels}f", reference)
    actual = struct.unpack_from(f"<{count * channels}f", result, 32)
    if not all(map(math.isfinite, expected + actual)):
        raise ValueError("non-finite sample")
    if case.signal != "silence" and max(map(abs, expected)) < 0.001:
        raise ValueError("unexpectedly silent reference")
    errors = [abs(a - b) for a, b in zip(expected, actual)]
    peak = max(errors)
    rms = math.sqrt(sum(x * x for x in errors) / len(errors))
    print(f"{case.name:16} {count:5} frames  trim {delay:4}+{padding:4}  max {peak:.3g}  RMS {rms:.3g}")
    if peak > 1e-5 or rms > 1e-6:
        i = errors.index(peak)
        raise ValueError(f"frame {i // channels} channel {i % channels}: expected {expected[i]}, got {actual[i]}")
    if miniaudio:
        raw = run([miniaudio, path])
        if len(raw) != count * channels * 4:
            raise ValueError(f"miniaudio length mismatch: {len(raw)} bytes for {count} frames")
        pinned = struct.unpack(f"<{count * channels}f", raw)
        if not all(map(math.isfinite, pinned)):
            raise ValueError("non-finite miniaudio output")
        errors = [abs(a - b) for a, b in zip(pinned, actual)]
        peak = max(errors)
        rms = math.sqrt(math.fsum(x * x for x in errors) / len(errors))
        print(f"  miniaudio float: max {peak:.3g}  RMS {rms:.3g}")
        if peak > 1e-6 or rms > 2e-7:
            i = errors.index(peak)
            raise ValueError(f"miniaudio frame {i // channels} channel {i % channels}: "
                             f"expected {pinned[i]}, got {actual[i]}")
    return features


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidate", required=True, type=Path)
    parser.add_argument("--ffmpeg", default="ffmpeg")
    parser.add_argument("--header", type=Path, help="local copy of the pinned miniaudio.h")
    parser.add_argument("--clang", default="clang")
    parser.add_argument("--ffmpeg-only", action="store_true", help="skip the miniaudio build")
    args = parser.parse_args()
    failed = []
    features = set()
    candidate = args.candidate.resolve()
    common = [args.ffmpeg, "-nostdin", "-v", "error", "-threads", "1"]
    cases = [(case, None) for case in CASES]
    for block, ms, pos in [("long", False, 1), ("short", True, 3), ("mixed", True, 4), ("long", True, 7)]:
        case = Case(f"is-{block}-{pos}", 44100, 2, "impulse", "128k", xing=False)
        cases.append((case, intensity(block, ms, pos)))
    with tempfile.TemporaryDirectory(dir=candidate.parent) as tmp:
        path = Path(tmp) / "signal.mp3"
        miniaudio = None
        if not args.ffmpeg_only:
            clang = shutil.which(args.clang)
            if not clang:
                parser.error("Clang is required for the pinned reference")
            miniaudio = build_reference(Path(tmp), args.header, Path(clang).resolve(), False, "decoder")
        for case, data in cases:
            try:
                if data is None:
                    encode(case, common, path)
                else:
                    path.write_bytes(data)
                features.update(check_pcm(case, candidate, common, path, miniaudio))
            except (ValueError, struct.error) as error:
                print(f"{case.name}: {error}")
                failed.append(case.name)
    required = {"start", "long", "short", "mixed", "stop", "mid-side", "intensity",
                "stereo", "reservoir", "padding", "vbr"}
    print("Observed", ", ".join(sorted(features)))
    if required - features:
        failed.append(f"missing coverage {sorted(required - features)}")
    if failed:
        raise SystemExit(f"MP3 comparison failed for {', '.join(failed)}")


if __name__ == "__main__":
    main()
