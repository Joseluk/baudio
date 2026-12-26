# Contributing to baudio

For a large change, open an issue first. Describe the use case and a small example of the expected output.

## Build and test

You need [Blood 0.0.23](https://github.com/anomalyco/blood#get-started) or later.

```sh
blood test --release      # while you work
blood check && blood lint # before you commit
```

For signal processing changes, run the [sample comparison](README.md#check-the-samples)
and extend both drivers when the reference offers a matching operation. Keep fixtures synthetic
and deterministic. Test different block boundaries and malformed input.

After committing packaging or FFI changes, run `python tools/check_packages.py` from a
trusted checkout. The script creates disposable consumer workspaces from the local Git
commit. It checks Git dependencies with an isolated cache, then the
[local native adapter layout](README.md#local-device-integration). It runs the streaming
example and builds the platform probe without opening a device. No push or download is required.

On Linux, Blood links with Clang 16 or later. For the whole workspace on Debian or Ubuntu, run
`sudo apt install clang lld libasound2-dev libpulse-dev`. Only the separate
[PulseAudio smoke test](docs/linux.md#test-without-speakers) needs the `pulseaudio` executable.
The optional [FLAC](docs/flac.md#reproduce-the-comparison), [MP3](docs/mp3.md#verification)
and [Vorbis](docs/vorbis.md#verification) comparisons use FFmpeg. The second Vorbis reference
links libvorbisfile (`libvorbis-dev` on Ubuntu).
On Windows Blood needs
Clang and the Visual Studio Build Tools, as [its guide](https://github.com/anomalyco/blood/blob/HEAD/docs/windows-bootstrap.md#install-it) says.

## Follow miniaudio

[miniaudio](https://github.com/mackron/miniaudio) is the reference for how sounds are mixed, resampled and placed. What
runs while a device waits for samples must not allocate, lock or read files.

## The pictures

What is in `assets/` is drawn by one command. It needs Python 3, and Chrome for the PNG image:

```sh
python tools/cards.py
```

Do not edit what it makes: `tools/art.py` has the mark and the picture of baudio. `tools/ink.py`, `tools/solid.py` and
`tools/cards.py` are the same in all the [family](README.md#the-family).

## Guidelines

- Write code, comments, commits and documentation in English.
- Follow the [Blood style guide](https://github.com/anomalyco/blood/blob/HEAD/docs/blood-style.md).
- Add a test for each behavior you add or fix.
- When you port code or tests, say where they come from, and add their license to `THIRD-PARTY-NOTICES.md`.
- Publish only times that were measured, with how to repeat them.

By contributing, you agree to license your work under the [MIT License](LICENSE).
