/* ABI smoke test only. The mixer and exported functions are implemented in Blood. */
#include "baudio.h"
#include <stdio.h>

static int test(uint64_t mixer)
{
    const float pulse[] = {1, 0, -0.5f};
    const float expected[] = {0.5f, 0, 0, 0, -0.25f, 1, 0, 0, 0, -0.25f, 0, 0};
    float out[12];
    uint32_t clip = baudio_add_f32(mixer, 1, 48000, pulse, 3);
    if (!clip || !baudio_play(mixer, 0, clip, 0.5f, -1, 1, 0, 0)) return 1;
    if (!baudio_play(mixer, 1, clip, 1, 1, 1, 0, 2)) return 2;
    if (!baudio_fade(mixer, 1, 0, 4)) return 3;
    if (!baudio_render(mixer, out, 6) || !baudio_render(mixer, out + 6, 6)) return 4;
    for (size_t i = 0; i < 12; ++i) {
        if (out[i] != expected[i]) {
            fprintf(stderr, "interleaved sample %zu: expected %g, got %g\n", i, expected[i], out[i]);
            return 5;
        }
    }
    if (baudio_active(mixer, 0) || baudio_active(mixer, 1)) return 6;
    if (!baudio_remove(mixer, clip) || blood_last_trap_code() != 0) return 7;
    return 0;
}

int main(void)
{
    if (blood_thread_enter() != 0) return 8;
    uint64_t mixer = baudio_open(2, 48000, 2);
    int status = mixer ? test(mixer) : 9;
    if (mixer && !baudio_close(mixer)) status = 10;
    blood_thread_leave();
    if (status == 0) puts("PASS baudio host: 12 exact samples across two render calls");
    return status;
}
