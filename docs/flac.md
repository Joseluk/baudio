# Native FLAC decoding

Add `Dep { name: "baudio.flac" }` and `Dep { name: "baudio" }` to a workspace package.
The [reader](../pkg/baudio/flac) is pure Blood with no external codec or host capabilities.
It follows [RFC 9639](https://www.rfc-editor.org/rfc/rfc9639.html). The host supplies bytes
and decides when to read, decode and refill playback buffers.

## Load a clip

```blood
let info = baudio.flac.probe(bytes)?
let clip = baudio.flac.decode(bytes, 32 * 1024 * 1024)?
assert clip.format() == info.format
let id = mixer.add(move clip)?
```

`probe` reads STREAMINFO and checks the metadata directory without allocating. The reported
`frames` count is zero if unknown. Whole decoding checks the declared count when present and
enforces the **decoded float payload** limit even when the stream omits its length.
`TooLarge` means the output would exceed the supplied byte limit. It does not measure total
process memory. Allow for input storage, vector capacity, one decoded block and, for streams
with an MD5, another packed integer buffer for verification. The checksum covers the original
signed samples before float conversion. The output format remains interleaved `f32`, so integer
depths above 24 bits can lose precision.

## Decode by block

```blood
let reader = baudio.flac.Decoder.open(bytes)?
let channels = reader.info().format.channels
let storage = Vec.filled(512 * channels, 0.0f32)
let block = storage.view_of_mut()
while true {
    let count = reader.read_into(mut block)?
    if count == 0 { break }
    // Consume block[..count * channels] before reusing it.
}
```

The input remains borrowed. `open` allocates one planar block of signed 64-bit samples, at most
65,535 frames × 8 channels. Further reads allocate no storage. Keep the decoder on a producer
thread and pass ready PCM to the mixer or [output queue](devices.md). One call can decompress
a whole FLAC frame even when the destination is small. A read returns the actual number of PCM
frames and leaves the unused tail intact. An empty destination consumes nothing.

`position()` counts PCM frames consumed. `is_finished()` recognizes the end of the last verified
block even if STREAMINFO omitted its frame count. `seek(frame)` reuses the current block or scans frames
from the current position or start. It uses no seek table. Seeking beyond a known length fails
without moving. Beyond an unknown length it stops at EOF and returns `InvalidFrame`.
`reset()` rewinds without reallocating. If a seek encounters a bad compressed block,
the cursor stops at the last verified boundary. A backward seek can re-read earlier valid frames.

Both paths verify frame numbering, format consistency, header CRC-8, padded frame CRC-16 and
sample ranges. After a read error discard the destination for that call. Earlier frames in that
block may already have been written. The incremental API skips the stream-wide MD5 so any
range can be read with one block of scratch.

## Format scope

- Native `fLaC` streams with a constant format, one through eight channels and signed 4–32 bit
  samples. Independent channels and the three stereo decorrelations are supported, including
  a 33-bit side channel.
- Constant, verbatim, fixed and LPC subframes, wasted bits, both Rice parameter widths and escaped
  partitions. For compatibility with FFmpeg the decoder accepts a first residual partition used
  entirely for warm-up samples. Its parameter is still consumed.
- Fixed and variable block sizes with canonical frame or sample numbers. Frames must fit the
  declared maximum, or 16,777,215 encoded bytes when the maximum is unknown. A final short
  block is allowed. Optional metadata payloads are skipped. There is no tag interpretation,
  changing format, Ogg FLAC, ID3 prefix, concatenation or FLAC writer.

## Reproduce the comparison

Use Python 3, Clang and an FFmpeg build with the FLAC encoder. FFmpeg only encodes synthetic test
data. It is not part of the library.

```sh
mkdir -p target
blood build flac_check.main --release -o target/flac-check
python tools/compare_flac.py --candidate target/flac-check
```

Use `target/flac-check.exe` on Windows. The same `--header` option as the
[mixer comparison](mixer.md#comparison) supports a local copy of the exact miniaudio revision.
The [generator](../tools/compare_flac.py) constructs signed impulses, silence, finite steps and
deterministic noise, with 1, 2, 4 and 6 channels at 16 or 24 bits. The [Blood driver](../examples/flac-check)
compares whole decoding with 317-frame reads. The script compares both that result and
[miniaudio's FLAC output](../tools/reference/decoder.c) byte for byte with float32 values calculated
from the source integers. No stored audio assets are required.
