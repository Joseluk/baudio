# Spatial voices

Call `mixer.place(voice, emitter, frames)` to position an active sound. A first placement normally
uses zero frames. Pass a nonzero duration on subsequent updates to smooth speaker gains. A call to
`mixer.set_listener(listener, frames)` recalculates all placed voices. Ordinary voices keep their
own gain and pan. `unplace` removes the spatial gains and Doppler shift immediately.

```blood
mixer.set_listener(.{ position: .{ x: 1.0 }, forward: .{ z: -1.0 } }, 0)?
mixer.place(voice, .{ position: .{ x: 5.0 }, velocity: .{ x: -3.0 } }, 0)?
mixer.place(voice, .{ position: .{ x: 4.0 }, velocity: .{ x: -3.0 } }, 360)?
```

[Run the example](../examples/spatial/main.blood) with `blood run spatial.main`. It prints the
effect of moving a unit impulse across the listener, without opening a device.

## Coordinates

The default listener faces −Z, with +Y up and +X right. Position and velocity use metres and metres
per second by default. Change the speed of sound (343.3 by default) for another unit system.
Directions are normalized. The up vector cannot be parallel to the forward vector. Vector components
must be finite with magnitude at most 10¹⁸. Direction lengths and the sine of the angle between
forward and up must exceed 10⁻⁶. Invalid changes fail before altering the scene.

The host supplies new positions between renders. Velocity determines Doppler shift and never moves a
source implicitly. With `relative: true`, position, direction and velocity are already listener-local.
The listener's world velocity is then excluded from the Doppler calculation.

## Levels and rate

`spatialize(listener, emitter)` returns a standalone `Spatial` result. `gain` is the distance and
cone gain, `channel_gain(channels, channel)` includes speaker panning, and `doppler` is a speed ratio.
Placement applies these speaker gains after the fade and before explicit stereo pan. The pitch ratio
multiplies the voice's pitch. The product is bounded to [1/256, 256] even at sonic speed.
Only gain changes are smoothed. The first frame of a ramp uses the prior gain, including when a
previous transition is still under way. A paused voice also pauses its ramp.

- Inverse, linear and exponential falloff use distance clamped to the configured interval.
  By default gain is 1 up to one metre and then inversely proportional to distance.
  Equal distance bounds disable distance loss. `.None` bypasses spatialization.
- Both cones use full angles in radians. Between the inner and outer boundaries the level
  interpolates in cosine space. Cone attenuation precedes the final gain clamp.
- Within 0.001 units, the listener and source are treated as coincident for direction and speed.
  Disabling the listener silences placed voices while their clocks continue.
- For stereo, the default side projections give a centered source half the distance gain in
  each speaker. A source at the right receives full gain at the right speaker and 0.2 on the left.
  Set `min_channel_gain` to change this floor or `directional_factor` to zero for uniform gains.

| Channels | Speaker order |
|---|---|
| 1 | Mono, no direction loss |
| 2 | Left, right |
| 3 | Front left, front right, center |
| 4 | Front left, front right, center, back center |
| 5 | Front left, front right, center, back left, back right |
| 6 | Front left, front right, center, LFE, side left, side right |
| 7 | Front left, front right, center, LFE, back center, side left, side right |
| 8 | Front left, front right, center, LFE, back left, back right, side left, side right |

These are the defaults from miniaudio's spatializer, including its side-facing stereo pair.
Placement supports one to eight output channels. Inspect `mixer.speaker(index)` or set the directions
explicitly. For a four-channel quad output with a 64-frame transition, use

```blood
mixer.set_speakers([.FrontLeft, .FrontRight, .BackLeft, .BackRight], 64)?
```

Changing the map adjusts the gains of placed voices. Interleaved samples retain their order.
The standalone `Spatial.channel_gain` uses the default map. For a custom direction use
`Spatial.speaker_gain`. The LFE channel gets distance and cone gain without
direction loss. Mono expansion feeds every output, with no crossover or bass management. These
are speaker projections, with no binaural filtering, reflections or obstruction model.
