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

static void emit(const char *name, const float *samples, int count)
{
    for (int i = 0; i < count; ++i) {
        uint32_t bits;
        memcpy(&bits, &samples[i], sizeof bits);
        printf("%s %" PRIu32 "\n", name, bits);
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
        emit(test->name, output, count);
        offset += count;
    }
}

static void positions(void)
{
    ma_spatializer_listener listener;
    ma_spatializer_listener_config lc = ma_spatializer_listener_config_init(2);
    check(ma_spatializer_listener_init(&lc, NULL, &listener));
    for (int i = 0; i < 9; ++i) {
        ma_spatializer s;
        ma_spatializer_config sc = ma_spatializer_config_init(1, 2);
        sc.gainSmoothTimeInFrames = 0;
        if (i == 5) { sc.attenuationModel = ma_attenuation_model_linear; sc.maxDistance = 7; }
        if (i == 6) { sc.attenuationModel = ma_attenuation_model_exponential; sc.rolloff = 1.5f; }
        check(ma_spatializer_init(&sc, NULL, &s));
        if (i < 5) {
            ma_spatializer_set_position(&s, (float)i - 2, 0, -1);
        } else if (i < 7) {
            ma_spatializer_set_position(&s, 2, 1, -3);
            ma_spatializer_set_velocity(&s, -10, 0, 3);
        } else if (i == 7) {
            ma_spatializer_set_position(&s, 0, 0, -3);
            ma_spatializer_set_direction(&s, 1, 0, 0);
            ma_spatializer_set_cone(&s, 0.0f, 6.283185f, 0.25f);
        } else {
            ma_spatializer_listener_set_position(&listener, 5, 0, 2);
            ma_spatializer_listener_set_direction(&listener, 1, 0, 0);
            ma_spatializer_listener_set_velocity(&listener, 1, 0, -3);
            ma_spatializer_set_position(&s, 6, 0, 0);
        }
        float impulse = 1, values[3];
        check(ma_spatializer_process_pcm_frames(&s, &listener, values, &impulse, 1));
        values[2] = s.dopplerPitch;
        emit("space", values, 3);
        ma_spatializer_uninit(&s, NULL);
    }
    ma_spatializer_listener_uninit(&listener, NULL);
}

static void speakers(unsigned channels)
{
    const float points[][3] = {{2, 0, -1}, {-1, 0, 2}, {0, 1, -3}, {0, 0, 0}};
    ma_spatializer_listener listener;
    ma_spatializer_listener_config lc = ma_spatializer_listener_config_init(channels);
    check(ma_spatializer_listener_init(&lc, NULL, &listener));
    char name[16];
    snprintf(name, sizeof name, "map%u", channels);
    for (size_t i = 0; i < sizeof points / sizeof points[0]; ++i) {
        ma_spatializer s;
        ma_spatializer_config sc = ma_spatializer_config_init(1, channels);
        sc.gainSmoothTimeInFrames = 0;
        check(ma_spatializer_init(&sc, NULL, &s));
        ma_spatializer_set_position(&s, points[i][0], points[i][1], points[i][2]);
        float impulse = 1, out[8];
        check(ma_spatializer_process_pcm_frames(&s, &listener, out, &impulse, 1));
        emit(name, out, (int)channels);
        ma_spatializer_uninit(&s, NULL);
    }
    ma_spatializer_listener_uninit(&listener, NULL);
}

static void movement(void)
{
    ma_spatializer_listener listener;
    ma_spatializer_listener_config lc = ma_spatializer_listener_config_init(2);
    check(ma_spatializer_listener_init(&lc, NULL, &listener));
    ma_spatializer s;
    ma_spatializer_config sc = ma_spatializer_config_init(1, 2);
    sc.gainSmoothTimeInFrames = 13;
    check(ma_spatializer_init(&sc, NULL, &s));
    const int frames[] = {1, 7, 17};
    const float x[] = {-1, 1, 0};
    float input[17], out[34];
    int start = 0;
    for (int i = 0; i < 3; ++i) {
        ma_spatializer_set_position(&s, x[i], 0, i == 2 ? -1 : 0);
        for (int j = 0; j < frames[i]; ++j) input[j] = sample(10, start + j);
        check(ma_spatializer_process_pcm_frames(&s, &listener, out, input, frames[i]));
        emit("movement", out, 2 * frames[i]);
        start += frames[i];
    }
    ma_spatializer_uninit(&s, NULL);
    ma_spatializer_listener_uninit(&listener, NULL);
}

static void matrix(unsigned outputs)
{
    char name[16];
    snprintf(name, sizeof name, "matrix%u", outputs);
    for (unsigned inputs = 1; inputs <= 8; ++inputs) {
        ma_channel from[8], to[8];
        ma_channel_map_init_standard(ma_standard_channel_map_default, from, 8, inputs);
        ma_channel_map_init_standard(ma_standard_channel_map_default, to, 8, outputs);
        ma_channel_converter_config cfg = ma_channel_converter_config_init(
            ma_format_f32, inputs, from, outputs, to, ma_channel_mix_mode_rectangular);
        ma_channel_converter converter;
        check(ma_channel_converter_init(&cfg, NULL, &converter));
        float src[72] = {0}, dst[72] = {0};
        for (unsigned i = 0; i < inputs; ++i) {
            src[i * inputs + i] = 1;
            src[inputs * inputs + i] = sample(11, (int)i);
        }
        check(ma_channel_converter_process_pcm_frames(&converter, dst, src, inputs + 1));
        emit(name, dst, (int)((inputs + 1) * outputs));
        ma_channel_converter_uninit(&converter, NULL);
    }
}

static void resample(const char *name, ma_uint32 rate_in, ma_uint32 rate_out, int filter)
{
    ma_linear_resampler r;
    ma_linear_resampler_config cfg = ma_linear_resampler_config_init(ma_format_f32, 2, rate_in, rate_out);
    if (!filter) cfg.lpfOrder = 0;  /* Isolate the linear interpolation and its clock. */
    check(ma_linear_resampler_init(&cfg, NULL, &r));
    float input[400];
    for (int i = 0; i < 400; ++i) input[i] = sample(8, i);
    ma_uint64 offset = 0;
    for (size_t b = 0; b < sizeof blocks / sizeof blocks[0]; ++b) {
        float output[max_block * 2];
        ma_uint64 available = 200 - offset;
        ma_uint64 count = blocks[b];
        check(ma_linear_resampler_process_pcm_frames(&r, input + 2 * offset, &available, output, &count));
        if (count != (ma_uint64)blocks[b]) exit(EXIT_FAILURE);
        offset += available;
        emit(name, output, (int)count * 2);
    }
    ma_linear_resampler_uninit(&r, NULL);
}

static void pcm(const char *name, ma_format format)
{
    float input[53], decoded[53];
    uint32_t packed[53] = {0};
    for (int i = 0; i < 53; ++i) input[i] = sample(9, i) * 2;
    input[0] = -1;
    input[1] = 1;
    input[2] = 0;
    input[3] = 0.1f;
    input[4] = -0.1f;
    ma_pcm_convert(packed, format, input, ma_format_f32, 53, ma_dither_mode_none);
    ma_pcm_convert(decoded, ma_format_f32, packed, format, 53, ma_dither_mode_none);
    const uint8_t *bytes = (const uint8_t *)packed;
    unsigned width = ma_get_bytes_per_sample(format);
    for (int i = 0; i < 53; ++i) {
        uint32_t word = 0;
        for (unsigned j = 0; j < width; ++j) word |= (uint32_t)bytes[i * width + j] << (8 * j);
        printf("packed-%s %" PRIu32 "\n", name, word);
    }
    char label[32];
    snprintf(label, sizeof label, "decoded-%s", name);
    emit(label, decoded, 53);
}

int main(void)
{
    for (size_t i = 0; i < sizeof cases / sizeof cases[0]; ++i) {
        render(&cases[i]);
    }
    positions();
    for (unsigned channels = 1; channels <= 8; ++channels) speakers(channels);
    movement();
    for (unsigned outputs = 1; outputs <= 8; ++outputs) matrix(outputs);
    resample("upsample", 44100, 48000, 0);
    resample("downsample", 48000, 32000, 0);
    resample("filtered-up", 44100, 48000, 1);
    resample("filtered-down", 48000, 16000, 1);
    pcm("u8", ma_format_u8);
    pcm("s16", ma_format_s16);
    pcm("s24", ma_format_s24);
    pcm("s32", ma_format_s32);
    pcm("f32", ma_format_f32);
    return fflush(stdout) == 0 && !ferror(stdout) ? EXIT_SUCCESS : EXIT_FAILURE;
}
