# Hosting the mixer

The optional `baudio.bridge` package exports a small stateful API for native hosts and freestanding
WebAssembly. It links the same mixer, with no platform or device imports. By default a handle belongs
to the thread that opened it. Load clips before rendering. The bridge owns copies until removal
or close.

## Build and test

Use Blood 0.0.23, a Clang build with WebAssembly support, `wasm-ld` and Node 22 or later.
From the repository root, run

```sh
mkdir -p target
blood build baudio.bridge --target wasm32-unknown-unknown --emit cdylib --release -o target/baudio.wasm
node tools/test_web.mjs target/baudio.wasm
```

The test uses the real module and exercises the worklet's message and process methods with a small
Node host. It checks channel order, cursor continuity, slot reuse, spatial gain and invalid handles.
The native equivalent can be built with `blood build baudio.bridge --emit cdylib --emit-header target/baudio.h`.
Keep the generated header with the library so pointer widths and function declarations match the target.

To check the real browser callback, run `python tools/serve_web.py` and open
[the offline check](http://127.0.0.1:8080/) in a Web Audio browser. It uses
`OfflineAudioContext` and compares all 513 stereo frames against a pair of delayed impulses.
The [control check](http://127.0.0.1:8080/controls) renders 1,024 frames. It suspends at
frames 256, 512 and 768 to test pause, seek, volume, balance, resume and stop.
No microphone, device output or external resources are involved. Stop the local server with Ctrl+C.

## Web Audio

Serve the compiled module and [processor](../web/baudio-worklet.mjs) from a secure origin.
Set up an [AudioWorkletNode](https://developer.mozilla.org/en-US/docs/Web/API/AudioWorkletNode/AudioWorkletNode)
with zero inputs and a single stereo output. The host supplies the clips and decides whether and
where to connect the node. Build the module before starting the audio thread.

```js
const module = await WebAssembly.compileStreaming(fetch("/baudio.wasm"))
await context.audioWorklet.addModule("/baudio-worklet.mjs")
const node = new AudioWorkletNode(context, "baudio", {
    numberOfInputs: 0,
    numberOfOutputs: 1,
    outputChannelCount: [2],
    processorOptions: {
        module, voices: 32,
        clips: [{ samples: Float32Array.of(1, 0, -0.5), channels: 1, rate: 48000 }]
    }
})
node.port.postMessage({ op: "play", slot: 0, clip: 1, volume: 0.1 })
```

Clip numbers start at 1 in the order supplied. The worklet accepts mono or stereo clips.
Supply `{ samples, channels, rate }` with an interleaved Float32Array, or
`{ bytes, maxBytes }` with a Uint8Array containing WAV, FLAC, MP3 or Ogg Vorbis and a
decoded float byte limit. Both forms copy during setup. Encoded clips decode synchronously,
so prepare the node before starting audio. For long clips, prefer predecoded PCM or a
separate producer. The worklet never decodes inside `process`.

An optional `initial` array of commands in `processorOptions` runs before frame zero.
Voice slots start at 0. A live slot must finish
or receive `stop` before reuse. `play` also accepts `pan`, `pitch`, `looping` and `delay`.
Send `place` with a slot and coordinates `x`, `y`, `z`, or `listener` with coordinates and
direction `dx`, `dy`, `dz`. `fade` takes a slot, target `end` and duration `frames`.
Both spatial commands accept the same duration for gain smoothing. `fadeOut` fades a voice
over `frames` and frees its slot. Stop processing with
`{ op: "close" }` and disconnect the node. Rejected controls return a message with `rejected`
and `slot`. The bridge does not fetch files, prompt for microphone access or connect to a destination.

| Message `op` | Additional fields | Effect on the selected slot |
|---|---|---|
| `volume`, `pitch` | numeric `value` | Change the gain or playback ratio |
| `pan` | numeric `value`, optional boolean `transfer` | Balance channels, or move content across when `transfer` is true |
| `paused`, `virtual`, `looping` | boolean `value` | Freeze, advance silently, or repeat |
| `seek` | integer `frame` | Jump to a source frame |
| `unplace` | none | Restore the nonspatial voice |

The processor reserves an interleaved buffer at setup. Each
[render quantum](https://developer.mozilla.org/en-US/docs/Web/API/AudioWorkletProcessor/process)
is split into the two planar outputs. Set `maxFrames` to cover the largest expected callback
(default 2,048). Oversize blocks are silenced. Commands apply between callbacks. A delay on
`play` counts frames from the first rendered block after command delivery.

### Confirm command delivery

`postMessage` is asynchronous. Immediately resuming a suspended offline context can start the
next render quantum before the processor handles a control. Use the optional
[`syncCommands` helper](../web/commands.mjs) when the host needs an acknowledgement.

```js
import { syncCommands } from "./commands.mjs"

// Once the offline context has reached a scheduled suspension
node.port.postMessage({ op: "seek", slot: 0, frame: 47 })
node.port.postMessage({ op: "volume", slot: 0, value: 0.5 })
node.port.postMessage({ op: "paused", slot: 0, value: false })
await syncCommands(node.port)
await context.resume()
```

The helper sends `{ op: "sync", id }` and listens for the matching `{ synced: id }`.
Each acknowledgement means that the processor has handled all preceding messages on that
port, including any rejections. Handle `rejected` messages separately. Use one sender per
port and reserve `sync` IDs for the helper. Send the barrier before `close`.
The promise rejects on timeout (5,000 ms by default, configurable as the second argument).
A timeout does not cancel messages already sent. No acknowledgement work runs in `process`.
Live playback continues while messages travel. This protocol does not guarantee sample-accurate
wall-clock scheduling on a running device.

## Native calls

```sh
blood build baudio.bridge --release --emit cdylib --emit-header target/baudio.h -o target/baudio.so
python tools/test_bridge.py target/baudio.so
```

On Windows use `target/baudio.dll` instead. The Python test uses the real shared library,
including invalid-handle and wrong-thread checks. Call `blood_thread_enter()` on each foreign
thread during setup, check `blood_last_trap_code()` immediately after an unexpected zero and
call `blood_thread_leave()` after closing handles. The generated header describes the ABI.

`baudio_open` returns an opaque nonzero 64-bit handle, represented as a BigInt in JavaScript.
`baudio_add_f32` takes interleaved float samples. `baudio_add_wav` takes WAV bytes plus a
limit for the decoded float buffer. `baudio_add_encoded` has the same signature and supports
[all four decoders](files.md). Each returns a one-based clip number or zero on error.
Bridge loads are capped at 256 MiB of float payload per clip and 65,536 clip numbers over the
session's lifetime. `baudio_remove` releases an unused clip. A removed number stays invalid.
Keep loads and removals outside playback callbacks.

`baudio_set_volume`, `baudio_set_pan`, `baudio_set_pitch`, `baudio_set_paused`,
`baudio_set_virtual`, `baudio_set_looping`, `baudio_seek` and `baudio_unplace` edit a live
voice by slot. Boolean flags are 0 or 1. `baudio_fade` keeps the voice alive.
`baudio_fade_out` retires it. For the precise argument order, use the generated header.

`baudio_render` writes interleaved floats. All slice lengths count elements. Supply valid, aligned,
non-overlapping host storage for every pointer and length. A rejected render clears the slice.

The remaining entry points report 1 for success or active, 0 for failure or inactive.
Call `baudio_close` once per handle. The checked handle prevents stale session reuse. It does
not validate the host's raw pointers. The typed Blood API offers richer diagnostics and more controls.

Use `baudio_open_shared` if setup and playback happen on different registered threads. Access
remains exclusive. Concurrent operations return zero when the handle is busy and a rejected
render writes silence. Serialize commands between callbacks and stop callbacks before closing.
See [mobile builds](mobile.md) for target flags and host responsibilities.
