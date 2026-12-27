# Mixing PCM

Add `Dep { name: "baudio" }` to a package in this workspace. The library uses no host capabilities.
The [offline example](../examples/offline/main.blood) is a complete program with error propagation.

## Prepare and render

1. Call `Mixer.new(format, max_voices)` once. The default format is 48,000 Hz stereo.
   The pool has 1 to 65,536 slots. Exhaustion returns `VoiceLimit` and leaves existing voices playing.
2. Build each `Clip` from a nonempty vector of finite, interleaved `f32` samples. Move it into
   `mixer.add` and keep the returned `ClipId`. Each voice reads the same immutable storage.
   `clip.peak()` reports the maximum absolute sample measured during validation.
3. Call `play` with that ID and `Options`. Keep the `VoiceId` to change it later. Call
   `render` with a mutable slice of whole frames. It overwrites **all** samples, including silence
   before delayed voices and after the last source finishes. An empty slice does nothing.
   A partial frame fails before any changes to the mixer or output.
4. A non-looping voice stops after the last source frame. `stop` also frees the slot.
   `is_active` includes paused and delayed voices. `remove` returns the clip when no voice uses it.
   Clip and voice IDs carry a generation so stale controls fail after reuse. Keep all IDs local to
   the mixer that created them.

The mixer has one owner. Apply controls between calls to `render`. Serialize cross-thread requests
in the host. Adding or removing clips, preparing buses, decoding whole files and allocating buffers
belong outside the audio callback. The renderer never grows the pool or frees a clip. Tests put zero
heap allocation and zero buffer copy budgets around calls using preallocated slices.

## Large voice pools

The pool tracks occupied slots with one bit per voice. Rendering skips vacant slots and retains a
stable ascending sum order as voices finish. `active_count()` includes every pending, paused,
playing or virtual voice. Use it to implement a host admission policy when the pool is full.

For a voice outside the audible region, pass `virtualized: true` to `play` or call
`mixer.set_virtual(id, true)`. The source clock, delay, fades, spatial smoothing, looping and
end-of-clip behavior continue without reading or mixing PCM. Restore it with
`mixer.set_virtual(id, false)` to resume at the correct fractional frame. The host chooses which
voices to virtualize. This preserves application-specific priorities and avoids hidden voice stealing.

Run `blood run --release many_sources.main` to try the [many-source example](../examples/many-sources).
It shares one impulse clip across 512 emitters. For each listener position it ranks squared
distances, giving a small preference to voices already audible. The nearest 32 play at steady
state. The incoming and outgoing sets overlap for 64 frames, so as many as 64 voices can
contribute during a transition. The host can replace this policy without changing the mixer.
The example checks allocation and copy budgets around selection and rendering. Its test verifies
the cursor of every voice after each block, including the 480 virtual ones.

## Frames and channels

- One frame has one sample per channel. A buffer of 512 samples at 48 kHz stereo lasts 256 frames.
  Valid formats have 1 through 254 channels and a positive sample rate.
- Matching channel counts retain interleaved order. Mono input duplicates to each output. Mono output
  averages all input channels. Other mismatches return `ChannelMismatch`. Multichannel data has no
  implicit speaker map or special LFE treatment.
- Stereo pan is clamped to `[-1, 1]`. Negative means left. The default `.Balance` attenuates
  the opposite channel. `.Pan` also adds that fraction to the near channel. The panner runs after
  mono expansion and is inactive on outputs other than stereo.
- Volumes and fade gains are nonnegative finite linear multipliers. Accumulation preserves headroom.
  For example, two full-scale coincident impulses can sum to 2. Keep reasonable levels and clip or
  limit at the output boundary. `mix_into` adds equal-sized finite raw sample slices to existing output.
  If a float operation overflows, the mixer recomputes that contribution with double precision
  and bounds it to the representable float range. This preserves headroom above unity while
  preventing an extreme intermediate level from turning a silent sample into a NaN.

## Channel conversion

Use a `ChannelMatrix` to prepare a mismatched multichannel source explicitly. For example, to
play a 5.1 clip through the default stereo mixer, run the conversion during setup.

```blood
let stereo = baudio.ChannelMatrix.standard(6, 2)?
let converted = stereo.convert(surround_clip, 64 * 1024 * 1024)?
let id = mixer.add(move converted)?
```

The limit applies to output payload bytes. Sample rate and frame count stay the same.
For blocks, call `matrix.process(mut output, input)` with equal frame counts and separate
buffers. It replaces the output without clipping or allocating.

`standard` covers all input and output counts from one to eight. It uses miniaudio's
rectangular conversion weights. Speaker order follows the [layout table](spatial.md#levels-and-rate)
with one distinction. For conversion, a stereo pair is front left and front right. For spatial
panning, it faces the sides. Matched speakers retain their signal. Unmatched speakers
contribute by shared direction. For instance, 5.1 to stereo sends half the center to each
front and half each side to the corresponding front, leaving LFE out. Mono input duplicates
to all outputs and mono output averages all inputs.

Use `from_speakers` to provide explicit input and output orders. For custom weights, start
with `ChannelMatrix.new(inputs, outputs)` (all zeroes, 1–254 channels on either side) or a
standard matrix. `set_weight(input_index, output_index, gain)` sets one signed coefficient.

## Time

Delay and fade lengths count **output frames**, one clock tick per frame across all channels.
A delay inserts silence before the fade starts. A fade of length N begins at its start gain on
frame 0 and reaches its end gain at frame N. Length zero selects the end gain at once. `fade_to`
replaces an envelope starting at the gain of the next frame. The independent volume multiplies it.
Pausing freezes the delay, source and fade. A zero volume advances them silently.

`fade_to(id, 0.0, frames)` leaves a looping voice active and silent. `fade_out(id, frames)`
frees its slot at the end of the ramp, or immediately for zero frames. Another `fade_to`
before the last ramp sample cancels retirement. A stream that runs out of input waits for more
data before continuing the fade.

`position` and `seek` count **source frames**. Pitch is a speed ratio in [1/256, 256]. A rational
clock tracks source rate times pitch over output rate. Pitch is rounded to multiples of 2⁻²⁰ and
unit pitch keeps the exact rate ratio. Fractional reads interpolate linearly. The last sample holds
until the end of a one-shot or interpolates toward the first sample of a loop. The initial read
starts at source frame zero. This low-latency path has no anti-aliasing filter, so downsampling can
alias. It has different delay and filtering from miniaudio's default resampler.

## Filtered streams

For rate conversion of a continuous stream, construct `Resampler.new(input_format, output_rate)`
once. Its four-pole Butterworth filter runs before downsampling or after upsampling, matching
the order and cutoff of miniaudio's default linear resampler. The filter uses two pairs of
double-precision trapezoidal integrators. This avoids unstable rounding of single-precision
feedback coefficients near Nyquist, especially for rates only a few hertz apart. The result
can differ slightly from miniaudio's direct-form arithmetic. Rates can differ by up to 256 times. The channel count stays
fixed and each channel has independent history. Use this converter in front of a queue, or for
offline preparation of clips. It is separate from the per-voice pitch control.

```blood
let converter = baudio.Resampler.new(.{ channels: 2, sample_rate: 44100 }, 48000)?
let need = converter.required_input_frames(256)
let input = Vec.filled(need * 2, 0.0f32)
let output = Vec.filled(512, 0.0f32)
let dst = output.view_of_mut()
let progress = converter.process(input.view_of(), mut dst)?
assert progress.written == 256
```

Advance the two buffers by `consumed` and `written` frames respectively, even when either is zero.
An output block can end before all input has been consumed. Conversely, upsampling can produce
more frames from history alone. A partial input or output frame fails before any state change,
as do non-finite samples in the consumed prefix. Unwritten output stays untouched.
The history starts with one silent input frame, even at equal rates. Feed explicit zeros at the
end if the delayed samples or filter tail matter. `reset` clears the clock and filter state.

Run `blood run --release rate_check.main` to test 120 closely spaced rate pairs. Each
case sends one unit impulse and then zeros, and checks all 524,288 output frames for finite
samples, the input frame count, the peak and the maximum magnitude over the final 16,384 frames.
The [driver](../examples/rate-check/main.blood) uses no audio device.

## Buses

`BusId.master()` is the default output. `add_bus(parent)` allocates a 128-frame scratch block
for the new bus. There are up to 256 buses including the master. Each bus has exactly one existing
parent, so the tree is acyclic. Voices mix in slot order and child buses sum into their parents in
reverse creation order. The master gain runs last. The renderer subdivides large requests internally.

Pass `bus` in the play options or call `route` between blocks. Use `set_bus_volume`, `fade_bus_to`
and `set_bus_paused` to control a subtree. Muting preserves time. Pausing an ancestor freezes all
its descendants, and resuming it respects each descendant's own pause state.

## Comparison

[Two independent drivers](../tools/samples/main.blood) render the same impulse, silence and
deterministic arithmetic signals. The [reference driver](../tools/reference/mixer.c) uses
`ma_fader_process_pcm_frames`, `ma_panner_process_pcm_frames` and `ma_mix_pcm_frames_f32`.
The original seven cases cover mono, stereo and four-channel streams, pan in both modes,
gain, fades and accumulation. Each plays 53 frames in blocks of 1, 3, 7, 2, 17 and 23 frames.

The spatial cases check two speaker gains and the Doppler ratio at nine placements,
then four directions on each default map from mono through eight channels. They use
`ma_spatializer_process_pcm_frames` with smoothing disabled. A movement case interrupts a
13-frame speaker transition after seven frames and checks the next 17. Two resampling cases exercise
44,100 → 48,000 Hz and 48,000 → 32,000 Hz. The reference uses `ma_linear_resampler` with
`lpfOrder = 0`. The Blood driver prepends one silent source frame to match the initial history
of that interpolator. This isolates rate conversion and interpolation from anti-alias filtering.
Two more cases compare the streaming converter at 44,100 → 48,000 and 48,000 → 16,000 Hz
with miniaudio's default fourth-order filter and its original startup history.
All 64 standard channel conversion pairs are also checked against `ma_channel_converter`.
Each uses an impulse per input channel and a final frame of simultaneous signed samples.

Five PCM cases compare the exact packed words from the Blood WAV writer with the result of
`ma_pcm_convert`, then compare the WAV reader's floats with miniaudio's decoded samples.
There are 53 samples per encoding, including positive and negative headroom. The integer modes
use no dither. Packed words must match bit for bit, including float32.

By default the reference uses miniaudio's portable scalar math (`MA_NO_SSE2`, `MA_NO_AVX2`,
`MA_NO_NEON`) and `MA_USE_REFERENCE_CONVERSION_APIS`. To diagnose CPU-specific behavior,
add `--native-reference`. This intentionally keeps the same strict thresholds and can exit
with differences on x86. Two effects are known.

- `ma_rsqrtf` uses approximate `RSQRTSS` to normalize the listener basis. Blood uses a
  square root and division.
- The SSE2 S16 packer multiplies before saturating integer lanes. Negative headroom can
  produce −32,768 on aligned groups of eight samples. The scalar tail and baudio clip before
  scaling and produce −32,767. See [PCM conversion](wav.md#convert-raw-samples).

The [comparator](../tools/compare.py) verifies the header's SHA-256 and parses the binary32 bits
printed as unsigned integers. Wrong labels, counts, non-finite numbers, process failures or an
absolute sample error over 10⁻⁶ fail the check. It reports the worst frame and channel starting
from zero. These cases measure the selected DSP operations. Scheduling, bus routing, clip lifetimes
and block partition invariants have separate Blood tests. No benchmark or timing is implied.

To run the same check in WebAssembly, use a Clang build with the WebAssembly target,
`wasm-ld` and Node 22 or later. This exercises the mixer through WASI with standard output only.

```sh
blood build samples.main --release --target wasm32-wasip1 -o target/samples.wasm
python tools/compare.py --candidate target/samples.wasm
```

## Measure block cost

`blood bench tools/benchmarks --samples 9 --warmup-ms 50 --min-ms 10` runs the
[benchmark scenes](../tools/benchmarks/mix.blood). Each iteration renders 256 stereo frames
at 48 kHz. The two ordinary mixes use 32 and 256 independently panned voices with one shared
mono clip. The third uses 128 placed sources with Doppler. Setup runs before the timed loop.
For comparisons, run both revisions on the same idle host with the same compiler and CPU target.
These synthetic workloads do not measure device latency.
