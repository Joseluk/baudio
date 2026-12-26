"""Exercise the actual shared library from a native host with no audio device."""

import argparse
import ctypes as c
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from pathlib import Path
import struct
import wave


def bindings(path):
    lib = c.CDLL(str(path.resolve()))
    u32, u64, f32, size = c.c_uint32, c.c_uint64, c.c_float, c.c_size_t
    signatures = {
        "blood_thread_enter": (c.c_int32,),
        "blood_thread_leave": (None,),
        "blood_last_trap_code": (c.c_int32,),
        "baudio_open": (u64, u32, u32, u32),
        "baudio_open_shared": (u64, u32, u32, u32),
        "baudio_add_f32": (u32, u64, u32, u32, c.POINTER(f32), size),
        "baudio_add_wav": (u32, u64, c.c_char_p, size, u32),
        "baudio_add_encoded": (u32, u64, c.c_char_p, size, u32),
        "baudio_remove": (u32, u64, u32),
        "baudio_play": (u32, u64, u32, u32, f32, f32, f32, u32, u32),
        "baudio_active": (u32, u64, u32),
        "baudio_stop": (u32, u64, u32),
        "baudio_fade": (u32, u64, u32, f32, u32),
        "baudio_fade_out": (u32, u64, u32, u32),
        "baudio_place": (u32, u64, u32, f32, f32, f32, u32),
        "baudio_unplace": (u32, u64, u32),
        "baudio_set_volume": (u32, u64, u32, f32),
        "baudio_set_pan": (u32, u64, u32, f32, u32),
        "baudio_set_pitch": (u32, u64, u32, f32),
        "baudio_set_looping": (u32, u64, u32, u32),
        "baudio_set_paused": (u32, u64, u32, u32),
        "baudio_set_virtual": (u32, u64, u32, u32),
        "baudio_seek": (u32, u64, u32, u64),
        "baudio_listener": (u32, u64, f32, f32, f32, f32, f32, f32, u32),
        "baudio_render": (u32, u64, c.POINTER(f32), size),
        "baudio_close": (u32, u64),
    }
    for name, (result, *args) in signatures.items():
        function = getattr(lib, name)
        function.argtypes, function.restype = args, result
    return lib


def wav_bytes():
    buf = BytesIO()
    with wave.open(buf, "wb") as file:
        file.setnchannels(1)
        file.setsampwidth(2)
        file.setframerate(48000)
        file.writeframes(struct.pack("<hhh", -32768, 0, 16384))
    return buf.getvalue()


def wrong_thread(lib, handle):
    assert lib.blood_thread_enter() == 0
    try:
        block = (c.c_float * 2)(1, 1)
        assert lib.baudio_render(handle, block, 2) == 0 and list(block) == [0, 0]
        assert lib.baudio_close(handle) == 0
        assert lib.blood_last_trap_code() == 0
    finally:
        lib.blood_thread_leave()


def playback_thread(lib, handle):
    assert lib.blood_thread_enter() == 0
    try:
        block = (c.c_float * 2)()
        assert lib.baudio_render(handle, block, 2) == 1
        assert list(block) == [0.25, 0.25]
        assert lib.blood_last_trap_code() == 0
    finally:
        lib.blood_thread_leave()


def exercise(lib):
    assert lib.blood_thread_enter() == 0
    try:
        assert lib.baudio_open(2, 0, 1) == 0
        handle = lib.baudio_open(2, 48000, 2)
        assert handle
        with ThreadPoolExecutor(max_workers=1) as pool:
            pool.submit(wrong_thread, lib, handle).result(timeout=10)
        source = (c.c_float * 3)(1, 0, -0.5)
        assert lib.baudio_add_f32(handle, 1, 48000, source, len(source)) == 1
        source[0] = 9  # The host can reuse its input after loading.
        data = wav_bytes()
        assert lib.baudio_add_wav(handle, data, len(data), 11) == 0
        assert lib.baudio_add_wav(handle, data, len(data), 12) == 2
        assert lib.baudio_play(handle, 0, 1, 1, -1, 1, 0, 0) == 1
        assert lib.baudio_play(handle, 1, 2, 1, 1, 1, 0, 2) == 1
        assert lib.baudio_play(handle, 1, 2, 1, 1, 1, 0, 0) == 0
        assert lib.baudio_active(handle, 0) == 1
        output = (c.c_float * 12)()
        assert lib.baudio_render(handle, output, len(output)) == 1
        assert list(output) == [1, 0, 0, 0, -0.5, -1, 0, 0, 0, 0.5, 0, 0]
        assert lib.baudio_active(handle, 1) == 0
        assert lib.baudio_play(handle, 0, 1, 1, 0, 1, 1, 0) == 1
        assert lib.baudio_listener(handle, 1, 0, 0, 0, 0, -1, 0) == 1
        assert lib.baudio_place(handle, 0, 2, 0, 0, 0) == 1
        assert lib.baudio_fade(handle, 0, 0, 2) == 1
        assert lib.baudio_render(handle, output, len(output)) == 1
        assert list(output) == [c.c_float(0.2).value, 1] + [0] * 10
        assert lib.baudio_stop(handle, 0) == 1
        assert lib.baudio_stop(handle, 0) == 0
        assert lib.baudio_play(handle, 0, 1, 1, 0, 1, 1, 0) == 1
        assert lib.baudio_fade_out(handle, 0, 2) == 1
        assert lib.baudio_render(handle, output, len(output)) == 1
        assert list(output) == [1, 1] + [0] * 10
        assert lib.baudio_active(handle, 0) == 0
        assert lib.baudio_add_encoded(handle, data, len(data), 12) == 3
        assert lib.baudio_play(handle, 0, 3, 1, 0, 1, 0, 0) == 1
        assert lib.baudio_remove(handle, 3) == 0
        assert lib.baudio_set_volume(handle, 0, 0.5) == 1
        assert lib.baudio_set_pitch(handle, 0, 0.5) == 1
        assert lib.baudio_set_pan(handle, 0, 1, 0) == 1
        assert lib.baudio_seek(handle, 0, 2) == 1
        assert lib.baudio_render(handle, output, len(output)) == 1
        assert list(output) == [0, 0.25, 0, 0.25] + [0] * 8
        assert lib.baudio_remove(handle, 3) == 1
        assert lib.baudio_close(handle) == 1
        assert lib.baudio_close(handle) == 0
        assert lib.baudio_render(handle, output, len(output)) == 0
        assert not any(output)
        handle = lib.baudio_open_shared(2, 48000, 1)
        assert handle
        assert lib.baudio_add_f32(handle, 1, 48000, (c.c_float * 2)(0.25, -0.5), 2) == 1
        assert lib.baudio_play(handle, 0, 1, 1, 0, 1, 0, 0) == 1
        with ThreadPoolExecutor(max_workers=1) as pool:
            pool.submit(playback_thread, lib, handle).result(timeout=10)
        assert lib.baudio_render(handle, output, 2) == 1
        assert list(output[:2]) == [-0.5, -0.5]
        assert lib.baudio_close(handle) == 1
        assert lib.blood_last_trap_code() == 0
    finally:
        lib.blood_thread_leave()


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run without -O so the ABI assertions execute")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("library", type=Path)
    exercise(bindings(parser.parse_args().library))
    print("Native mixer ABI, WAV import, thread ownership and cleanup passed.")
