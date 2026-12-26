# Core Audio playback on macOS

[`baudio.device.coreaudio`](../pkg/baudio/device/coreaudio) pushes interleaved Float32
frames to the default output with Audio Queue Services. The package links AudioToolbox
and CoreFoundation on 64-bit macOS. Other targets return `Unsupported` for a valid
open request. The mixer and [portable FIFO](devices.md#buffering-without-a-device)
have no Apple dependencies.

## Use the output

The [silent probe](../examples/coreaudio-probe) shows the package grants and complete
setup. Add the adapter with `allow_ffi: true`, declare `ffi: Ffi {}` in the application
and provide `std.Unsafe` and `baudio.device.coreaudio.Api` at the root.

```blood
let format = baudio.Format {}
let queue = baudio.device.Queue.new(format, 4096)?
let output = baudio.device.coreaudio.Output.open(format, 512)?
defer baudio.device.coreaudio.Output.close(move output)?
let _ = queue.render(mut mixer, queue.capacity())?
for _ in 0..3 { let _ = output.write(mut queue)? }
output.start()?
```

Open, prime, start, service and close on the **same thread**. Use mono or stereo at
8,000 to 384,000 Hz. The second argument to `open` is the maximum frames per buffer,
between one frame and one second. The queue allocates three buffers. The system can
reject a format. Repeated starts after success are harmless.

While playing, refill the FIFO and call `write` regularly on the owner thread. Each
call polls the run loop once with zero timeout and submits at most one buffer.

| Result | Meaning |
| --- | --- |
| `.Some(n)` for positive `n` | Accepted and consumed the next `n` frames. A short buffer ends at the FIFO wrap or the last available frame. Call again for the next span. |
| `.Some(0)` | The FIFO was empty. A full buffer of silence was submitted. |
| `.None` | All three buffers are busy. Leave the FIFO intact and try again later. |

Check the FIFO length first if you want to avoid submitting silence. This push
interface uses `peek` and `consume`, so it does not increment `Queue.underrun_frames()`.
A format mismatch or failed enqueue leaves the FIFO unchanged. Native errors carry
the operation and signed OSStatus. Close and reopen after a device failure.

The owner controls pacing. If it stops servicing the loop, playback can starve.
A returned buffer is reusable even if its samples are still traveling to the device.
`close` consumes the linear handle and discards pending playback immediately. There
is no drain, capture, device selection or automatic recovery.

## Ownership and sample handling

The [output callback](https://developer.apple.com/documentation/audiotoolbox/audioqueueoutputcallback)
runs on the current thread's [run loop](https://developer.apple.com/documentation/audiotoolbox/audioqueuenewoutput(_:_:_:_:_:_:_:))
in a dedicated mode. The adapter [polls that mode](https://developer.apple.com/documentation/corefoundation/cfrunloopruninmode(_:_:_:))
outside the sample copy. The signal-safe callback only returns a buffer address to
one of three vacant slots. No Blood borrow, queue or mixer pointer crosses this
callback boundary. The owner only fills available buffers. It sets the valid byte
count for whole frames and [enqueues](https://developer.apple.com/documentation/audiotoolbox/audioqueueenqueuebuffer(_:_:_:_:))
constant-rate PCM with no packet descriptions.

Setup allocates the slot table at a stable address. Partial opens and close use
[synchronous disposal](https://developer.apple.com/documentation/audiotoolbox/audioqueuedispose(_:_:))
to retire callbacks and free all queue-owned buffers before releasing the table and
mode. If disposal itself fails, the adapter leaves the table and mode allocated so
any late callback still has valid storage. Close reports that failure. During a
failed open the original setup error takes precedence.

The mixer follows the [miniaudio numerical reference](../README.md#check-the-samples).
This adapter uses Apple's push model and the same output policy as WASAPI. It clips
finite samples to ±1 and replaces non-finite samples with zero. The bounded fill
loop allocates nothing and does no locking or I/O. Run-loop and Audio Queue calls
belong on the servicing thread, outside any real-time render callback.

## Verification

Run `blood test --release -k "Core Audio"` for deterministic, device-free tests.
They cover the [stream description](https://developer.apple.com/documentation/coreaudiotypes/audiostreambasicdescription),
[buffer layout](https://developer.apple.com/documentation/audiotoolbox/audioqueuebuffer),
mono wraparound, stereo ordering, clipping, silence, backpressure, retries and cleanup.

Initial verification used Blood 0.0.23 on Windows. A local stub exercised the
native call path with a simulated allocation failure, enqueue and start retries,
buffer callbacks and synchronous disposal. Blood also emitted LLVM IR for the
probe with `--target aarch64-apple-darwin`. Clang 19 compiled the adapter into
an ARM64 Mach-O object. Its optimized callback checks up to three slots without
calling any functions. Apple framework linkage, callback delivery and playback
still need validation on macOS.

On a Mac, `blood run --release coreaudio_probe.main` explicitly opens the default
output. It submits 4,096 silent frames in eight buffers of 512, requiring reuse
of the three allocated buffers, then closes immediately. Success measures accepted
frames only.
