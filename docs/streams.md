# Streaming voices

A stream lets one mixer voice consume PCM in pieces. It can share a bus, fade or move in
the same scene as the resident clips. Run `blood run stream.main` for an
[offline example](../examples/stream/main.blood) that feeds a 24 kHz WAV through 97 frames
of input storage to a 48 kHz stereo mix.

## Input and output have different clocks

Use `mixer.add_stream(source_format, capacity)` during setup. Capacity counts **input frames**
and must hold at least two for linear interpolation. The upper limit is 16,777,216 scalar
samples per stream. The channel conversion rules are the same as for [clips](mixer.md#frames-and-channels).
Each stream retains its own preallocated interleaved buffer.

```blood
let stream = mixer.add_stream(.{ channels: 1, sample_rate: 24000 }, 2048)?
let voice = mixer.play_stream(stream, .{ volume: 0.5 })?
let accepted = mixer.write_stream(stream, [1.0, 0.0, -0.5])?
assert accepted == 3
mixer.finish_stream(stream)?
```

You can prime the buffer before starting a voice. `stream_info(stream)?.free()` gives how many
input frames will fit. `write_stream` stores the prefix that fits and returns its length in
frames. Retain the remaining input. Partial interleaved frames and non-finite samples in the
accepted prefix fail before the write.

Only the mixer owner may submit PCM. Keep disk reads and unpredictable decoder work on a
producer thread. Hand completed blocks to the owner for submission between renders. A host
with its own output clock can put [a device queue](devices.md) after the mix. Its capacity
and underruns then count **output frames**, independently of every source.

## Starvation and EOF

- A short input buffer does not end playback. With insufficient data for a sample, the
  affected voice contributes silence. The cursor, gain and movement ramps wait for input.
  Other voices continue. `underrun_frames` counts these missing output frames.
- Linear interpolation may retain one lookahead frame. A high playback rate can skip past
  all queued data. The remaining skip survives the refill. `consumed` counts actual input
  frames retired, while `position(voice)` includes any pending skip.
- Call `finish_stream` after the last write. Only then may the mixer hold the final frame
  for fractional reads. Draining the input retires the voice. Writing after EOF returns
  `StreamEnded`. An empty finished stream contributes no underruns.
- A paused stream keeps its buffer intact. A virtual or muted stream retires frames normally.
  A stream has one live voice at a time. Looping and direct voice seeks return `NonSeekable`.
  To seek, stop the voice, reset the stream and reposition the decoder before submitting more data.
- `stop` keeps unconsumed PCM. Starting another voice on the same stream begins at the oldest
  queued whole frame. `reset_stream` clears the queue, counters and EOF state. `remove_stream`
  releases its storage and invalidates the ID. Both require an inactive stream. Release storage
  outside the callback.
