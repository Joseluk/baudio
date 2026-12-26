# MP3 in memory

Add `Dep { name: "baudio.mp3" }` to use the optional decoder. It depends only on
`baudio`, has no host capabilities and accepts a borrowed byte slice. Run decoding
off the audio thread. No file, device, external program or native codec is needed.

```blood
let info = baudio.mp3.probe(data)?
let clip = baudio.mp3.decode(data, 16 * 1024 * 1024)?
```

`probe` checks the frame chain and timing metadata. Its `Info` has `format`,
`frames`, `delay` and `padding`. All counts are PCM frames per channel.
`decode(data: [u8], max_bytes: u64) -> baudio.Clip fails { Error }` checks the
compressed payload as well. It preserves the encoded rate and returns mono or
interleaved left/right f32 samples with headroom. It applies no ReplayGain,
clipping or resampling.

## Read blocks

```blood
let reader = baudio.mp3.Decoder.new(data)?
let channels = reader.info().format.channels
let storage = Vec.filled(257 * channels, 0.0f32)
let block = storage.view_of_mut()
while true {
    let count = reader.read_into(mut block)?
    if count == 0 { break }
    // Consume block[..count * channels] here.
}
```

Keep the original bytes alive and unchanged. Construction scans the complete
input and allocates fixed working storage. Reads advance sequentially and need
no further allocation. A short read leaves the unused tail untouched. Zero
means end of stream or an empty destination. An incomplete interleaved frame
fails with `PartialFrame` before advancing. On compressed data failure discard
the partially written block and the reader. Further reads fail with `InvalidData`.
There is no seeking or incremental input.

## Accepted streams

| Layer III version | Rates in Hz | PCM frames per audio frame | Joint stereo |
|---|---|---:|---|
| MPEG-1 | 32000, 44100, 48000 | 1152 | Mid/side, intensity, or both |
| MPEG-2 | 16000, 22050, 24000 | 576 | Mid/side |
| MPEG-2.5 | 8000, 11025, 12000 | 576 | Mid/side |

- Mono, stereo and dual channel use the same decoder. Bitrate may change at each
  frame. Indexed rates span 32–320 kbit/s for MPEG-1 and 8–160 kbit/s otherwise.
  Byte padding, the bit reservoir, long, start, short, stop and mixed blocks
  are supported, except for mixed blocks at 8000 Hz.
- One leading ID3v2.2–2.4 tag and one trailing 128-byte ID3v1 tag may surround
  the stream. Tag bodies are skipped. The parser advances by exact frame sizes
  and rejects trailing junk, truncation and channel-count or rate changes.
  It skips the two protection bytes in CRC frames without verifying the CRC.
- Other layers, free-format bitrates, emphasis, low-rate intensity stereo and
  8000 Hz mixed blocks return explicit `Unsupported*` errors. MPEG-1 intensity
  requires matching block layouts. There is no resynchronization, damaged-frame
  concealment or checksum-based corruption detection.

## Timing

A first-frame Xing or Info marker at the main-data offset identifies a metadata
frame only when the side information declares no coded audio or reservoir dependency.
Such a frame is excluded from PCM. The optional frame count must equal the number of
physical audio frames. A recognized LAME, Lavc or Lavf extension with a nonzero
packed delay/padding field supplies two 12-bit counts. Following dr_mp3, the
reader drops `encoder_delay + 529` frames from the start and
`max(encoder_padding - 529, 0)` from the end. The 529 frames compensate for
the synthesis delay. The remaining length must be positive. Complete audio
frames hidden by trimming still pass through the decoder.

Without that extension both trim counts are zero. Untagged MP3 retains the full
coded duration, including any encoder priming and tail. The decoder does not
infer trim from silence, VBRI or ID3 metadata.

## Bounds and decoding

Encoded input and whole-clip PCM each have a 256 MiB limit. `max_bytes` further
limits the single returned sample buffer. Before allocating it, the decoder
checks `frames <= min(max_bytes, 268435456) / 4 / channels`. A tag count never
determines an allocation. Use block reads for larger decoded lengths. The input,
caller buffers and fixed scratch storage are separate from that budget. Scratch
includes 2048 bytes for main data, 2304 f32 samples for one decoded frame and
fixed f64 tables and histories. A stream may reference at most 511 previous
unconsumed whole bytes. Each frame is at most 1441 bytes.

All failures use `baudio.mp3.Error`. Header, length and metadata checks happen
during the scan. Reading validates the side information, reservoir, Huffman
regions, scale bits and each part's bit limit. An incomplete trailing count1
quadruple is stuffing. Invalid pair data fails. As with other entropy-coded
formats, some damaged data is indistinguishable from valid symbols.

For a signed coefficient `q`, requantization uses
`sign(q) * abs(q)^(4/3) * 2^((global_gain - 210 - step * factor - 8 * subgain) / 4)`,
with scale step 2 or 4 and the applicable pre-emphasis. Short bands are
interleaved by window. Mid/side uses `(M ± S) / sqrt(2)`. MPEG-1 intensity
uses complementary pan ratios above the last coded right band in each window.
After alias reduction the decoder applies a windowed IMDCT with 18 or 6 inputs
and kernel `cos(pi * (2i + 1 + N) * (2k + 1) / (4N))`. It overlaps successive
blocks and inverts odd time samples in odd subbands. The synthesis matrix uses
`cos(pi * (i + 16) * (2k + 1) / 64)`. Each PCM sample sums 16 windowed history
terms scaled by `1 / 65536`. See [sources and table generation](mp3-notice.md).

## Verification

Run from the repository root with Blood 0.0.23. The optional comparison needs
Python 3, Clang and FFmpeg with libmp3lame and mp3float. Create `target` first and
append `.exe` to both binary paths on Windows.

```sh
blood check
blood lint
blood test baudio.mp3 --release
blood build mp3_check.main --release -o target/mp3-check
python tools/compare_mp3.py --candidate target/mp3-check
```

The [driver](../examples/mp3-check/main.blood) checks 257-frame reads against
whole clips. The [comparison](../tools/compare_mp3.py) builds temporary silence,
impulses and deterministic aperiodic noise at all nine rates. It also constructs
MPEG-1 spectral impulses for intensity and mixed blocks. It inspects actual coding
modes, requires exact channel order and length, and compares each interleaved
sample with FFmpeg without alignment shifts. Per-case limits are `1e-5` peak
absolute error and `1e-6` RMS. The second reference builds [miniaudio](../tools/reference/decoder.c)
with `MA_DR_MP3_FLOAT_OUTPUT` to avoid its default 16-bit intermediate quantization.
For that comparison the limits are `1e-6` peak and `2e-7` RMS. Use `--header path/to/miniaudio.h`
for a pre-downloaded pinned header, or `--ffmpeg-only` to skip this second reference.

A Windows run with FFmpeg 9.0.2 passed all 18 cases with worst peak `1.76e-6`
and worst RMS `2.30e-7`. Against the float miniaudio reference the corresponding
errors were `3.73e-7` and `3.84e-8`. These fixtures cover
selected combinations of rates, coding modes and bitrates, including a 311-frame
gapless clip. They are not an exhaustive conformance suite.
