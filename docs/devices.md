# Connecting an output

`baudio` has no device dependency. If the host already supplies a mutable interleaved float slice
for each callback, call `mixer.render(mut block)?` directly. Allocate clips, buses and scratch
buffers first. A host that needs separate channels can render once and use
`baudio.device.copy_channel` for each output plane.

## Buffering without a device

The optional `baudio.device` package has no FFI or host capabilities. Its `Queue` connects
different producer and consumer block sizes. It owns a bounded interleaved FIFO, measured in
frames. The capacity is chosen once at setup and cannot exceed 16,777,216 scalar samples.

- `queue.render(mut mixer, limit)` writes directly into free space. It returns the number of
  frames produced. A full queue leaves playback time unchanged.
- `queue.write(input)` accepts whole frames from another PCM producer. Keep any unaccepted tail.
- `queue.read(mut block)` fills the requested output, zeroes any underrun and returns the
  actual number of frames read. `underrun_frames()` tracks the missing frames.
- For a push API, borrow `queue.peek(limit)` and call `queue.consume(accepted)` only after a
  successful submission. A wrapped queue can have two contiguous regions. Call again for the second.
- `clear()` discards pending data and preserves the underrun counter.

The queue and mixer are single-owner objects. The host must serialize access. A typical output
thread applies commands between blocks, renders the next block and submits it. Keep disk I/O,
decoder setup, buffer growth and blocking system calls out of real-time callbacks.

On Linux, see [ALSA and PulseAudio](linux.md) for the corresponding push APIs, dependencies
and null-device checks.
On macOS, the [Core Audio adapter](coreaudio.md) uses three reusable output buffers.
For a browser or another host language, see [Web Audio and the native ABI](web.md).

## Windows shared playback

`baudio.device.wasapi` calls the Windows COM interfaces from Blood. The adapter opens the
default shared render endpoint in float32 mono or stereo, 8 to 384 kHz, with system format
conversion enabled. An endpoint can reject a requested format. There is no capture, exclusive
access or device selection.

Use the [local workspace integration](../README.md#local-device-integration) for this adapter.
Blood 0.0.23 restricts the raw memory access needed by COM to reviewed local packages.

Run `blood run --release wasapi_probe.main` on Windows to explicitly open a device, submit
4,096 frames of silence, wait for the queue to drain and close. The [probe](../examples/wasapi-probe)
shows the package grants, `std.Unsafe` and `Api` wiring, and linear resource cleanup.
The ordinary test suite never opens an endpoint.

1. Open `Output` on the thread that will service and close it. Request zero frames to accept
   the engine's default period, or a buffer of up to two seconds. Read `capacity()` for the
   actual number of frames.
2. Defer `Output.close(move output)`. Fill the queue, prime the endpoint with `write` and call
   `start`. The client checks current padding and submits only the available contiguous prefix.
3. Refill while running. A zero return from `write` means the queue was empty or no space was
   available. Schedule the next attempt outside the audio callback. `pending()` reports frames
   still held by the engine. Finite samples are clipped to ±1 at this boundary, and non-finite
   samples become silence.
4. Call `stop` to pause. Drain before closing if the tail matters. A native error reports its
   stage and HRESULT. After device invalidation, close the stream and open a new one.

This implementation follows the [Windows shared rendering model](https://learn.microsoft.com/en-us/windows/win32/coreaudio/rendering-a-stream)
and the [IAudioClient initialization contract](https://learn.microsoft.com/en-us/windows/win32/api/audioclient/nf-audioclient-iaudioclient-initialize).
It uses the Windows SDK interface layout directly. All COM calls are confined to the WASAPI package.
