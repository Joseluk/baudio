# PCM and WAV in memory

Use `decode_wav` to make a mixer clip and `encode_wav` to write a new byte vector. Both allocate.
They keep the sample rate, channel count and interleaving. They discard metadata.

Run `blood run wav_example.main` for an [end-to-end example](../examples/wav/main.blood).
It packages a mono impulse as 24-bit WAV, loads it under a memory limit, creates a delayed stereo
mix, and pulls more frames than the queue holds to demonstrate silent padding.

```blood
let clip = baudio.decode_wav(bytes)?
let packed = baudio.encode_wav(clip, .S24)?
```

## Read by frame

For large files, keep the input bytes alive and parse once during setup. The resulting `baudio.Wav`
borrows its sample data. Use `format()`, `encoding()` and `frames()` to inspect it. Each read starts at
an absolute frame. A stereo block of 256 frames holds 512 samples.

```blood
let wav = baudio.Wav.parse(bytes)?
let block = Vec.filled(256 * wav.format().channels, 0.0f32)
let dst = block.view_of_mut()
let first = 0u64
while first < wav.frames() {
    let count = wav.read_into(first, mut dst)?
    // Use dst[..count * wav.format().channels] here.
    first += count
}
```

`read_into` returns the number of frames written and leaves the rest of the block untouched.
It returns zero at the end or for an empty buffer. Seeking past the end fails with `InvalidFrame`.
The output must hold a whole number of frames. A partial frame or a nonfinite float in the requested
range fails before any write. Reads need no allocation, locks, file access or device.

## Convert raw samples

`baudio.Encoding` provides `bytes_per_sample()`, `encode_into(mut bytes, samples)` and
`decode_into(mut samples, bytes)`. These take borrowed slices. Byte length must equal sample count
times sample width. Both operations leave the destination untouched on `PcmError.InvalidLength` or
`PcmError.InvalidSample`. Floats must be finite.

Integer conversion follows the [miniaudio 0.11.26 scalar reference](https://github.com/mackron/miniaudio/blob/877ea4a7c2601c7b0f2a44e83dfac42e6470fea6/miniaudio.h#L45480-L47057)
with dithering disabled. For encoding, clamp the input to `[-1, 1]` to get `x`, then truncate the
result toward zero. For decoding, `n` is the stored integer. All multibyte values use little endian.

| Encoding | Bytes | Decode | Encode |
|---|---:|---|---|
| U8 | 1 | `n * (2 / 255) - 1` | `(x + 1) * 127.5` |
| S16 | 2 | `n / 32768` | `x * 32767` |
| S24 | 3 | `n / 8388608` | `x * 8388607` |
| S32 | 4 | `n / 2147483648` | `x * 2147483647` in f64 |
| F32 | 4 | IEEE binary32 | Preserve finite bits, including values outside unit range |

U8 silence encodes to 127 and decodes slightly below zero. Signed integer peaks use symmetric
encoding scales, so integer round trips can lose precision. S32 decoding rounds to f32, where the
largest positive integer becomes 1.0. Use F32 to preserve headroom or exact finite sample bits.

S16 uses the same scalar contract for every sample. For an input of −1.25 the result is
−32,767, whether it appears in the middle or at the end of a block. The optional
`--native-reference` diagnostic can expose a one-unit difference in miniaudio's SSE2 path
for aligned groups of eight. This choice keeps packed output independent of host alignment
and block size.

## Accepted WAV files

The reader checks the entire little-endian RIFF/WAVE chunk table before returning a view. It requires
the exact RIFF length, one `fmt ` before one nonempty `data`, and the pad byte after each odd chunk.
Unknown chunks are skipped. A single optional `fact` must give the actual frame count. The byte rate,
frame stride, sample width and data length must agree. The mixer accepts 1 through 254 channels and
a nonzero sample rate. All RIFF sizes and the byte rate must fit in 32 bits.

The reader accepts PCM and IEEE float formats with 16-byte headers or 18-byte headers with zero
extension size. A 40-byte extensible header needs a 22-byte extension, a PCM or IEEE float subtype,
and valid bits equal to the container width. A nonzero channel mask must have one bit per channel.
The writer uses extensible headers with a zero mask above two channels and writes `fact` for F32.
Speaker positions are neither inferred nor reordered. Compressed formats, RF64 and big-endian RIFX
are outside this subset.

WAV operations fail with `baudio.WavError`. The reader rejects inconsistent lengths before allocating
sample storage. Whole decoding needs four bytes per verified sample, so a valid U8 file can expand
to four times its payload size. Use `wav.decode(max_bytes)` to cap the decoded float buffer and
get `TooLarge` before allocation. Use `read_into` for constant sample storage across arbitrary lengths.
