/* Offline test driver for the miniaudio revision pinned by tools/compare.py. */
#define MA_NO_DEVICE_IO
#define MA_NO_THREADING
#define MA_NO_DECODING
#define MA_NO_ENCODING
#define MA_NO_NODE_GRAPH
#define MINIAUDIO_IMPLEMENTATION
#include <miniaudio.h>

#include <assert.h>
#include <inttypes.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

_Static_assert(sizeof(float) == sizeof(uint32_t), "Expected 32-bit float samples");

enum { max_voices = 3, max_channels = 4, max_block = 23, impulse_seed = 0 };
static const int blocks[] = {1, 3, 7, 2, 17, 23};

typedef struct {
    int seed;
    float from, to;
    int fade_frames;
    ma_pan_mode mode;
    float pan, volume;
} Voice;

typedef struct {
    const char *name;
    int channels, voice_count;
    Voice voices[max_voices];
} Case;

/* A zero fade length leaves the default unity gain alone. */
static const Case cases[] = {
    {.name = "silence", .channels = 2},
    {"mono", 1, 1, {
        {1, 0, 1, 19, ma_pan_mode_balance, -0.5f, 0.75f},
    }},
    {"balance", 2, 1, {
        {2, 1, 1, 0, ma_pan_mode_balance, 0.375f, 0.625f},
    }},
    {"pan", 2, 1, {
        {3, 1, 0, 37, ma_pan_mode_pan, -0.25f, 1},
    }},
    {"quad", 4, 1, {
        {4, 1, 0.25f, 13, ma_pan_mode_pan, 0.75f, 0.5f},
    }},
    {"mix", 2, 3, {
        {5, 0.25f, 0.75f, 11, ma_pan_mode_balance, -0.25f, 1.5f},
        {6, 1, 1, 0, ma_pan_mode_pan, 0.75f, 1},
        {7, 1, 0, 31, ma_pan_mode_balance, 2, 0.875f},
    }},
    {"impulse", 2, 1, {
        {impulse_seed, 1, 1, 0, ma_pan_mode_balance, 0, 1},
    }},
};

static float sample(int seed, int i)
{
    if (seed == impulse_seed) {
        switch (i) {
            case 0:   return 1;
            case 7:   return -0.5f;
            case 60:  return 0.5f;
            case 105: return -1;
            default:  return 0;
        }
    }
    return ((i * 37 + seed * 13) % 97 - 48) / 64.0f;
}

static void check(ma_result result)
{
    if (result != MA_SUCCESS) {
        fprintf(stderr, "miniaudio: %s\n", ma_result_description(result));
        exit(EXIT_FAILURE);
    }
}

static void render(const Case *test)
{
    assert(test->voice_count <= max_voices && test->channels <= max_channels);
    ma_fader faders[max_voices];
    ma_panner panners[max_voices];
    ma_fader_config fade = ma_fader_config_init(ma_format_f32, test->channels, 48000);
    ma_panner_config pan = ma_panner_config_init(ma_format_f32, test->channels);
    for (int v = 0; v < test->voice_count; ++v) {
        const Voice *voice = &test->voices[v];
        check(ma_fader_init(&fade, &faders[v]));
        if (voice->fade_frames) {
            ma_fader_set_fade(&faders[v], voice->from, voice->to, voice->fade_frames);
        }
        pan.mode = voice->mode;
        check(ma_panner_init(&pan, &panners[v]));
        ma_panner_set_pan(&panners[v], voice->pan);
    }

    int offset = 0;
    for (size_t b = 0; b < sizeof blocks / sizeof blocks[0]; ++b) {
        int frames = blocks[b];
        assert(frames <= max_block);
        int count = frames * test->channels;
        float output[max_block * max_channels] = {0};
        for (int v = 0; v < test->voice_count; ++v) {
            const Voice *voice = &test->voices[v];
            float input[max_block * max_channels], faded[max_block * max_channels];
            for (int i = 0; i < count; ++i) {
                input[i] = sample(voice->seed, offset + i);
            }
            check(ma_fader_process_pcm_frames(&faders[v], faded, input, frames));
            check(ma_panner_process_pcm_frames(&panners[v], input, faded, frames));
            check(ma_mix_pcm_frames_f32(output, input, frames, test->channels, voice->volume));
        }
        for (int i = 0; i < count; ++i) {
            uint32_t bits;
            memcpy(&bits, &output[i], sizeof bits);
            printf("%s %" PRIu32 "\n", test->name, bits);
        }
        offset += count;
    }
}

int main(void)
{
    for (size_t i = 0; i < sizeof cases / sizeof cases[0]; ++i) {
        render(&cases[i]);
    }
    return fflush(stdout) == 0 && !ferror(stdout) ? EXIT_SUCCESS : EXIT_FAILURE;
}
