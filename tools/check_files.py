"""Check identical whole-clip and streaming playback through all four in-memory readers."""

import argparse
import ctypes
import math
from pathlib import Path
import struct
import subprocess
import tempfile

from compare_vorbis import signal
from test_bridge import bindings


def native(lib, data, channels, count):
    if lib.blood_thread_enter():
        raise ValueError("could not enter the Blood runtime")
    handle = lib.baudio_open(channels, 48000, 1)
    try:
        samples = count * channels
        if lib.baudio_add_encoded(handle, data, len(data), 4 * samples - 1):
            raise ValueError("decoded a clip over the byte limit")
        clip = lib.baudio_add_encoded(handle, data, len(data), 4 * samples)
        if not clip or not lib.baudio_play(handle, 0, clip, 1, 0, 1, 0, 0):
            raise ValueError("could not start the decoded clip")
        output = (ctypes.c_float * samples)()
        if not lib.baudio_render(handle, output, samples) or lib.baudio_active(handle, 0):
            raise ValueError("incorrect native playback duration")
        if not lib.baudio_remove(handle, clip) or lib.blood_last_trap_code():
            raise ValueError("could not unload the native clip")
        return bytes(output)
    finally:
        lib.baudio_close(handle)
        lib.blood_thread_leave()


def compare_bridge(label, expected, actual):
    if len(actual) != len(expected):
        raise ValueError(f"{label} output size mismatch")
    for i, ((a,), (b,)) in enumerate(zip(struct.iter_unpack("<f", expected), struct.iter_unpack("<f", actual))):
        if not math.isfinite(a) or not math.isfinite(b) or abs(a - b) > 1e-6:
            raise ValueError(f"{label} mismatch at sample {i}: expected {a}, got {b}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidate", required=True, type=Path)
    parser.add_argument("--ffmpeg", default="ffmpeg")
    parser.add_argument("--library", type=Path, help="also check a native baudio.bridge shared library")
    parser.add_argument("--module", type=Path, help="also check a freestanding baudio.bridge module in Node")
    args = parser.parse_args()
    candidate = args.candidate.resolve()
    lib = bindings(args.library) if args.library else None
    command = [candidate]
    if candidate.suffix == ".wasm":
        command = ["node", Path(__file__).with_name("wasi.mjs").resolve(), candidate]
    cases = {
        "wav": ("Wav", ["-c:a", "pcm_s24le"]),
        "flac": ("Flac", ["-c:a", "flac"]),
        "mp3": ("Mp3", ["-c:a", "libmp3lame", "-b:a", "160k"]),
        "ogg": ("Vorbis", ["-c:a", "libvorbis", "-page_duration", "20000"]),
    }
    with tempfile.TemporaryDirectory(dir=candidate.parent) as tmp:
        for ext, (name, flags) in cases.items():
            for channels in (1, 2):
                count = 12437 + channels
                raw = signal("noise" if channels == 1 else "impulses", channels, count)
                data = Path(tmp) / f"case-{channels}.{ext}"
                subprocess.run([
                    args.ffmpeg, "-nostdin", "-v", "error", "-f", "f32le", "-ac", str(channels), "-ar",
                    "48000", "-i", "pipe:0", "-map_metadata", "-1", "-threads", "1", *flags, data,
                ], input=raw, check=True, timeout=30)
                encoded = data.read_bytes()
                answer = subprocess.check_output(command, input=encoded, timeout=30)
                header, _, pcm = answer.partition(b"\n")
                expected = f"Codec.{name} {count} {channels} 48000"
                if header.decode().strip() != expected or len(pcm) != 4 * channels * count:
                    raise SystemExit(f"expected {expected!r}, got {header!r} with {len(pcm)} payload bytes")
                if lib:
                    compare_bridge("native", pcm, native(lib, encoded, channels, count))
                if args.module:
                    output = subprocess.check_output([
                        "node", Path(__file__).with_name("decode_web.mjs").resolve(), args.module.resolve(),
                        str(channels), str(count),
                    ], input=encoded, timeout=30)
                    compare_bridge("WebAssembly", pcm, output)
                print(f"PASS {name} {channels}ch: {count} frames, streamed mix matches resident clip")


if __name__ == "__main__":
    main()
