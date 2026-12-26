# Vorbis implementation notes and attribution

The decoder, fixtures and comparison driver are original work under the
[baudio MIT license](../LICENSE). No external codec code, tables, compressed
fixtures or recordings are bundled.

## Format references

- Xiph.Org Foundation, [Vorbis I specification](https://xiph.org/vorbis/doc/Vorbis_I_spec.html),
  July 4, 2020 revision, sections 2–5 and 7–10, appendix A and colophon.
  The colophon permits use and distribution of the specification and independent
  implementations under other licenses. Xiph.Org maintains the specification
  and reserves certification of compliance.
- Xiph.Org, [Ogg logical bitstream framing](https://xiph.org/ogg/doc/framing.html),
  Ogg version 0, page copyright 1994–2005. The checksum uses the direct
  polynomial `0x04c11db7`, zero initial state, zeroed checksum bytes and
  no final XOR.

These references describe the wire format and synthesis rules. The
[miniaudio revision used for baudio](../THIRD-PARTY-NOTICES.md) has no
built-in Vorbis implementation. The optional comparison runs an independently
installed FFmpeg with libvorbis support through pipes. The optional
[float oracle](../tools/reference/vorbis.c) links libvorbisfile separately.
Neither library is linked into baudio.

## Numerical conventions

For a block of length `n` the decoder reconstructs `n/2` spectral values per
channel. Codebook floats use the signed magnitude times
`2^(exponent - 788)`. A lookup-1 lattice uses the largest positive integer
`b` with `b^dimensions <= entries`. Floor 1 uses integer line interpolation
truncated toward the starting ordinate. We generate the inverse dB gains with
`exp((i - 255) * (140 / 256) * 0.11512925)` for indices 0 through 255,
matching the scale of section 10.1.

The inverse MDCT uses the following unnormalized cosine sum over
`0 <= k < n/2`, tested directly in
[transform_tests.blood](../pkg/baudio/vorbis/transform_tests.blood).

```text
x[t] = sum X[k] cos((2 pi / n) (t + 1/2 + n/4) (k + 1/2))
```

[transform.blood](../pkg/baudio/vorbis/transform.blood) evaluates that sum by
pairing each even coefficient with the reversed odd coefficient. For
`0 <= j < n/4`, define `r[j] = exp(i (2 pi / n) (j + 1/8))`. The real and
imaginary parts of the following expression are the even and reversed odd
elements of the DCT-IV.

```text
z[j] = (X[2j] - i X[n/2 - 1 - 2j]) r[j]
y[k] = r[k] sum z[j] exp(i (8 pi / n) j k)
```

A positive-sign radix-2 FFT supplies the inner sum. Reflection and sign
changes give the full block. For adjacent block lengths `p` and `n`, set
`s = min(p, n)`. The shared overlap uses `s/2` samples of
`w[j] = sin((pi/2) sin²(pi (j + 1/2) / s))`, reversed on the outgoing side.
The longer block contributes an additional `abs(p - n) / 4` samples at
unit gain. The resulting advance is `(p + n) / 4` frames before final trim.
