# Choose a decoder from bytes

Add `Dep { name: "baudio.files" }` and `Dep { name: "baudio" }` to an application in this
workspace to use a single entry point for [WAV](wav.md), [native FLAC](flac.md),
[MP3](mp3.md) and [Ogg Vorbis](vorbis.md). If an application needs only one codec,
its individual package is enough. All decoders run in Blood on memory supplied by the
caller. Applications own file I/O and lifetime.

## Whole clips

```blood
let clip = baudio.files.decode(bytes, 32 * 1024 * 1024)?
let id = mixer.add(move clip)?
let voice = mixer.play(id, .{})?
```

The second argument limits **decoded float payload bytes**, excluding input data, working
memory, checksums and allocator overhead. The selected codec can impose tighter bounds.
A stereo clip at 48 kHz requires 384,000 payload bytes per second. Inspect
`baudio.files.Error` for the underlying codec error. For example, a truncated FLAC
metadata block reports `.Flac(.Truncated)`.

`identify(bytes)` selects a parser using the initial RIFF, fLaC, OggS, ID3 or Layer III
signature. It does not validate the rest of the stream. Ogg pages are passed to Vorbis.
Unsupported codecs, container variants and damaged data can fail during open or decode.

## Streaming PCM from an in-memory file

```blood
let reader = baudio.files.Decoder.open(bytes)?
let stream = mixer.add_stream(reader.format(), 2048)?
let staging = Vec.filled(2048 * reader.format().channels, 0.0f32)
let block = staging.view_of_mut()
let _ = reader.refill(mut mixer, stream, mut block)?
let voice = mixer.play_stream(stream, .{})?
```

Keep the encoded bytes alive. `format()`, `codec()`, `position()`, `frames()` and
`is_finished()` describe the reader. Positions and lengths count **source frames**.
A native FLAC stream may declare an unknown duration, reported as `.None`.

- `read_into(mut block)` writes interleaved floats and returns the number of frames.
  A short read leaves the suffix untouched. An empty block is harmless. A partial frame
  returns `PartialFrame` without consuming any input.
- `refill` combines a read and a [stream write](streams.md) for a single-owner host.
  It decodes only enough frames to fit in the mixer stream and the staging buffer.
  Call it again as the mixer frees space. A full stream returns zero and preserves the
  decoder position. At EOF it calls `finish_stream` so playback can retire after the tail.
- Decode outside real-time callbacks. For separate producer and render threads, use
  `read_into` on the producer, hand off the PCM through your host and call `write_stream`
  on the mixer owner. Do not share the queue or mixer unsafely between threads.
- A compressed-data or sample error can occur after earlier samples in the destination
  were written. Discard that block and reader. Further reads fail with `Failed`.

The [end-to-end driver](../examples/file-check/main.blood) compares a 311-frame stream with
a whole clip in 127-frame output blocks, including gain, delay, pan and a fade. Reproduce
it with Python 3 and FFmpeg including its FLAC, libmp3lame and libvorbis encoders.

```sh
mkdir -p target
blood build file_check.main --release -o target/file-check
python tools/check_files.py --candidate target/file-check
```

Use `target/file-check.exe` on Windows. The same script accepts a WASI executable with
the `.wasm` extension, built using `--target wasm32-wasip1`. Its input consists only of
synthetic impulses and seeded noise created at run time.
Add `--library target/baudio.so` (or `target/baudio.dll` on Windows) and
`--module target/baudio.wasm` to check the [native and WebAssembly bridge](web.md)
against the dry samples. These checks also reject a decoded byte budget one byte too small.
