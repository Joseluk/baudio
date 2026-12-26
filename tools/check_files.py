"""Check identical whole-clip and streaming playback through all four in-memory readers."""

import argparse
from pathlib import Path
import subprocess
import tempfile

from compare_vorbis import signal


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidate", required=True, type=Path)
    parser.add_argument("--ffmpeg", default="ffmpeg")
    args = parser.parse_args()
    candidate = args.candidate.resolve()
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
                answer = subprocess.check_output(command, input=data.read_bytes(), timeout=30)
                expected = f"Codec.{name} {count} {channels} 48000"
                if answer.decode().strip() != expected:
                    raise SystemExit(f"expected {expected!r}, got {answer!r}")
                print(f"PASS {name} {channels}ch: {count} frames, streamed mix matches resident clip")


if __name__ == "__main__":
    main()
