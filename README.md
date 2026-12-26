<p align="center">
  <img src="assets/cover.svg" width="830" alt="baudio: the wave of a sound, with blood">
</p>

<p align="center">
  <b>Audio for games, written in Blood.</b>
</p>

<p align="center">
  <a href="https://github.com/Joseluk/baudio/actions/workflows/ci.yml"><img alt="CI" src="https://img.shields.io/github/actions/workflow/status/Joseluk/baudio/ci.yml?branch=main&style=flat-square&label=ci"></a>
  <a href="#status"><img alt="Status: planning" src="https://img.shields.io/badge/status-planning-636b74?style=flat-square"></a>
  <a href="https://github.com/anomalyco/blood"><img alt="Blood 0.0.23 or later" src="https://img.shields.io/badge/blood-0.0.23%2B-dc1f3a?style=flat-square"></a>
  <a href="LICENSE"><img alt="MIT license" src="https://img.shields.io/badge/license-MIT-dc1f3a?style=flat-square"></a>
</p>

## What it will be

baudio will play the sounds of a game: read them, mix them, put each one somewhere in the world, and give the result to
the speakers.

It will follow [miniaudio](https://github.com/mackron/miniaudio), in [Blood](https://github.com/anomalyco/blood) and
without C code. Only the part that talks to the sound devices needs to call the operating system, and it will be a
package of its own: the mixer works without it, in tests and on servers.

## Status

Only the workspace, the checks and the pictures are here. **There is nothing to use yet.**
It follows [miniaudio](https://github.com/mackron/miniaudio) at 0.11.26, [`877ea4a`](https://github.com/mackron/miniaudio/commit/877ea4a7c2601c7b0f2a44e83dfac42e6470fea6).

The plan, in this order:

- [ ] **Mixer:** many sounds at once, with volume, pitch and fades, as a graph of nodes.
- [ ] **Place:** distance, direction and speed of what sounds and of who listens.
- [ ] **Files:** WAV first, then FLAC, MP3 and Vorbis, whole or while they play.
- [ ] **Devices:** WASAPI on Windows, Core Audio on macOS, and ALSA and PulseAudio on Linux.

## How we will know that it is right

miniaudio and baudio will mix the same sounds, and a script will compare the samples. That needs no speakers, so CI can do it.

## The family

Libraries for games in Blood. bworld is built on becs, and each of the others is of use on its own:

| Library | For | State |
|---|---|---|
| [bgpu](https://github.com/Joseluk/bgpu) | graphics | works |
| [bbox3d](https://github.com/Joseluk/bbox3d) | physics | works |
| [becs](https://github.com/Joseluk/becs) | entities and systems | in planning |
| [bnav](https://github.com/Joseluk/bnav) | navigation | in planning |
| [bozz](https://github.com/Joseluk/bozz) | animation | in planning |
| [bmeshopt](https://github.com/Joseluk/bmeshopt) | meshes | in planning |
| [bworld](https://github.com/Joseluk/bworld) | large multiplayer worlds | in planning |
| [bnet](https://github.com/Joseluk/bnet) | networking | in planning |
| **baudio** | audio | in planning |
| [bui](https://github.com/Joseluk/bui) | interfaces | in planning |
| [bfx](https://github.com/Joseluk/bfx) | effects | in planning |

## Contributing

Ideas and corrections to the plan are welcome in the issues. See [CONTRIBUTING.md](CONTRIBUTING.md), and please report
security problems [privately](SECURITY.md).

## License

[MIT](LICENSE). See the [third-party notices](THIRD-PARTY-NOTICES.md) for miniaudio.
