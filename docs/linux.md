# Linux playback

Choose one optional package for interleaved `f32` output. The [queue](../pkg/baudio/device/queue.blood)
and [mixer](mixer.md) have no native dependencies.

| Package | Root service | Linux linker dependency | Ubuntu package |
|---|---|---|---|
| [`baudio.device.alsa`](../pkg/baudio/device/alsa) | `baudio.device.alsa.Pcm` | `asound` | `libasound2-dev` |
| [`baudio.device.pulse`](../pkg/baudio/device/pulse) | `baudio.device.pulse.Pulse` | `pulse` | `libpulse-dev` |

Declare dependencies on `baudio`, `baudio.device` and the selected adapter. Use
`Dep { name: "baudio.device.alsa", allow_ffi: true }` for ALSA. PulseAudio also
requires explicit approval of its completion callback when installed from Git.
Keep the `source` field for the remote package alongside these grants.

```blood
Dep { name: "baudio.device.pulse", allow_ffi: true, allow_callbacks: ["baudio_pulse_drained"] }
```

Both use the little-endian 64-bit Linux ABI. Omit `allow_callbacks` for a local
workspace member, as in the [silent example](../examples/linux-output/main.blood).
Windows and macOS builds exclude the native imports and return `UnsupportedTarget` on open.

## Feed a queue

Use one owner for the output and queue. Run the following in a host loop or dedicated
output thread. Keep **all adapter calls outside realtime callbacks**. Opening, configuring
and closing are synchronous. Even a nonblocking write or event dispatch can take locks,
allocate memory or do I/O inside a library.

```blood
provide { baudio.device.alsa.Pcm } {
    let format = baudio.Format {}
    let queue = baudio.device.Queue.new(format, 2048)?
    let out = baudio.device.alsa.Output.open(format, c"null")?
    defer out.close()?

    // One tick. Keep out and queue alive between ticks.
    let _ = queue.render(mut mixer, queue.free())?
    let accepted = out.pump(mut queue, 512)?
}
```

Here `mixer` has the same format as the output. The ALSA `null` PCM discards data.
An application can supply another configured PCM name. For PulseAudio, replace the
service, open and cleanup with the following.

```blood
provide { baudio.device.pulse.Pulse } {
    let out = baudio.device.pulse.Output.open(format, .None)?
    defer out.close()
    let accepted = out.pump(mut queue, 512)?
}
```

- Use one or two channels (left then right for stereo), at 1 through 384,000 Hz.
  A device can impose tighter limits. Pass finite samples at appropriate levels.
- `pump` checks the queue format, borrows at most one contiguous prefix and consumes
  exactly the accepted **frames**. A wrapped queue needs another call. Zero means no
  progress. Yield to the host before retrying. Keep pumping PulseAudio even while the
  queue is empty to dispatch connection and playback events.
- Use `defer` to close each linear output exactly once. Closing immediately discards buffered data.
  Acceptance measures transfer to the library. It does not confirm audible playback.
  On a terminal error, close the output and decide whether to reuse the pending queue.
  There is no automatic reconnect, input capture or device enumeration.

## Finish a sound

After submitting the final frames and emptying the host queue, call `out.drain()?` on each
tick until it returns true. Drain is terminal. A completed drain stays complete and subsequent
`pump` calls report `Draining`. The host controls the timeout and may abort by closing.
Open a new output to start another stream. Keep a single endpoint open for continuous mixing.

ALSA retries a nonblocking `snd_pcm_drain` after backpressure or interruption. PulseAudio
submits one `pa_stream_drain` request and polls the main loop, checking the callback's success
flag as well as the operation state. A thread-bound opaque token identifies the reply until
acknowledgement or explicit operation cancellation. A stale token cannot address a new reply.

## Backend behavior

[ALSA PCM](https://www.alsa-project.org/alsa-doc/alsa-lib/group___p_c_m.html)
uses nonblocking `snd_pcm_writei` and requests 40 ms of buffering with software
resampling allowed. A short write keeps its suffix queued. Interruption and
backpressure return zero. On an underrun the adapter calls `snd_pcm_recover`
once and returns zero on success. A suspended device or failed recovery is an
error. The stage-specific errors retain the negative ALSA code.

[PulseAudio](https://www.freedesktop.org/software/pulseaudio/doxygen/context_8h.html)
starts an asynchronous connection without spawning a server. Pass `.None` for the
configured server or `.Some(c"unix:/path/to/socket")` for an explicit connection.
Each pump runs one [main loop](https://www.freedesktop.org/software/pulseaudio/doxygen/mainloop_8h.html)
iteration with blocking disabled. Once connected, it opens a [playback stream](https://www.freedesktop.org/software/pulseaudio/doxygen/stream_8h.html)
on the server's default sink and requests 40 ms total latency. The server may adjust
this value. Writes round writable bytes down to whole frames and request a copy so
PulseAudio retains no queue pointer. Connection and stream errors may first surface
during pumping. Error payloads use `pa_context_errno`. The host sets any timeout.

[miniaudio 0.11.26](https://github.com/mackron/miniaudio/tree/877ea4a7c2601c7b0f2a44e83dfac42e6470fea6)
is the numerical reference for the mixer. These adapters implement the public host
APIs directly. They use caller-driven pushes and pass samples through unchanged.
Conversion, routing and timing depend on the host. There is no device-level
numerical comparison or latency guarantee.

## Test without speakers

Linux workspace tests require both development packages. `blood test --release`
uses ALSA's null PCM, injects short writes and an underrun, and checks PulseAudio
frame counts and format validation without a server.

For the optional [PulseAudio example](../examples/linux-output/main.blood), the
`pulseaudio` executable must be available. Run as an ordinary user.

```sh
mkdir -p target
blood build linux_output.main --release -o target/linux-output
sh examples/linux-output/null-test.sh target/linux-output
```

The script starts a private server with a Unix socket and only a null sink. It runs
the example with that socket, stops its own server and removes its temporary state.
The example submits 8,192 silent frames each in mono and stereo, checks the queue
counts and waits for each drain, with a five-second timeout per stream.
It then submits a short block on a new stream and closes on the first pending drain
to exercise cancellation.
