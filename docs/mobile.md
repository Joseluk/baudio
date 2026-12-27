# Embedding on mobile

The mixer, source streams and codec packages use no host capabilities. The mobile app owns the
audio endpoint and scheduling. Use the typed Blood API when the application is written in Blood.
For a native host, build [the optional bridge](web.md#native-calls) and include its generated header.

## Cross-compile

These commands use [Blood 0.0.23 targets](https://github.com/anomalyco/blood/blob/v0.0.23/docs/targets.md).
Create `target` first. The Android linker needs a complete NDK for API 28 or later, with
`ANDROID_NDK_HOME` set to the NDK root. On macOS, use Xcode's iPhoneOS SDK.

```sh
blood build baudio.bridge --target android-arm64 --release --emit cdylib --emit-header target/baudio-android.h -o target/libbaudio.so
blood build baudio.bridge --target ios-arm64 --release --emit staticlib --emit-header target/baudio-ios.h -o target/libbaudio.a
```

For an Apple silicon simulator, use `ios-sim-arm64` and a separate output path. Keep each
header with its corresponding library. No SDK, system library or compiled artifact is vendored.

Without an NDK, `python tools/check_android.py` exercises the portable core with Clang's ARM64
backend and `ld.lld`. It compiles the offline sample driver to Android LLVM IR, builds every
shard and combines them into a relocatable ARM64 object. It checks the ELF header and mixer
symbol. The SDK link and playback on physical mobile devices are separate checks. The CI
workflow includes [Android and iOS link steps](https://github.com/Joseluk/baudio/actions/runs/52025458880).
A successful cross-build cannot establish callback
timing, session interruption behavior or speaker routing on a device.

On an Apple silicon Mac with an iPhone simulator installed, run `python3 tools/check_ios.py`.
The script builds the simulator archive and links a [small ABI test](../tools/host/impulses.c)
against its generated header. It checks the exact samples of a two-voice mix across a block
boundary. It boots one available simulator if needed and shuts down only a device it booted.
It does not open an audio endpoint. The test consumer is separate from the Blood library.

## Callback contract

1. Configure the platform output for interleaved Float32. Use the actual sample rate and
   channel count reported by the host. For planar outputs, copy from one reusable interleaved
   scratch buffer. Prepare sufficient storage for the largest callback quantum.
2. Register every foreign thread with `blood_thread_enter` outside its render loop. If the
   setup thread differs from the playback thread, open the mixer with `baudio_open_shared`.
   Load PCM or WAV before starting the endpoint. A handle created by `baudio_open` stays
   pinned to its creating thread.
3. Transfer pending commands to the playback owner between renders. Pass
   `frames * channels` floats to `baudio_render`. Never allocate or decode a new clip
   from the callback. Concurrent use of a shared session can reject an operation immediately.
   A failed render produces silence. The output retains float headroom, so apply any required
   limiting before conversion to a device format.
4. Stop callbacks before closing the session. On a sample-rate or layout change, create a
   mixer for the new format and reload the required clips. Leave each foreign thread with
   `blood_thread_leave` after its final call.

The desktop WASAPI, ALSA, PulseAudio and macOS Audio Queue adapters are separate packages.
There is no Android or iOS device manager in the bridge.
