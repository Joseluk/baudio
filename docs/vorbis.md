# Ogg Vorbis in memory

Add `Dep { name: "baudio.vorbis" }` to a Blood package that uses baudio.
The optional decoder requires no host capabilities. It accepts a complete
Ogg byte slice and returns interleaved float PCM at the source rate.

```blood
let clip = baudio.vorbis.decode(data, 16 * 1024 * 1024)?
let id = mixer.add(move clip)?
```

The second argument is a byte budget for the decoded sample buffer. A clip
with `frames` frames needs `frames * channels * 4` bytes. The decoder checks
the timing of all packets and the budget before allocating that buffer.
It returns `baudio.vorbis.Error.TooLarge` when a limit is exceeded. Input,
setup tables and scratch buffers are separate from the sample budget.

## Read in blocks

```blood
let reader = baudio.vorbis.Decoder.open(data)?
let format = reader.format()
let total = reader.frames()
let storage = Vec.filled(512 * format.channels, 0.0f32)
let block = storage.view_of_mut()
let count = reader.read_into(mut block)?
```

Keep `data` alive for the lifetime of the reader. Opening scans the entire
stream and allocates setup and scratch storage. `frames()` is the total
duration in frames. Reads advance sequentially and return a frame count.
Use only the first `count * format.channels` samples. The tail stays
untouched. An empty request or end of stream returns zero. An output length
that splits a frame returns `PartialFrame` without consuming input.

Floor and residue payloads are decoded during reads. On a packet error,
discard that output and reader. Earlier blocks in the same call may already
have been written. Subsequent reads return `InvalidPacket`. The decoder
reuses packet and transform storage, but work per request varies. Decode
off the audio thread. There is no seek, streaming input or damage recovery.

## Supported profile

- One Ogg version 0 logical stream from beginning to end, with mono or
  left/right stereo Vorbis I. Packets may span pages.
- Power-of-two blocks from 64 to 8192 samples, short/long transitions,
  floor 1, residues 0/1/2, mapping 0 with one submap and up to one stereo
  coupling step. Ordered and sparse Huffman codebooks and lookup types
  0/1/2 are supported.
- The first audio packet primes the overlap. Subsequent packets advance
  by one quarter of the sum of neighboring block sizes. The timeline
  starts at zero. Each intermediate page position must match the last
  completed packet. The final granule may trim up to the entire last
  advance. Empty clips, offset starts, edits spanning multiple advances
  and chained or multiplexed streams are unsupported.
- The parser requires complete packets, including floor and residue data.
  It rejects early packet ends even where a general Vorbis player could
  conceal the loss or decode a peeled stream. Residue partition sizes must
  be multiples of the corresponding vector dimensions. Comments are
  length-checked and skipped without interpreting their text.

The reader checks page magic, flags, serial, sequence, CRC, continuation,
lacing and end-of-stream placement. It rejects empty pages, trailing data,
out-of-range setup references, invalid code trees, duplicate floor
positions, inconsistent block transitions and impossible granules.
`Truncated`, `BadChecksum`, `InvalidGranule` and the other
[typed errors](../pkg/baudio/vorbis/ogg.blood) identify the failed check.

| Resource | Limit |
| --- | ---: |
| Compressed input | 64 MiB |
| Any reassembled packet, including a header | 1 MiB |
| Codebook entries across the setup, including unused entries | 262,144 |
| Dimensions per codebook | 64 |
| Expanded codebook vector components across the setup | 1,048,576 |
| Absolute component value | 10¹⁵ |
| Floor points including endpoints | 65 |
| Decoded samples, including both channels, for either API | 67,108,864 (256 MiB as f32) |

## Verification

Run the pure Blood tests from the workspace root.

```sh
blood check
blood lint
blood test pkg/baudio/vorbis --release
```

The [fixture builder](../pkg/baudio/vorbis/fixture_tests.blood) packs
deterministic noise and silence into fresh Ogg pages. Tests check the
samples against a direct cosine sum, cross both window transitions, cover
truncated prefixes and mutate packets behind repaired checksums.

For an independent comparison, install Python 3 and FFmpeg with the
libvorbis encoder. On Windows use `target/vorbis-check.exe` in both commands.

```sh
mkdir -p target
blood build vorbis_check.main --release -o target/vorbis-check
python tools/compare_vorbis.py --candidate target/vorbis-check
```

For a second, independent float comparison, use libvorbisfile directly. On Ubuntu install
`libvorbis-dev` and run the following commands.

```sh
clang tools/reference/vorbis.c -lvorbisfile -o target/vorbis-reference
python tools/compare_vorbis.py --candidate target/vorbis-check --vorbisfile target/vorbis-reference
```

Recent FFmpeg builds with a floating-point libvorbis decoder also support
`--decoder libvorbis`. The FFmpeg 6.1 wrapper on Ubuntu returns 16-bit intermediate audio.
The comparator detects that conversion and keeps the original float tolerance.

[The script](../tools/compare_vorbis.py) generates eight in-memory cases
at 8–48 kHz with silence, separate impulses and seeded aperiodic noise.
FFmpeg encodes them with a 20 ms page target so it can also resolve
end trimming on short inputs. The script checks the final granule, exact
frame count, format, stereo impulse positions and every sample. The Blood driver also
compares 197-frame reads against the whole clip bit for bit. Limits
are `2e-6` peak absolute error and `2e-7` RMS error per case.

On Windows with Blood 0.0.23 and FFmpeg 9.0.2 both decoders matched all
frame counts and channel positions. The largest peak error was `8.94e-8`
and the largest RMS error was `1.8e-8`. These results cover the generated
cases only. See [references and formulas](vorbis-notice.md).
