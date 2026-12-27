<p align="center">
  <img src="assets/cover.svg" width="830" alt="baudio: the wave of a sound, with blood">
</p>

<p align="center">
  <b>Audio for games, written in Blood.</b>
</p>

<p align="center">
  <a href="https://github.com/Joseluk/baudio/actions/workflows/ci.yml"><img alt="CI" src="https://img.shields.io/github/actions/workflow/status/Joseluk/baudio/ci.yml?branch=main&style=flat-square&label=ci"></a>
  <a href="#status"><img alt="Status: experimental" src="https://img.shields.io/badge/status-experimental-636b74?style=flat-square"></a>
  <a href="https://github.com/anomalyco/blood"><img alt="Blood 0.0.23 or later" src="https://img.shields.io/badge/blood-0.0.23%2B-dc1f3a?style=flat-square"></a>
  <a href="LICENSE"><img alt="MIT license" src="https://img.shields.io/badge/license-MIT-dc1f3a?style=flat-square"></a>
</p>

## Mix a block

baudio mixes interleaved float PCM into a buffer you own. The [core](pkg/baudio) is pure
[Blood](https://github.com/anomalyco/blood) with no host capabilities. You can run it on a server,
in a test, or inside a callback that already has an output buffer.

```blood
let mixer = baudio.Mixer.new(.{}, 32)?
let pulse = mixer.add(baudio.Clip.new(.{ channels: 1 }, [1.0, 0.0, -0.5])?)?
let _ = mixer.play(pulse, pan: -1.0, volume: 0.5)?
let _ = mixer.play(pulse, pan: 1.0, delay: 2)?

let storage = Vec.filled(512, 0.0f32)
let block = storage.view_of_mut()
mixer.render(mut block)?
```

Run [the offline example](examples/offline/main.blood) with `blood run offline.main`.
It prints six stereo frames without opening a device. See [the mixer guide](docs/mixer.md)
for lifetimes, routing, units and the callback contract.

## Use in a Blood project

For another workspace, put this dependency in the application's `package.blood`, run
`blood pkg lock` and keep `package.lock` with the project. This tracks the experimental
main branch at the revision resolved by the lock file. You can also specify a full commit
with `rev` in place of `branch`.

```blood
Dep {
    name: "baudio"
    source: .Git {
        url: "https://github.com/Joseluk/baudio.git"
        branch: "main"
        path: "pkg/baudio"
    }
}
```

In this repository's workspace the equivalent is `Dep { name: "baudio" }`.
The mixer, WAV reader and resampler need no system audio libraries. Add other packages only
when using their features. The [examples](examples) show the dependency and capability grants.

### Local device integration

Blood 0.0.23 reserves `std.Unsafe` for local FFI packages. The [WASAPI](docs/devices.md)
and [Core Audio](docs/coreaudio.md) adapters need it for native buffers. To use one, review
a pinned copy of this repository, keep its license and notices, and include the relevant
packages as local members. For example, with the copy at `vendor/baudio`, a Windows host can use

```blood
Workspace {
    members: [
        "app"
        "vendor/baudio/pkg/baudio"
        "vendor/baudio/pkg/baudio/device"
        "vendor/baudio/pkg/baudio/device/wasapi"
    ]
}
```

In the app, use the local dependencies and host grants in the
[WASAPI probe](examples/wasapi-probe/package.blood). For macOS replace the last member with
`vendor/baudio/pkg/baudio/device/coreaudio` and follow the
[Core Audio probe](examples/coreaudio-probe/package.blood). The mixer and decoders do not
need this access. [Linux playback](docs/linux.md) has its own grants.

## Status

Experimental. The public API can change.

- Multiple voices share PCM clips. Each has a cursor, gain, stereo pan, pitch, delay, loop and linear fade.
- [Streaming voices](docs/streams.md) use bounded input buffers and preserve fractional playback
  across refills. [Virtual voices](docs/mixer.md#large-voice-pools) keep time without mixing.
  Run `blood run --release many_sources.main` for a moving listener and 512 emitters.
- Nested buses control groups and the master. Blocks can have any whole number of frames.
- [Channel matrices](docs/mixer.md#channel-conversion) route, reorder and downmix PCM,
  with standard mono through 7.1 layouts and custom signed weights.
- A [filtered streaming resampler](docs/mixer.md#filtered-streams) reports consumed and
  written frames for each pair of input and output buffers.
- [Spatial voices](docs/spatial.md) follow a listener with distance and angular attenuation,
  speaker gains and Doppler shift.
- [PCM and WAV](docs/wav.md) handle U8, S16, S24, S32 and float32 in memory, as a whole
  clip or in caller-sized blocks.
  Run `blood run wav_example.main` for the encode, decode and mix path.
- Optional [FLAC](docs/flac.md), [MP3](docs/mp3.md) and [Ogg Vorbis](docs/vorbis.md)
  packages decode whole clips or blocks from borrowed memory. Each guide lists supported profiles.
  [`baudio.files`](docs/files.md) selects the decoder and refills a mixer stream.
- The [device queue and WASAPI adapter](docs/devices.md), [ALSA and PulseAudio](docs/linux.md)
  and [Core Audio](docs/coreaudio.md) are optional. Device code stays outside the mixer.
  The macOS playback path still needs a native device test.
- The [host bridge](docs/web.md) exports a native shared library or a standalone WebAssembly
  module with a stereo AudioWorklet processor. It loads PCM and all four file formats.
  [Mobile hosts](docs/mobile.md) supply the device callback.

## Check the samples

The numerical reference is [miniaudio 0.11.26 at `877ea4a`](https://github.com/mackron/miniaudio/commit/877ea4a7c2601c7b0f2a44e83dfac42e6470fea6).
Blood owns the API, clip storage and scheduling. The comparison builds a separate C test program
against the pinned header. Nothing from C is linked into the library.

```sh
blood check
blood lint
blood test --release
mkdir -p target
blood build samples.main --release -o target/samples
python tools/compare.py --candidate target/samples
```

See [build prerequisites](CONTRIBUTING.md#build-and-test) for Linux device packages.
Use `target/samples.exe` in both commands on Windows. The last step needs Python 3 and Clang.
It verifies the header on every run and caches the download under `target/`. For a fully
offline comparison, pass `--header path/to/miniaudio.h`.
See [what is compared](docs/mixer.md#comparison).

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
| **baudio** | audio | experimental |
| [bui](https://github.com/Joseluk/bui) | interfaces | in planning |
| [bfx](https://github.com/Joseluk/bfx) | effects | in planning |

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md) for the development workflow. Please report
security problems [privately](SECURITY.md).

## License

[MIT](LICENSE). See the [third-party notices](THIRD-PARTY-NOTICES.md) for miniaudio.
