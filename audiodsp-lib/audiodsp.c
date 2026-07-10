/*
 * audiodsp.c - uses miniaudio
 *
 * Compile to a shared library:
 *
 *   Windows (MSVC):
 *     cl /O2 /LD audiodsp.c /Fe:audiodsp_win64.dll
 *
 *   Windows (GCC/MinGW):
 *     gcc -O2 -shared -o audiodsp_win64.dll audiodsp.c -lm
 *
 *   Linux x64:
 *     gcc -O2 -shared -fPIC -o audiodsp_linux_x64.so audiodsp.c -lm -lpthread -ldl
 *
 *   Linux ARM (this command is for native - you can also cross-compile):
 *     gcc -O2 -shared -fPIC -o audiodsp_linux_arm64.so audiodsp.c -lm
 *
 *   Android ARM64 (Android NDK, Clang cross-compiler example):
 *     $NDK/toolchains/llvm/prebuilt/linux-x86_64/bin/aarch64-linux-android21-clang -O2 -shared -fPIC -o audiodsp_android_arm64.so audiodsp.c -lm
 *
 *   macOS - arm64 (Apple Silicon Macs + iOS simulator arm64):
 *     gcc -O2 -shared -fPIC -target arm64-apple-macos11 -o audiodsp_mac_arm64.dylib audiodsp.c -lm
 *
 *   macOS - x86_64 (Intel Macs):
 *     gcc -O2 -shared -fPIC -target x86_64-apple-macos10.12 -o audiodsp_mac_x64.dylib audiodsp.c -lm
 *
 *   macOS - Universal binary (covering both):
 *     lipo -create -output audiodsp_mac.dylib audiodsp_mac_arm64.dylib audiodsp_mac_x64.dylib
 *
 */

/* Enable OGG/Vorbis via stb_vorbis (public domain, ships with miniaudio) */
#define STB_VORBIS_HEADER_ONLY
#include "external/stb_vorbis.c"

#define MINIAUDIO_IMPLEMENTATION
#include "external/miniaudio.h"

/* Now the full stb_vorbis implementation */
#undef STB_VORBIS_HEADER_ONLY
#include "external/stb_vorbis.c"

#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <math.h>

#ifndef M_PI
#define M_PI 3.14159265358979323846
#endif

// ------------------------------------------------------------------
// Public API
// ------------------------------------------------------------------

#ifdef _WIN32
  #define AUDIODSP_API __declspec(dllexport)
#else
  #define AUDIODSP_API __attribute__((visibility("default")))
#endif

/*
 * Decode an audio file from memory and resample it to a new speed.
 *
 * in_data: pointer to raw file bytes (WAV/MP3/FLAC/OGG)
 * in_size: byte length of in_data
 * speed_factor: playback speed (examples: 1.5 = 50% faster, 0.75 = 25% slower)
 *               pitch changes proportionally - this is the AudioSpeed case
 * out_pcm: receives a malloc'd buffer of interleaved int16_t samples
 *          caller must free with audiodsp_free()
 * out_frames: receives number of PCM frames written
 * out_channels: receives channel count
 * out_rate: receives sample rate (same as source - do not change this;
 *           Ren'Py plays the WAV at this rate, making the resampled
 *           audio play faster/slower)
 *
 * Returns 0 on success, non-zero on failure.
 */
AUDIODSP_API int audiodsp_decode_resample(const void* in_data, size_t in_size, float speed_factor, int16_t** out_pcm, ma_uint64* out_frames, ma_uint32* out_channels, ma_uint32* out_rate)
{
    ma_decoder_config dec_cfg;
    ma_decoder decoder;
    ma_result result;
    ma_uint64 total_frames;
    int16_t* raw_pcm;
    ma_uint64 frames_read;
    ma_uint32 src_rate;
    ma_uint32 dst_rate;
    ma_resampler_config res_cfg;
    ma_resampler resampler;
    ma_uint64 out_frame_count;
    int16_t* resampled;
    ma_uint64 in_frames;
    ma_uint64 out_frames_written;

    if (!in_data || in_size == 0 || !out_pcm || !out_frames ||
        !out_channels || !out_rate || speed_factor <= 0.0f)
        return -1;

    // Decode everything to s16, native channel count, native sample rate
    dec_cfg = ma_decoder_config_init(ma_format_s16, 0, 0);
    result = ma_decoder_init_memory(in_data, in_size, &dec_cfg, &decoder);
    if (result != MA_SUCCESS) return -2;

    *out_channels = decoder.outputChannels;
    *out_rate = decoder.outputSampleRate;

    // Get total frame count so we can allocate
    result = ma_decoder_get_length_in_pcm_frames(&decoder, &total_frames);
    if (result != MA_SUCCESS || total_frames == 0) {
        // Fallback: stream into a growing buffer, to handle VBR formats
        // whose exact frame count is not known until fully decoded.
        ma_uint64 cap = (ma_uint64)(*out_rate) * (*out_channels) * 30;
        ma_uint64 filled = 0;
        ma_uint64 want;
        ma_uint64 got;

        raw_pcm = (int16_t*)malloc((size_t)(cap * sizeof(int16_t)));
        if (!raw_pcm) { ma_decoder_uninit(&decoder); return -3; }

        want = 4096;
        while (1) {
            got = 0;
            if (filled + want * (*out_channels) > cap) {
                cap *= 2;
                raw_pcm = (int16_t*)realloc(raw_pcm, (size_t)(cap * sizeof(int16_t)));
                if (!raw_pcm) { ma_decoder_uninit(&decoder); return -3; }
            }
            result = ma_decoder_read_pcm_frames(&decoder, raw_pcm + filled, want, &got);
            filled += got * (*out_channels);
            if (got < want) break;
        }
        total_frames = filled / (*out_channels);
        // shrink to actual size; a zero filled is safe - realloc(p,0) frees
        raw_pcm = (int16_t*)realloc(raw_pcm, (size_t)(filled * sizeof(int16_t)));
    } else {
        raw_pcm = (int16_t*)malloc((size_t)(total_frames * (*out_channels) * sizeof(int16_t)));
        if (!raw_pcm) { ma_decoder_uninit(&decoder); return -3; }
        ma_decoder_read_pcm_frames(&decoder, raw_pcm, total_frames, &frames_read);
        total_frames = frames_read;
    }
    ma_decoder_uninit(&decoder);

    // ----------------------------------------------------------------
    // Resample to simulate speed change
    // ----------------------------------------------------------------
    src_rate = *out_rate;
    dst_rate = (ma_uint32)((float)src_rate / speed_factor);
    res_cfg = ma_resampler_config_init(ma_format_s16, *out_channels, src_rate, dst_rate, ma_resample_algorithm_linear);

    result = ma_resampler_init(&res_cfg, NULL, &resampler);
    if (result != MA_SUCCESS) {
        // Resampler failed, so return the raw PCM at original rate as fallback
        *out_pcm = raw_pcm;
        *out_frames = total_frames;
        return 0;
    }

    result = ma_resampler_get_expected_output_frame_count(&resampler, total_frames, &out_frame_count);
    if (result != MA_SUCCESS) {
        // Estimate conservatively if the query fails
        out_frame_count = (ma_uint64)((double)total_frames / speed_factor) + 8;
    }
    resampled = (int16_t*)malloc((size_t)(out_frame_count * (*out_channels) * sizeof(int16_t)));
    if (!resampled) { free(raw_pcm); ma_resampler_uninit(&resampler, NULL); return -3; }

    in_frames = total_frames;
    out_frames_written = out_frame_count;
    ma_resampler_process_pcm_frames(&resampler, raw_pcm, &in_frames, resampled, &out_frames_written);

    ma_resampler_uninit(&resampler, NULL);
    free(raw_pcm);

    *out_pcm = resampled;
    *out_frames = out_frames_written;
    // out_rate intentionally left as the original sample rate
    return 0;
}

AUDIODSP_API void audiodsp_free(void* ptr) {
    free(ptr);
}

/*
 * audiodsp_lofi
 *
 * Apply bitcrushing and/or sample-rate reduction to PCM data in-place.
 * Combines both effects for a chiptune / lo-fi sound.
 *
 * in_out_pcm: interleaved int16_t buffer (modified in place)
 * n_frames: number of PCM frames
 * n_channels: channel count
 * bit_depth: target bit depth 2-16 (16 = no change, 4 = heavy crunch)
 * rate_divisor: sample rate decimation factor
 *               1 = no change, 4 = sounds like quarter sample rate
 *               (samples are held for rate_divisor frames - sample & hold)
 */
AUDIODSP_API void audiodsp_lofi(int16_t* in_out_pcm, ma_uint64 n_frames, ma_uint32 n_channels, int bit_depth, int rate_divisor)
{
    ma_uint64 i;
    ma_uint32 ch;
    int shift;
    int16_t held[32];  // held sample per channel, max 32 channels
    ma_uint64 total_samples;

    if (!in_out_pcm || n_frames == 0 || n_channels == 0)
        return;

    // Clamp parameters
    if (bit_depth < 1) bit_depth = 1;
    if (bit_depth > 16) bit_depth = 16;
    if (rate_divisor < 1) rate_divisor = 1;
    if (n_channels > 32) n_channels = 32;

    // Bit crush: reduce to bit_depth by zeroing the low bits.
    // shift = how many bits to discard from the bottom.
    // e.g. bit_depth=4: shift=12, keeps top 4 bits, zeroes bottom 12.
    shift = 16 - bit_depth;

    // Initialise held samples to first frame
    for (ch = 0; ch < n_channels; ch++)
        held[ch] = in_out_pcm[ch];

    total_samples = n_frames * n_channels;

    for (i = 0; i < n_frames; i++) {
        ma_uint64 frame_offset = i * n_channels;

        for (ch = 0; ch < n_channels; ch++) {
            int16_t s;

            // Sample & hold: only update held value on divisor boundary
            if (rate_divisor <= 1 || (i % (ma_uint64)rate_divisor) == 0)
                held[ch] = in_out_pcm[frame_offset + ch];

            s = held[ch];

            // Bit crush: mask off low bits, then sign-extend
            if (shift > 0) {
                uint16_t us = (uint16_t)s;
                us = (us >> shift) << shift;
                s = (int16_t)us;
            }

            in_out_pcm[frame_offset + ch] = s;
        }
    }
    (void)total_samples;  // suppress unused warning
}

/*
 * audiodsp_tremolo
 *
 * Apply a tremolo effect (amplitude modulation) to PCM data in-place.
 *
 * in_out_pcm: interleaved int16_t buffer (modified in place)
 * n_frames: number of PCM frames
 * n_channels: channel count
 * sample_rate: sample rate of the audio in Hz
 * rate_hz: tremolo oscillation speed in Hz (e.g. 5.0 = 5 cycles/sec)
 * depth: modulation depth 0.0-1.0
 *        0.0 = no effect, 1.0 = amplitude goes to zero at trough
 * wave: 0 = sine (smooth)
 *       1 = triangle (linear, slightly harder)
 *       2 = square (abrupt on/off)
 */
AUDIODSP_API void audiodsp_tremolo(int16_t* in_out_pcm, ma_uint64 n_frames, ma_uint32 n_channels, ma_uint32 sample_rate, float rate_hz, float depth, int wave)
{
    ma_uint64 i;
    ma_uint32 ch;
    double phase_inc;
    double phase;
    double two_pi = 2.0 * M_PI;

    if (!in_out_pcm || n_frames == 0 || n_channels == 0 || sample_rate == 0)
        return;

    // Clamp
    if (rate_hz <= 0.0f) rate_hz = 0.001f;
    if (depth < 0.0f) depth = 0.0f;
    if (depth > 1.0f) depth = 1.0f;

    phase_inc = (double)rate_hz / (double)sample_rate;  // fraction of cycle per sample
    phase = 0.0;

    for (i = 0; i < n_frames; i++) {
        double mod;     // modulation value: 0.0 to 1.0
        double gain;    // final gain applied to this frame
        double p_norm;  // phase normalised to 0..1
        ma_uint64 frame_offset = i * n_channels;

        p_norm = phase - (double)(ma_int64)phase;  // fractional part = 0..1

        switch (wave) {
            case 2:  // square
                mod = (p_norm < 0.5) ? 1.0 : 0.0;
                break;
            case 1:  // triangle
                mod = (p_norm < 0.5)
                    ? (p_norm * 2.0)
                    : (2.0 - p_norm * 2.0);
                break;
            default: // sine (case 0)
                mod = 0.5 + 0.5 * sin(two_pi * p_norm);
                break;
        }

        // gain oscillates between (1 - depth) and 1.0
        gain = 1.0 - (double)depth * (1.0 - mod);

        for (ch = 0; ch < n_channels; ch++) {
            double s = (double)in_out_pcm[frame_offset + ch] * gain;
            // clamp to int16 range
            if (s >  32767.0) s =  32767.0;
            if (s < -32768.0) s = -32768.0;
            in_out_pcm[frame_offset + ch] = (int16_t)s;
        }

        phase += phase_inc;
    }
}


// ------------------------------------------------------------------
// Flanger / Chorus (shared delay-line engine)
// ------------------------------------------------------------------
static void _flanger_chorus_process(int16_t* in_out_pcm, ma_uint64 n_frames, ma_uint32 n_channels, ma_uint32 sample_rate, float rate_hz, float depth_ms, float feedback, float manual_ms, float mix, int mode, int voices)
{
    ma_uint32 ch, v;
    ma_uint64 i;
    ma_uint32 j;
    double phase_inc, phase;
    double two_pi = 2.0 * M_PI;
    double max_delay_ms;
    ma_uint32 max_delay_samples;
    float** delay_lines;
    ma_uint32* write_pos;

    if (!in_out_pcm || n_frames == 0 || n_channels == 0 || sample_rate == 0)
        return;

    // Clamp
    if (rate_hz <= 0.0f) rate_hz = 0.001f;
    if (depth_ms < 0.0f) depth_ms = 0.0f;
    if (feedback < 0.0f) feedback = 0.0f;
    if (feedback > 0.99f) feedback = 0.99f;
    if (manual_ms < 0.0f) manual_ms = 0.0f;
    if (mix < 0.0f) mix = 0.0f;
    if (mix > 1.0f) mix = 1.0f;
    if (voices < 1) voices = 1;
    if (voices > 8) voices = 8;

    max_delay_ms = manual_ms + depth_ms;
    max_delay_samples = (ma_uint32)((max_delay_ms / 1000.0) * sample_rate) + 16;
    if (max_delay_samples < 16) max_delay_samples = 16;

    delay_lines = (float**)malloc(n_channels * sizeof(float*));
    write_pos = (ma_uint32*)malloc(n_channels * sizeof(ma_uint32));
    if (!delay_lines || !write_pos) {
        free(delay_lines);
        free(write_pos);
        return;
    }

    for (ch = 0; ch < n_channels; ch++) {
        delay_lines[ch] = (float*)calloc(max_delay_samples, sizeof(float));
        write_pos[ch] = 0;
        if (!delay_lines[ch]) {
            for (j = 0; j < ch; j++) free(delay_lines[j]);
            free(delay_lines);
            free(write_pos);
            return;
        }
    }

    phase_inc = (double)rate_hz / (double)sample_rate;
    phase = 0.0;

    for (i = 0; i < n_frames; i++) {
        double p_norm = phase - (double)(ma_int64)phase; // 0..1

        for (ch = 0; ch < n_channels; ch++) {
            ma_uint64 idx = i * n_channels + ch;
            float input_s = (float)in_out_pcm[idx];
            float output = input_s * (1.0f - mix);
            float wet = 0.0f;
            ma_uint32 wp = write_pos[ch];

            if (mode == 0) {  // Flanger
                double delay_ms = manual_ms + depth_ms * sin(two_pi * p_norm);
                if (delay_ms < 0.0) delay_ms = 0.0;
                double delay_samples = (delay_ms / 1000.0) * (double)sample_rate;
                if (delay_samples < 0.5) delay_samples = 0.5;
                if (delay_samples > (double)max_delay_samples - 2)
                    delay_samples = (double)max_delay_samples - 2;

                double read_pos = (double)wp - delay_samples;
                while (read_pos < 0.0) read_pos += (double)max_delay_samples;

                ma_uint32 i0 = (ma_uint32)read_pos % max_delay_samples;
                ma_uint32 i1 = (i0 + 1) % max_delay_samples;
                double frac = read_pos - (double)(ma_uint32)read_pos;

                float delayed = delay_lines[ch][i0] * (1.0f - (float)frac)
                              + delay_lines[ch][i1] * (float)frac;

                wet = delayed;
                output += mix * delayed;

                // feedback into delay line
                delay_lines[ch][wp] = input_s + feedback * delayed;
            }
            else {  // Chorus
                for (v = 0; v < (ma_uint32)voices; v++) {
                    double voice_phase = p_norm + ((double)v / (double)voices);
                    voice_phase = voice_phase - (double)(ma_int64)voice_phase;

                    double delay_ms = manual_ms + depth_ms * sin(two_pi * voice_phase);
                    if (delay_ms < 0.0) delay_ms = 0.0;
                    double delay_samples = (delay_ms / 1000.0) * (double)sample_rate;
                    if (delay_samples < 0.5) delay_samples = 0.5;
                    if (delay_samples > (double)max_delay_samples - 2)
                        delay_samples = (double)max_delay_samples - 2;

                    double read_pos = (double)wp - delay_samples;
                    while (read_pos < 0.0) read_pos += (double)max_delay_samples;

                    ma_uint32 i0 = (ma_uint32)read_pos % max_delay_samples;
                    ma_uint32 i1 = (i0 + 1) % max_delay_samples;
                    double frac = read_pos - (double)(ma_uint32)read_pos;

                    float delayed = delay_lines[ch][i0] * (1.0f - (float)frac)
                                  + delay_lines[ch][i1] * (float)frac;
                    wet += delayed;
                }
                wet /= (float)voices;
                output += mix * wet;
                delay_lines[ch][wp] = input_s;  // no feedback in chorus
            }

            write_pos[ch] = (wp + 1) % max_delay_samples;

            if (output > 32767.0f)  output = 32767.0f;
            if (output < -32768.0f) output = -32768.0f;
            in_out_pcm[idx] = (int16_t)output;
        }
        phase += phase_inc;
    }

    for (ch = 0; ch < n_channels; ch++) free(delay_lines[ch]);
    free(delay_lines);
    free(write_pos);
}

AUDIODSP_API void audiodsp_flanger(int16_t* in_out_pcm, ma_uint64 n_frames, ma_uint32 n_channels, ma_uint32 sample_rate, float rate_hz, float depth_ms, float feedback, float manual_ms, float mix)
{
    _flanger_chorus_process(in_out_pcm, n_frames, n_channels, sample_rate, rate_hz, depth_ms, feedback, manual_ms, mix, 0, 1);
}

AUDIODSP_API void audiodsp_chorus(int16_t* in_out_pcm, ma_uint64 n_frames, ma_uint32 n_channels, ma_uint32 sample_rate, float rate_hz, float depth_ms, float manual_ms, float mix, int voices)
{
    _flanger_chorus_process(in_out_pcm, n_frames, n_channels, sample_rate, rate_hz, depth_ms, 0.0f, manual_ms, mix, 1, voices);
}

AUDIODSP_API void audiodsp_compressor(int16_t* in_out_pcm, ma_uint64 n_frames, ma_uint32 n_channels, ma_uint32 sample_rate, float threshold_db, float ratio,
                                      float attack_ms, float release_ms,
                                      float makeup_gain_db, float knee_width_db)
{
    ma_uint64 i;
    ma_uint32 ch;
    double threshold_lin;
    double makeup_lin;
    double attack_coeff, release_coeff;
    double* gain_db;  // current gain reduction per channel, in dB
    double level_db, desired_gain_db;
    double sample, s, gain_lin;

    if (!in_out_pcm || n_frames == 0 || n_channels == 0 || sample_rate == 0)
        return;

    // Clamp parameters
    if (ratio < 0.01f) ratio = 0.01f;
    if (attack_ms < 0.01f) attack_ms = 0.01f;
    if (release_ms < 0.01f) release_ms = 0.01f;

    threshold_lin = 32768.0 * pow(10.0, threshold_db / 20.0);
    if (threshold_lin < 1.0) threshold_lin = 1.0;

    makeup_lin = pow(10.0, makeup_gain_db / 20.0);

    attack_coeff  = exp(-1.0 / ((attack_ms  / 1000.0) * sample_rate));
    release_coeff = exp(-1.0 / ((release_ms / 1000.0) * sample_rate));

    gain_db = (double*)calloc(n_channels, sizeof(double));
    if (!gain_db) return;

    for (i = 0; i < n_frames; i++) {
        for (ch = 0; ch < n_channels; ch++) {
            ma_uint64 idx = i * n_channels + ch;
            sample = (double)in_out_pcm[idx];

            // Input level in dBFS
            s = fabs(sample);
            if (s < 1.0) s = 1.0;
            level_db = 20.0 * log10(s / 32768.0);

            double slope = 1.0 - 1.0 / (double)ratio;
            double knee = (double)knee_width_db;

            // Exponential knee for smoother transition (broadcast/studio style)
            if (knee < 0.0) knee = 0.0;

            if (ratio >= 1.0f) {
                // Compressor
                if (knee <= 0.0) {
                    // Hard knee
                    desired_gain_db = (level_db > threshold_db)
                                    ? (threshold_db - level_db) * slope
                                    : 0.0;
                } else {
                    // Exponential soft knee (more transparent than quadratic)
                    double x = (level_db - threshold_db) / knee;
                    if (level_db > threshold_db + knee) {
                        desired_gain_db = (threshold_db - level_db) * slope;
                    } else if (level_db > threshold_db - knee) {
                        // Exponential interpolation between hard knee points
                        double t = (x + 1.0) / 2.0;  // 0 at -knee, 1 at +knee
                        double t_smooth = t * t * (3.0 - 2.0 * t);  // smoothstep
                        desired_gain_db = (threshold_db - (threshold_db + knee * t_smooth * 2.0)) * slope;
                    } else {
                        desired_gain_db = 0.0;
                    }
                }
            } else {
                // Expander
                if (knee <= 0.0) {
                    desired_gain_db = (level_db < threshold_db)
                                    ? (threshold_db - level_db) * slope
                                    : 0.0;
                } else {
                    // Exponential soft knee for expander
                    double x = (threshold_db - level_db) / knee;
                    if (level_db < threshold_db - knee) {
                        desired_gain_db = (threshold_db - level_db) * slope;
                    } else if (level_db < threshold_db + knee) {
                        double t = (x + 1.0) / 2.0;
                        double t_smooth = t * t * (3.0 - 2.0 * t);
                        desired_gain_db = (threshold_db - (threshold_db - knee * t_smooth * 2.0)) * slope;
                    } else {
                        desired_gain_db = 0.0;
                    }
                }
            }

            // Smooth with attack / release
            if (desired_gain_db < gain_db[ch]) {
                gain_db[ch] = attack_coeff * gain_db[ch] + (1.0 - attack_coeff) * desired_gain_db;
            } else {
                gain_db[ch] = release_coeff * gain_db[ch] + (1.0 - release_coeff) * desired_gain_db;
            }

            // Apply gain + makeup, clamp to int16
            gain_lin = pow(10.0, gain_db[ch] / 20.0) * makeup_lin;
            s = sample * gain_lin;
            if (s > 32767.0) s = 32767.0;
            if (s < -32768.0) s = -32768.0;
            in_out_pcm[idx] = (int16_t)s;
        }
    }

    free(gain_db);
}

/*
 * Overdrive / Saturation
 *
 * drive: input gain (1.0 = unity, 5.0 = heavily pushed)
 * character: 0.0 = soft clip (tanh, warm/tube-like)
 *            1.0 = hard clip (fuzz/digital distortion)
 *            0.5 = blend of both
 * mix: dry/wet mix 0.0-1.0
 */
AUDIODSP_API void audiodsp_overdrive(int16_t* in_out_pcm, ma_uint64 n_frames, ma_uint32 n_channels, float drive, float character, float mix)
{
    ma_uint64 i;
    ma_uint32 ch;
    double x, d, soft, hard, clipped, y;
    double one_minus_char;
    double one_minus_mix;

    if (!in_out_pcm || n_frames == 0 || n_channels == 0)
        return;

    if (drive < 0.0f) drive = 0.0f;
    if (character < 0.0f) character = 0.0f;
    if (character > 1.0f) character = 1.0f;
    if (mix < 0.0f) mix = 0.0f;
    if (mix > 1.0f) mix = 1.0f;

    one_minus_char = 1.0 - (double)character;
    one_minus_mix  = 1.0 - (double)mix;

    for (i = 0; i < n_frames; i++) {
        for (ch = 0; ch < n_channels; ch++) {
            ma_uint64 idx = i * n_channels + ch;

            x = (double)in_out_pcm[idx] / 32768.0;
            d = x * (double)drive;

            soft = tanh(d);

            hard = d;
            if (hard >  1.0) hard =  1.0;
            if (hard < -1.0) hard = -1.0;

            clipped = soft * one_minus_char + hard * (double)character;
            y = x * one_minus_mix + clipped * (double)mix;

            y *= 32768.0;
            if (y >  32767.0) y =  32767.0;
            if (y < -32768.0) y = -32768.0;
            in_out_pcm[idx] = (int16_t)y;
        }
    }
}

/*
 * Vibrato with Dry/Wet mix
 *
 * A modulated delay line with a continuously varying delay time causes a pitch shift (Doppler effect).
 *
 * rate_hz: LFO speed in Hz
 * depth_ms: peak delay deviation in ms (e.g. 5.0 = ±5ms around center)
 * manual_ms: center/center delay in ms (typically 5–10ms)
 * mix: dry/wet mix 0.0-1.0 (0.0 = dry only, 1.0 = wet only, 0.5 = equal blend)
 */
AUDIODSP_API void audiodsp_vibrato(int16_t* in_out_pcm, ma_uint64 n_frames, ma_uint32 n_channels, ma_uint32 sample_rate, float rate_hz, float depth_ms, float manual_ms, float mix)
{
    ma_uint64 i;
    ma_uint32 ch;
    double phase_inc, phase;
    double two_pi = 2.0 * M_PI;
    double max_delay_ms;
    ma_uint32 max_delay_samples;
    float** delay_lines;
    ma_uint32* write_pos;
    float one_minus_mix;

    if (!in_out_pcm || n_frames == 0 || n_channels == 0 || sample_rate == 0)
        return;

    if (rate_hz <= 0.0f) rate_hz = 0.001f;
    if (depth_ms < 0.0f) depth_ms = 0.0f;
    if (manual_ms < 0.0f) manual_ms = 0.0f;
    if (n_channels > 32) n_channels = 32;

    if (mix < 0.0f) mix = 0.0f;
    if (mix > 1.0f) mix = 1.0f;
    one_minus_mix = 1.0f - mix;

    max_delay_ms = manual_ms + depth_ms;
    max_delay_samples = (ma_uint32)((max_delay_ms / 1000.0) * sample_rate) + 16;
    if (max_delay_samples < 16) max_delay_samples = 16;

    delay_lines = (float**)malloc(n_channels * sizeof(float*));
    write_pos = (ma_uint32*)malloc(n_channels * sizeof(ma_uint32));
    if (!delay_lines || !write_pos) {
        free(delay_lines);
        free(write_pos);
        return;
    }

    for (ch = 0; ch < n_channels; ch++) {
        delay_lines[ch] = (float*)calloc(max_delay_samples, sizeof(float));
        write_pos[ch] = 0;
        if (!delay_lines[ch]) {
            for (ma_uint32 j = 0; j < ch; j++) free(delay_lines[j]);
            free(delay_lines);
            free(write_pos);
            return;
        }
    }

    phase_inc = (double)rate_hz / (double)sample_rate;
    phase = 0.0;

    for (i = 0; i < n_frames; i++) {
        double p_norm = phase - (double)(ma_int64)phase;

        for (ch = 0; ch < n_channels; ch++) {
            ma_uint64 idx = i * n_channels + ch;
            float input_s = (float)in_out_pcm[idx];
            ma_uint32 wp  = write_pos[ch];

            double delay_ms = manual_ms + depth_ms * sin(two_pi * p_norm);
            if (delay_ms < 0.0) delay_ms = 0.0;
            double delay_samples = (delay_ms / 1000.0) * (double)sample_rate;
            if (delay_samples < 0.5) delay_samples = 0.5;
            if (delay_samples > (double)max_delay_samples - 2)
                delay_samples = (double)max_delay_samples - 2;

            double read_pos = (double)wp - delay_samples;
            while (read_pos < 0.0) read_pos += (double)max_delay_samples;

            ma_uint32 i0 = (ma_uint32)read_pos % max_delay_samples;
            ma_uint32 i1 = (i0 + 1) % max_delay_samples;
            double frac = read_pos - (double)(ma_uint32)read_pos;

            float wet = delay_lines[ch][i0] * (1.0f - (float)frac)
                     + delay_lines[ch][i1] * (float)frac;
            float output = input_s * one_minus_mix + wet * mix;

            if (output > 32767.0f) output = 32767.0f;
            if (output < -32768.0f) output = -32768.0f;
            in_out_pcm[idx] = (int16_t)output;

            delay_lines[ch][wp] = input_s;
            write_pos[ch] = (wp + 1) % max_delay_samples;
        }

        phase += phase_inc;
    }

    for (ch = 0; ch < n_channels; ch++) free(delay_lines[ch]);
    free(delay_lines);
    free(write_pos);
}

/*
 * Delay with feedback and stereo panning
 *
 * delay_ms: delay time in milliseconds
 * feedback: feedback amount 0.0-0.99 (higher = longer decay)
 * wet: wet/dry mix 0.0-1.0
 * pan: stereo pan of the wet signal -1.0 (left) to 1.0 (right)
 *      ignored for mono input
 */
AUDIODSP_API void audiodsp_delay(int16_t* in_out_pcm, ma_uint64 n_frames, ma_uint32 n_channels, ma_uint32 sample_rate, float delay_ms, float feedback, float wet, float pan)
{
    ma_uint64 i;
    ma_uint32 ch;
    ma_uint32 delay_samples;
    float** delay_lines;
    ma_uint32* write_pos;
    float pan_l, pan_r;
    float input_s, delayed, output;

    if (!in_out_pcm || n_frames == 0 || n_channels == 0 || sample_rate == 0)
        return;

    if (delay_ms < 0.0f) delay_ms = 0.0f;
    if (feedback < 0.0f) feedback = 0.0f;
    if (feedback > 0.99f) feedback = 0.99f;
    if (wet < 0.0f) wet = 0.0f;
    if (wet > 1.0f) wet = 1.0f;
    if (pan < -1.0f) pan = -1.0f;
    if (pan > 1.0f) pan = 1.0f;

    delay_samples = (ma_uint32)((delay_ms / 1000.0) * sample_rate);
    if (delay_samples < 1) delay_samples = 1;

    delay_lines = (float**)malloc(n_channels * sizeof(float*));
    write_pos = (ma_uint32*)malloc(n_channels * sizeof(ma_uint32));
    if (!delay_lines || !write_pos) {
        free(delay_lines);
        free(write_pos);
        return;
    }

    for (ch = 0; ch < n_channels; ch++) {
        delay_lines[ch] = (float*)calloc(delay_samples, sizeof(float));
        write_pos[ch] = 0;
        if (!delay_lines[ch]) {
            for (ma_uint32 j = 0; j < ch; j++) free(delay_lines[j]);
            free(delay_lines);
            free(write_pos);
            return;
        }
    }

    pan_l = 1.0f;
    pan_r = 1.0f;
    if (n_channels == 2) {
        pan_l = 0.5f - pan * 0.5f;
        pan_r = 0.5f + pan * 0.5f;
    }

    for (i = 0; i < n_frames; i++) {
        for (ch = 0; ch < n_channels; ch++) {
            ma_uint64 idx = i * n_channels + ch;
            input_s = (float)in_out_pcm[idx];
            ma_uint32 wp = write_pos[ch];

            delayed = delay_lines[ch][wp];
            delay_lines[ch][wp] = input_s + delayed * feedback;
            write_pos[ch] = (wp + 1) % delay_samples;

            float pan_gain = (n_channels == 2 && ch == 1) ? pan_r : pan_l;
            if (n_channels != 2) pan_gain = 1.0f;

            output = input_s * (1.0f - wet) + delayed * wet * pan_gain;

            if (output > 32767.0f) output = 32767.0f;
            if (output < -32768.0f) output = -32768.0f;
            in_out_pcm[idx] = (int16_t)output;
        }
    }

    for (ch = 0; ch < n_channels; ch++) free(delay_lines[ch]);
    free(delay_lines);
    free(write_pos);
}

/*
 * Ring Modulator
 *
 * Multiply the input signal by a carrier sine wave.
 * Produces sum and difference frequencies for a metallic/robotic sound.
 *
 * carrier_hz: frequency of the modulating sine wave
 * mix: dry/wet mix 0.0-1.0 (1.0 = pure ring modulation)
 */
AUDIODSP_API void audiodsp_ringmod(int16_t* in_out_pcm, ma_uint64 n_frames, ma_uint32 n_channels, ma_uint32 sample_rate, float carrier_hz, float mix)
{
    ma_uint64 i;
    ma_uint32 ch;
    double phase_inc;
    double phase;
    double two_pi = 2.0 * M_PI;
    double s, modulator, output;
    float one_minus_mix;

    if (!in_out_pcm || n_frames == 0 || n_channels == 0 || sample_rate == 0)
        return;

    if (carrier_hz < 0.0f) carrier_hz = 0.0f;
    if (mix < 0.0f) mix = 0.0f;
    if (mix > 1.0f) mix = 1.0f;

    phase_inc = (double)carrier_hz / (double)sample_rate;
    phase = 0.0;
    one_minus_mix = 1.0f - mix;

    for (i = 0; i < n_frames; i++) {
        modulator = sin(two_pi * phase);

        for (ch = 0; ch < n_channels; ch++) {
            ma_uint64 idx = i * n_channels + ch;
            s = (double)in_out_pcm[idx] / 32768.0;
            output = s * (one_minus_mix + modulator * mix);
            output *= 32768.0;
            if (output > 32767.0) output = 32767.0;
            if (output < -32768.0) output = -32768.0;
            in_out_pcm[idx] = (int16_t)output;
        }

        phase += phase_inc;
        phase -= (double)(ma_int64)phase;  // keep in 0..1
    }
}

// ------------------------------------------------------------------
// De-esser: sidechain compressor targeting sibilance (4-10 kHz)
// ------------------------------------------------------------------

/*
 * Simple 2nd-order bandpass (state-variable filter) for detection.
 * Returns the bandpass-filtered sample (used for envelope detection).
 */
static double _deesser_bp_tick(double input, double* s1, double* s2, double f, double q)
{
    double low  = *s1 + f * (*s2);
    double high = input - low - q * (*s2);
    double band = f * high + (*s2);
    *s1 = low + f * band;
    *s2 = band;
    return band;
}

AUDIODSP_API void audiodsp_deesser(int16_t* in_out_pcm, ma_uint64 n_frames, ma_uint32 n_channels, ma_uint32 sample_rate,
                                   float threshold_db, float ratio,
                                   float attack_ms, float release_ms,
                                   float freq_low_hz, float freq_high_hz,
                                   float reduction_db, float pre_delay_ms)
{
    if (!in_out_pcm || n_frames == 0 || n_channels == 0 || sample_rate == 0) return;

    // Parameter clamping
    if (ratio < 1.0f) ratio = 1.0f;
    if (attack_ms < 0.5f) attack_ms = 0.5f;
    if (release_ms < 1.0f) release_ms = 1.0f;
    if (freq_low_hz < 200.0f) freq_low_hz = 200.0f;
    if (freq_high_hz > sample_rate * 0.45f) freq_high_hz = sample_rate * 0.45f;
    if (freq_high_hz <= freq_low_hz) freq_high_hz = freq_low_hz + 2000.0f;
    if (reduction_db < 0.0f) reduction_db = 0.0f;
    if (reduction_db > 40.0f) reduction_db = 40.0f;
    if (pre_delay_ms < 0.0f) pre_delay_ms = 0.0f;
    if (pre_delay_ms > 10.0f) pre_delay_ms = 10.0f;

    // Filter design (single bandpass)
    double fc = sqrt((double)freq_low_hz * (double)freq_high_hz);  // Geometric center
    double bw = (double)freq_high_hz - (double)freq_low_hz;        // Bandwidth
    double q  = (bw > 1.0) ? fc / bw : 1.0;                        // Q factor
    if (q < 0.1) q = 0.1;
    if (q > 10.0) q = 10.0;
    double f = 2.0 * sin(M_PI * fc / (double)sample_rate);         // SVF frequency coeff

    // Pre-delay buffer setup
    ma_uint32 pre_delay_samples = (ma_uint32)(pre_delay_ms * sample_rate / 1000.0);
    if (pre_delay_samples < 1) pre_delay_samples = 1;
    if (pre_delay_samples > 512) pre_delay_samples = 512; // Safety cap

    // State allocation
    double* gain_db = (double*)calloc(n_channels, sizeof(double));
    double* s1 = (double*)calloc(n_channels, sizeof(double));
    double* s2 = (double*)calloc(n_channels, sizeof(double));
    double* sidechain_buf = (double*)calloc(n_channels * pre_delay_samples, sizeof(double));

    if (!gain_db || !s1 || !s2 || !sidechain_buf) {
        free(gain_db); free(s1); free(s2); free(sidechain_buf);
        return;
    }

    // Compressor constants
    double attack_coeff = exp(-1.0 / ((attack_ms  / 1000.0) * sample_rate));
    double release_coeff = exp(-1.0 / ((release_ms / 1000.0) * sample_rate));
    double slope = 1.0 - 1.0 / (double)ratio;
    ma_uint32 delay_wp = 0;

    for (ma_uint64 i = 0; i < n_frames; i++) {
        for (ma_uint32 ch = 0; ch < n_channels; ch++) {
            ma_uint64 idx = i * n_channels + ch;
            double sample = (double)in_out_pcm[idx];

            // Pre-delay circular buffer (per-channel)
            ma_uint32 buf_idx = ch * pre_delay_samples + (delay_wp % pre_delay_samples);
            double delayed = sidechain_buf[buf_idx];
            sidechain_buf[buf_idx] = sample;

            // Bandpass filter for sibilance detection
            double bp_out = _deesser_bp_tick(delayed, &s1[ch], &s2[ch], f, q);

            // Envelope follower (peak)
            double env = fabs(bp_out);
            if (env < 1e-6) env = 1e-6; // Prevent log(0)
            double env_db = 20.0 * log10(env / 32768.0);

            // Compressor gain reduction calculation
            double desired_gr = 0.0;
            if (env_db > threshold_db) {
                double excess = env_db - threshold_db;
                desired_gr = -excess * slope;
                if (desired_gr < -reduction_db) desired_gr = -reduction_db;
            }

            // Smooth gain reduction (attack/release)
            if (desired_gr < gain_db[ch]) {
                // Attack: signal rising, reduce gain quickly
                gain_db[ch] = attack_coeff * gain_db[ch] + (1.0 - attack_coeff) * desired_gr;
            } else {
                // Release: signal falling, restore gain slowly
                gain_db[ch] = release_coeff * gain_db[ch] + (1.0 - release_coeff) * desired_gr;
            }

            // Apply gain reduction to original sample
            double gr_lin = pow(10.0, gain_db[ch] / 20.0);
            double out = sample * gr_lin;

            // Clamp & write back
            if (out > 32767.0) out = 32767.0;
            if (out < -32768.0) out = -32768.0;
            in_out_pcm[idx] = (int16_t)out;
        }
        delay_wp++;
        if (delay_wp >= pre_delay_samples) delay_wp = 0;
    }

    free(gain_db);
    free(s1);
    free(s2);
    free(sidechain_buf);
}

/*
 * Algorithmic Reverb (Schroeder/Moorer style)
 * 4 parallel comb filters + 2 series all-pass filters + first-order damping.
 *
 * decay_time_ms: overall tail length (100-5000)
 * dampening_hz: feedback LPF cutoff (200-5000, controls brightness)
 * wet: wet/dry mix 0.0-1.0
*/
AUDIODSP_API void audiodsp_reverb(int16_t* in_out_pcm, ma_uint64 n_frames, ma_uint32 n_channels, ma_uint32 sample_rate,
                                  float decay_time_ms, float dampening_hz, float wet)
{
    if (!in_out_pcm || n_frames == 0 || n_channels == 0 || sample_rate == 0) return;
    if (decay_time_ms < 50.0f) decay_time_ms = 50.0f;
    if (dampening_hz < 100.0f) dampening_hz = 100.0f;
    if (wet < 0.0f) wet = 0.0f;
    if (wet > 1.0f) wet = 1.0f;

    float dry = 1.0f - wet;
    float decay_scale = decay_time_ms / 1000.0f;
    //float feedback = powf(0.5f, decay_scale); // this decays very fast for long tails
    float feedback = powf(0.996f, decay_scale * sample_rate * 0.001f);
    float alpha = 1.0f / (1.0f + ((float)sample_rate / (2.0f * dampening_hz)));

    // Base delays in seconds (primes scaled to decay)
    float comb_delays_s[4] = {0.020f, 0.030f, 0.040f, 0.050f};
    float ap_delays_s[2] = {0.005f, 0.010f};

    // Per-channel state
    typedef struct {
        float* comb_buf[4]; float* ap_buf[2];
        float comb_lp[4];
        uint32_t comb_len[4]; uint32_t ap_len[2];
        uint32_t comb_wp[4]; uint32_t ap_wp[2];
    } ReverbState;

    ReverbState** states = (ReverbState**)calloc(n_channels, sizeof(ReverbState*));
    if (!states) return;

    for (ma_uint32 ch = 0; ch < n_channels; ch++) {
        ReverbState* s = (ReverbState*)calloc(1, sizeof(ReverbState));
        for (int i = 0; i < 4; i++) {
            s->comb_len[i] = (uint32_t)(comb_delays_s[i] * decay_scale * sample_rate) + 16;
            if (s->comb_len[i] < 16) s->comb_len[i] = 16;
            s->comb_buf[i] = (float*)calloc(s->comb_len[i], sizeof(float));
        }
        for (int i = 0; i < 2; i++) {
            s->ap_len[i] = (uint32_t)(ap_delays_s[i] * decay_scale * sample_rate) + 16;
            if (s->ap_len[i] < 16) s->ap_len[i] = 16;
            s->ap_buf[i] = (float*)calloc(s->ap_len[i], sizeof(float));
        }
        states[ch] = s;
    }

    double* out_buf = (double*)calloc(n_frames * n_channels, sizeof(double));
    if (!out_buf) { for (ma_uint32 ch = 0; ch < n_channels; ch++) { for (int i=0;i<4;i++) free(states[ch]->comb_buf[i]); for (int i=0;i<2;i++) free(states[ch]->ap_buf[i]); free(states[ch]); } free(states); return; }

    for (ma_uint64 i = 0; i < n_frames; i++) {
        for (ma_uint32 ch = 0; ch < n_channels; ch++) {
            float input = (float)in_out_pcm[i * n_channels + ch];
            float wet_sum = 0.0f;
            ReverbState* s = states[ch];

            // 1. Comb filters (parallel)
            for (int c = 0; c < 4; c++) {
                uint32_t d = s->comb_len[c];
                uint32_t wp = s->comb_wp[c];
                uint32_t rp = (wp + d - 1) % d;
                float delayed = s->comb_buf[c][rp];

                // First-order damping
                s->comb_lp[c] = s->comb_lp[c] + alpha * (delayed - s->comb_lp[c]);
                float damped = s->comb_lp[c];

                // Feedback
                s->comb_buf[c][wp] = input + feedback * damped;
                s->comb_wp[c] = (wp + 1) % d;
                wet_sum += damped;
            }

            // 2. All-pass filters (series)
            float ap_input = wet_sum;
            for (int a = 0; a < 2; a++) {
                uint32_t d = s->ap_len[a];
                uint32_t wp = s->ap_wp[a];
                uint32_t rp = (wp + d - 1) % d;
                float y_prev = s->ap_buf[a][rp];
                float y_cur = y_prev + 0.5f * (ap_input - y_prev); // Standard 1st-order AP
                s->ap_buf[a][wp] = y_cur;
                s->ap_wp[a] = (wp + 1) % d;
                ap_input = y_cur;
            }

            // 3. Wet/Dry mix
            out_buf[i * n_channels + ch] = (double)input * dry + (double)ap_input * wet;
        }
    }

    // Write back to in_out_pcm (in-place safe)
    for (ma_uint64 i = 0; i < n_frames * n_channels; i++) {
        double s = out_buf[i] * 32768.0;
        if (s >  32767.0) s =  32767.0;
        if (s < -32768.0) s = -32768.0;
        in_out_pcm[i] = (int16_t)s;
    }

    free(out_buf);
    for (ma_uint32 ch = 0; ch < n_channels; ch++) {
        for (int i = 0; i < 4; i++) free(states[ch]->comb_buf[i]);
        for (int i = 0; i < 2; i++) free(states[ch]->ap_buf[i]);
        free(states[ch]);
    }
    free(states);
}

/*
 * Reverb Swell (reverse reverb / swell reverb)
 *
 * Creates a reverb tail that builds in intensity rather than decaying.
 * Algorithm: multi-tap delay with exponentially spaced taps, feedback,
 * and a linearly rising wet envelope. The tail is reversed in time.
 *
 * decay_time_ms: total length of the swell tail
 * n_taps: number of delay taps (4-16, default 8)
 * feedback: feedback per tap 0.0-0.95
 * rise_shape: 0.0 = linear rise, 1.0 = exponential rise (slow start, fast peak)
 * mix: wet/dry mix 0.0-1.0
 */
AUDIODSP_API void audiodsp_reverb_swell(int16_t* in_out_pcm, ma_uint64 n_frames, ma_uint32 n_channels, ma_uint32 sample_rate, float decay_time_ms, int n_taps, float feedback, float rise_shape, float mix)
{
    ma_uint64 i;
    ma_uint32 ch, t;
    double total_decay_samples;
    ma_uint64 tail_samples;
    double* tail;           // interleaved or per-channel? per-channel simpler
    double** tails;         // [channel][sample]
    ma_uint32* tap_delays;
    double* tap_gains;
    double* delay_lines[32];
    ma_uint32 delay_lens[32];
    ma_uint32 write_pos[32];
    double sample, delayed, wet_sum;
    double rise, envelope;
    double output;

    if (!in_out_pcm || n_frames == 0 || n_channels == 0 || sample_rate == 0)
        return;
    if (n_channels > 32) n_channels = 32;

    if (decay_time_ms < 10.0f) decay_time_ms = 10.0f;
    if (n_taps < 2) n_taps = 2;
    if (n_taps > 16) n_taps = 16;
    if (feedback < 0.0f) feedback = 0.0f;
    if (feedback > 0.95f) feedback = 0.95f;
    if (rise_shape < 0.0f) rise_shape = 0.0f;
    if (rise_shape > 1.0f) rise_shape = 1.0f;
    if (mix < 0.0f) mix = 0.0f;
    if (mix > 1.0f) mix = 1.0f;

    total_decay_samples = (decay_time_ms / 1000.0) * sample_rate;
    tail_samples = (ma_uint64)total_decay_samples;

    // Allocate per-channel tail buffers
    tails = (double**)malloc(n_channels * sizeof(double*));
    for (ch = 0; ch < n_channels; ch++) {
        tails[ch] = (double*)calloc(tail_samples, sizeof(double));
        if (!tails[ch]) {
            for (ma_uint32 j = 0; j < ch; j++) free(tails[j]);
            free(tails);
            return;
        }
    }

    // Compute tap delays: exponentially spaced
    tap_delays = (ma_uint32*)malloc(n_taps * sizeof(ma_uint32));
    tap_gains = (double*)malloc(n_taps * sizeof(double));
    for (t = 0; t < n_taps; t++) {
        double frac = (double)(t + 1) / (double)n_taps;
        tap_delays[t] = (ma_uint32)(total_decay_samples * frac * frac);
        if (tap_delays[t] < 1) tap_delays[t] = 1;
        tap_gains[t] = pow(1.0 - frac, 0.5);  // earlier taps quieter
    }

    // Allocate delay lines for each tap x channel
    for (t = 0; t < n_taps; t++) {
        delay_lens[t] = tap_delays[t] + 1;
        delay_lines[t] = (double*)calloc(delay_lens[t], sizeof(double));
        write_pos[t] = 0;
    }

    // Pass 1: generate reverb tail (forward) into tail buffers
    for (i = 0; i < n_frames; i++) {
        for (ch = 0; ch < n_channels; ch++) {
            ma_uint64 idx = i * n_channels + ch;
            sample = (double)in_out_pcm[idx];

            wet_sum = 0.0;
            for (t = 0; t < n_taps; t++) {
                ma_uint32 wp = write_pos[t];
                ma_uint32 rp = (wp + delay_lens[t] - tap_delays[t]) % delay_lens[t];
                delayed = delay_lines[t][rp];
                delay_lines[t][wp] = sample + delayed * feedback;
                write_pos[t] = (wp + 1) % delay_lens[t];
                wet_sum += delayed * tap_gains[t];
            }

            // Write into tail buffer if within decay window
            if (i < tail_samples) {
                tails[ch][i] = wet_sum;
            }
        }
    }

    // Flush remaining decay into tail buffers
    for (i = n_frames; i < tail_samples; i++) {
        for (ch = 0; ch < n_channels; ch++) {
            wet_sum = 0.0;
            for (t = 0; t < n_taps; t++) {
                ma_uint32 wp = write_pos[t];
                ma_uint32 rp = (wp + delay_lens[t] - tap_delays[t]) % delay_lens[t];
                delayed = delay_lines[t][rp];
                delay_lines[t][wp] = delayed * feedback;  // no new input
                write_pos[t] = (wp + 1) % delay_lens[t];
                wet_sum += delayed * tap_gains[t];
            }
            tails[ch][i] = wet_sum;
        }
    }

    // Pass 2: reverse the tail and apply rising envelope
    for (ch = 0; ch < n_channels; ch++) {
        // Reverse in-place
        for (i = 0; i < tail_samples / 2; i++) {
            double tmp = tails[ch][i];
            tails[ch][i] = tails[ch][tail_samples - 1 - i];
            tails[ch][tail_samples - 1 - i] = tmp;
        }

        // Apply rising envelope
        for (i = 0; i < tail_samples; i++) {
            double frac = (double)i / (double)(tail_samples - 1);
            if (rise_shape > 0.5) {
                envelope = frac * frac;  // exponential-ish
            } else {
                envelope = frac;         // linear
            }
            tails[ch][i] *= envelope;
        }
    }

    // Pass 3: mix reversed tail back with original audio
    // Tail starts before the dry signal (classic reverse reverb placement)
    ma_uint64 pre_swell = tail_samples / 4;  // tail starts 25% before dry

    for (i = 0; i < n_frames + tail_samples; i++) {
        for (ch = 0; ch < n_channels; ch++) {
            double dry = 0.0;
            double wet = 0.0;

            // Dry signal at its original position (shifted by pre_swell)
            ma_uint64 dry_idx = i;
            if (dry_idx >= pre_swell && dry_idx < pre_swell + n_frames) {
                dry = (double)in_out_pcm[(dry_idx - pre_swell) * n_channels + ch] / 32768.0;
            }

            // Wet tail
            if (i < tail_samples) {
                wet = tails[ch][i] / 32768.0;
            }

            output = dry * (1.0 - mix) + wet * mix;
            output *= 32768.0;

            if (output > 32767.0) output = 32767.0;
            if (output < -32768.0) output = -32768.0;

            // Write back if within original frame range
            if (i >= pre_swell && i < pre_swell + n_frames) {
                in_out_pcm[(i - pre_swell) * n_channels + ch] = (int16_t)output;
            }
        }
    }

    // Cleanup
    for (ch = 0; ch < n_channels; ch++) free(tails[ch]);
    free(tails);
    free(tap_delays);
    free(tap_gains);
    for (t = 0; t < n_taps; t++) free(delay_lines[t]);
}

// ------------------------------------------------------------------
// Phaser
// ------------------------------------------------------------------

/*
 * 1st-order allpass filter with modulated coefficient.
 * y[n] = -g * x[n] + x[n-1] + g * y[n-1]
 * where g = (tan(pi * fc / fs) - 1) / (tan(pi * fc / fs) + 1)
 */
static double _allpass_tick(double input, double* state, double g)
{
    double output = -g * input + *state;
    *state = input + g * output;
    return output;
}

AUDIODSP_API void audiodsp_phaser(int16_t* in_out_pcm, ma_uint64 n_frames, ma_uint32 n_channels, ma_uint32 sample_rate, float rate_hz, float depth, int stages, float resonance, float mix)
{
    ma_uint64 i;
    ma_uint32 ch, s;
    double phase_inc, phase;
    double two_pi = 2.0 * M_PI;
    double min_freq, max_freq;
    double* allpass_states;  // [channel][stage]
    double* feedback_state;  // [channel]
    double g, fc, tan_term;
    double input_s, ap_out, output;
    double fb;

    if (!in_out_pcm || n_frames == 0 || n_channels == 0 || sample_rate == 0)
        return;
    if (n_channels > 32) n_channels = 32;

    if (rate_hz <= 0.0f) rate_hz = 0.001f;
    if (depth < 0.0f) depth = 0.0f;
    if (depth > 1.0f) depth = 1.0f;
    if (stages < 2) stages = 2;
    if (stages > 24) stages = 24;
    if (stages % 2 != 0) stages++;  // enforce even for symmetry
    if (resonance < 0.0f) resonance = 0.0f;
    if (resonance > 0.99f) resonance = 0.99f;
    if (mix < 0.0f) mix = 0.0f;
    if (mix > 1.0f) mix = 1.0f;

    // Frequency sweep range: 200 Hz to 16 kHz, scaled by depth
    min_freq = 200.0;
    max_freq = 16000.0 * depth;
    if (max_freq < min_freq + 100.0) max_freq = min_freq + 100.0;
    if (max_freq > (double)sample_rate * 0.45) max_freq = (double)sample_rate * 0.45;

    phase_inc = (double)rate_hz / (double)sample_rate;
    phase = 0.0;

    allpass_states = (double*)calloc(n_channels * stages, sizeof(double));
    feedback_state = (double*)calloc(n_channels, sizeof(double));
    if (!allpass_states || !feedback_state) {
        free(allpass_states);
        free(feedback_state);
        return;
    }

    for (i = 0; i < n_frames; i++) {
        // LFO: 0..1 sine, mapped to frequency
        double lfo = 0.5 + 0.5 * sin(two_pi * phase);
        fc = min_freq + lfo * (max_freq - min_freq);

        // Allpass coefficient g for this frequency
        tan_term = tan(M_PI * fc / (double)sample_rate);
        g = (tan_term - 1.0) / (tan_term + 1.0);

        for (ch = 0; ch < n_channels; ch++) {
            ma_uint64 idx = i * n_channels + ch;
            input_s = (double)in_out_pcm[idx] / 32768.0;

            // Feedback from previous output
            fb = feedback_state[ch] * (double)resonance;
            input_s += fb;

            // Cascade allpass stages
            ap_out = input_s;
            for (s = 0; s < (ma_uint32)stages; s++) {
                ap_out = _allpass_tick(ap_out,
                                       &allpass_states[ch * stages + s], g);
            }

            // Notch filter characteristic: dry - wet
            output = input_s * (1.0 - mix) + (input_s - ap_out) * mix;

            // Clamp and store feedback
            if (output > 1.0) output = 1.0;
            if (output < -1.0) output = -1.0;
            feedback_state[ch] = output;

            output *= 32768.0;
            if (output > 32767.0) output = 32767.0;
            if (output < -32768.0) output = -32768.0;
            in_out_pcm[idx] = (int16_t)output;
        }

        phase += phase_inc;
        phase -= (double)(ma_int64)phase;
    }

    free(allpass_states);
    free(feedback_state);
}

/*
 * Reverse playback
 *
 * Simply reverses the sample order in-place.
 */
AUDIODSP_API void audiodsp_reverse(int16_t* in_out_pcm, ma_uint64 n_frames, ma_uint32 n_channels)
{
    ma_uint64 i, j;
    ma_uint32 ch;
    int16_t tmp;

    if (!in_out_pcm || n_frames == 0 || n_channels == 0)
        return;

    for (ch = 0; ch < n_channels; ch++) {
        for (i = 0, j = n_frames - 1; i < j; i++, j--) {
            tmp = in_out_pcm[i * n_channels + ch];
            in_out_pcm[i * n_channels + ch] = in_out_pcm[j * n_channels + ch];
            in_out_pcm[j * n_channels + ch] = tmp;
        }
    }
}

/*
 * Apply TPDF (Triangular Probability Density Function) dither to PCM data.
 * Essential after bitcrushing, sample-rate reduction, or heavy EQ to prevent
 * quantization distortion and harsh aliasing artifacts.
 * 
 * in_out_pcm: interleaved int16_t buffer (modified in place)
 * n_frames: number of PCM frames
 * n_channels: channel count
 * noise_floor_db: target noise floor in dBFS (e.g. -90.0f = transparent, -60.0f = audible)
 */
AUDIODSP_API void audiodsp_dither(int16_t* in_out_pcm, ma_uint64 n_frames, ma_uint32 n_channels, float noise_floor_db)
{
    if (!in_out_pcm || n_frames == 0 || n_channels == 0) return;

    if (noise_floor_db > -12.0f) noise_floor_db = -12.0f;
    if (noise_floor_db < -96.0f) noise_floor_db = -96.0f;

    double scale = pow(10.0, noise_floor_db / 20.0);
    uint32_t rng = 0x12345678; // Deterministic seed

    for (ma_uint64 i = 0; i < n_frames; i++) {
        for (ma_uint32 ch = 0; ch < n_channels; ch++) {
            ma_uint64 idx = i * n_channels + ch;
            double sample = (double)in_out_pcm[idx];

            // Fast XorShift32 PRNG -> two uniform [0, 1) values
            rng ^= (rng << 13); rng ^= (rng >> 17); rng ^= (rng << 5);
            double r1 = ((double)(rng & 0x7FFFFFFF)) / (double)0x7FFFFFFF;

            rng ^= (rng << 13); rng ^= (rng >> 17); rng ^= (rng << 5);
            double r2 = ((double)(rng & 0x7FFFFFFF)) / (double)0x7FFFFFFF;

            // TPDF dither: sum of two uniforms, scaled to [-1, 1]
            double noise = (r1 + r2 - 1.0) * scale;

            double out = sample + noise * 32768.0;
            if (out > 32767.0) out = 32767.0;
            if (out < -32768.0) out = -32768.0;
            in_out_pcm[idx] = (int16_t)out;
        }
    }
}

/*
 * Mid/Side stereo imager. Allows independent control of center (Mid) and stereo width (Side).
 * 
 * in_out_pcm: interleaved int16_t buffer (modified in place)
 * n_frames: number of PCM frames
 * n_channels: channel count (only processes stereo; mono is passed through unchanged)
 * mid_gain_db: gain applied to the Mid signal (center content). +6dB = louder center, -6dB = hollow
 * side_gain_db: gain applied to the Side signal (stereo width). +6dB = wider, -6dB = narrower
 * mix: dry/wet blend 0.0-1.0 (0.0 = original, 1.0 = full M/S processing)
 */
AUDIODSP_API void audiodsp_stereo_imager(int16_t* in_out_pcm, ma_uint64 n_frames, ma_uint32 n_channels, float mid_gain_db, float side_gain_db, float mix)
{
    if (!in_out_pcm || n_frames == 0 || n_channels == 0) return;
    if (n_channels != 2) return; // Mono passthrough

    if (mid_gain_db < -60.0f) mid_gain_db = -60.0f;
    if (mid_gain_db > 12.0f) mid_gain_db = 12.0f;
    if (side_gain_db < -60.0f) side_gain_db = -60.0f;
    if (side_gain_db > 12.0f) side_gain_db = 12.0f;
    if (mix < 0.0f) mix = 0.0f;
    if (mix > 1.0f) mix = 1.0f;

    double mid_lin = pow(10.0, mid_gain_db / 20.0);
    double side_lin = pow(10.0, side_gain_db / 20.0);
    double dry = 1.0 - (double)mix;
    double wet = (double)mix;

    for (ma_uint64 i = 0; i < n_frames; i++) {
        double l = (double)in_out_pcm[i * 2];
        double r = (double)in_out_pcm[i * 2 + 1];

        // L/R -> M/S conversion
        double m = (l + r) * 0.5;
        double s = (l - r) * 0.5;

        // Apply gains
        m *= mid_lin;
        s *= side_lin;

        // M/S -> L/R reconstruction
        double l_new = m + s;
        double r_new = m - s;

        // Dry/wet mix
        double out_l = l * dry + l_new * wet;
        double out_r = r * dry + r_new * wet;

        if (out_l > 32767.0) out_l = 32767.0;
        if (out_l < -32768.0) out_l = -32768.0;
        if (out_r > 32767.0) out_r = 32767.0;
        if (out_r < -32768.0) out_r = -32768.0;

        in_out_pcm[i * 2] = (int16_t)out_l;
        in_out_pcm[i * 2 + 1] = (int16_t)out_r;
    }
}

/*
 * Envelope-driven auto-wah effect. Tracks input dynamics and modulates a bandpass filter.
 * 
 * in_out_pcm: interleaved int16_t buffer (modified in place)
 * n_frames: number of PCM frames
 * n_channels: channel count
 * sample_rate: sample rate in Hz
 * attack_ms: how fast the filter opens when signal rises (1.0-50.0)
 * release_ms: how fast the filter closes when signal falls (1.0-500.0)
 * min_freq: lowest filter frequency when quiet (20-500 Hz)
 * max_freq: highest filter frequency at peak (500-8000 Hz)
 * resonance: filter Q factor (0.5-10.0, higher = more pronounced wah)
 * mix: dry/wet blend 0.0-1.0
 */
AUDIODSP_API void audiodsp_autowah(int16_t* in_out_pcm, ma_uint64 n_frames, ma_uint32 n_channels, ma_uint32 sample_rate,
                                   float attack_ms, float release_ms, float min_freq, float max_freq, float resonance, float mix)
{
    if (!in_out_pcm || n_frames == 0 || n_channels == 0 || sample_rate == 0) return;

    if (attack_ms < 1.0f) attack_ms = 1.0f;
    if (release_ms < 1.0f) release_ms = 1.0f;
    if (min_freq < 20.0f) min_freq = 20.0f;
    if (max_freq > sample_rate * 0.45f) max_freq = sample_rate * 0.45f;
    if (max_freq <= min_freq) max_freq = min_freq + 500.0f;
    if (resonance < 0.1f) resonance = 0.1f;
    if (resonance > 10.0f) resonance = 10.0f;
    if (mix < 0.0f) mix = 0.0f;
    if (mix > 1.0f) mix = 1.0f;

    double attack_coeff = exp(-1.0 / ((attack_ms / 1000.0) * sample_rate));
    double release_coeff = exp(-1.0 / ((release_ms / 1000.0) * sample_rate));
    double dry = 1.0 - (double)mix;
    double wet = (double)mix;
    double freq_range = (double)max_freq - (double)min_freq;

    // Convert Resonance (Q) to Damping for SVF
    double damping = 1.0 / (double)resonance;

    double* env = (double*)calloc(n_channels, sizeof(double));
    double* s1 = (double*)calloc(n_channels, sizeof(double));
    double* s2 = (double*)calloc(n_channels, sizeof(double));
    if (!env || !s1 || !s2) { free(env); free(s1); free(s2); return; }

    for (ma_uint64 i = 0; i < n_frames; i++) {
        for (ma_uint32 ch = 0; ch < n_channels; ch++) {
            ma_uint64 idx = i * n_channels + ch;
            double sample = (double)in_out_pcm[idx] / 32768.0;

            // Peak envelope follower
            double abs_s = fabs(sample);
            if (abs_s > env[ch]) {
                env[ch] = attack_coeff * env[ch] + (1.0 - attack_coeff) * abs_s;
            } else {
                env[ch] = release_coeff * env[ch] + (1.0 - release_coeff) * abs_s;
            }

            // Normalize envelope to 0..1 and map to frequency
            double env_norm = fmin(env[ch], 1.0);
            double fc = (double)min_freq + env_norm * freq_range;

            // SVF Bandpass (matches the _deesser_bp_tick structure)
            double f = 2.0 * sin(M_PI * fc / (double)sample_rate);
            if (f > 2.0) f = 2.0;
            if (f < 0.0) f = 0.0;

            double low = s1[ch] + f * s2[ch];
            double high = sample - low - damping * s2[ch];
            double band = f * high + s2[ch];
            s1[ch] = low + f * band;
            s2[ch] = band;

            // Dry/wet mix
            double out = sample * dry + band * wet;

            // Clamp & write
            double scaled = out * 32768.0;
            if (scaled > 32767.0) scaled = 32767.0;
            if (scaled < -32768.0) scaled = -32768.0;

            in_out_pcm[idx] = (int16_t)scaled;
        }
    }

    free(env);
    free(s1);
    free(s2);
}

/*
 * Auto-pan: LFO-driven stereo panning
 *
 * rate_hz: LFO speed
 * depth: pan width 0.0-1.0 (0.0 = center, 1.0 = hard left/right)
 * wave: 0 = sine, 1 = triangle, 2 = square
 */
AUDIODSP_API void audiodsp_autopan(int16_t* in_out_pcm, ma_uint64 n_frames, ma_uint32 n_channels, ma_uint32 sample_rate, float rate_hz, float depth, int wave)
{
    ma_uint64 i;
    double phase_inc, phase;
    double two_pi = 2.0 * M_PI;
    double pan, l_gain, r_gain, p_norm;
    double s_l, s_r, out_l, out_r;

    if (!in_out_pcm || n_frames == 0 || n_channels == 0 || sample_rate == 0)
        return;
    if (n_channels != 2) return;  // mono passthrough - no-op

    if (rate_hz <= 0.0f) rate_hz = 0.001f;
    if (depth < 0.0f) depth = 0.0f;
    if (depth > 1.0f) depth = 1.0f;

    phase_inc = (double)rate_hz / (double)sample_rate;
    phase = 0.0;

    for (i = 0; i < n_frames; i++) {
        p_norm = phase - (double)(ma_int64)phase;

        switch (wave) {
            case 2:  // square
                pan = (p_norm < 0.5) ? 1.0 : -1.0;
                break;
            case 1:  // triangle
                pan = (p_norm < 0.5)
                    ? (p_norm * 4.0 - 1.0)
                    : (3.0 - p_norm * 4.0);
                break;
            default: // sine
                pan = sin(two_pi * p_norm);
                break;
        }

        pan *= (double)depth;

        // Map pan from [-1, 1] to [0, 1]
        double pan_norm = pan * 0.5 + 0.5;
        l_gain = cos(M_PI * 0.25 * (1.0 - pan_norm)) * 1.41421356;
        r_gain = sin(M_PI * 0.25 * (1.0 + pan_norm)) * 1.41421356;

        s_l = (double)in_out_pcm[i * 2];
        s_r = (double)in_out_pcm[i * 2 + 1];

        out_l = s_l * l_gain;
        out_r = s_r * r_gain;

        if (out_l > 32767.0) out_l = 32767.0;
        if (out_l < -32768.0) out_l = -32768.0;
        if (out_r > 32767.0) out_r = 32767.0;
        if (out_r < -32768.0) out_r = -32768.0;

        in_out_pcm[i * 2] = (int16_t)out_l;
        in_out_pcm[i * 2 + 1] = (int16_t)out_r;

        phase += phase_inc;
    }
}

/*
 * Noise gate with hold and hysteresis
 *
 * threshold_db: level below which gate closes
 * hysteresis_db: gap between open and close thresholds (prevents chatter)
 * attack_ms: how fast gate opens when signal rises above threshold
 * hold_ms: minimum time gate stays open after signal drops
 * release_ms: how fast gate closes after hold expires
 */
AUDIODSP_API void audiodsp_gate(int16_t* in_out_pcm, ma_uint64 n_frames, ma_uint32 n_channels, ma_uint32 sample_rate,
                                float threshold_db, float hysteresis_db,
                                float attack_ms, float hold_ms,
                                float release_ms)
{
    ma_uint64 i;
    ma_uint32 ch;
    double open_thresh, close_thresh;
    double attack_coeff, release_coeff;
    double* gain;           // current gain per channel 0.0-1.0
    double* hold_samples;   // remaining hold time per channel
    double sample, level_db, desired_gain;

    if (!in_out_pcm || n_frames == 0 || n_channels == 0 || sample_rate == 0)
        return;
    if (n_channels > 32) n_channels = 32;

    if (hysteresis_db < 0.0f) hysteresis_db = 0.0f;
    if (attack_ms < 0.01f) attack_ms = 0.01f;
    if (hold_ms < 0.0f) hold_ms = 0.0f;
    if (release_ms < 0.01f) release_ms = 0.01f;

    open_thresh = threshold_db + hysteresis_db;
    close_thresh = threshold_db;

    attack_coeff  = exp(-1.0 / ((attack_ms  / 1000.0) * sample_rate));
    release_coeff = exp(-1.0 / ((release_ms / 1000.0) * sample_rate));

    gain = (double*)calloc(n_channels, sizeof(double));
    hold_samples = (double*)calloc(n_channels, sizeof(double));
    if (!gain || !hold_samples) {
        free(gain);
        free(hold_samples);
        return;
    }

    for (i = 0; i < n_frames; i++) {
        for (ch = 0; ch < n_channels; ch++) {
            ma_uint64 idx = i * n_channels + ch;
            sample = (double)in_out_pcm[idx];

            // Level in dBFS
            double s = fabs(sample);
            if (s < 1.0) s = 1.0;
            level_db = 20.0 * log10(s / 32768.0);

            // State machine: open / hold / close
            if (level_db > open_thresh) {
                // Signal above open threshold: open gate
                desired_gain = 1.0;
                hold_samples[ch] = (hold_ms / 1000.0) * sample_rate;
            } else if (level_db > close_thresh && gain[ch] > 0.01) {
                // In hysteresis zone, gate was open: stay open
                desired_gain = 1.0;
                // hold_samples decrements below
            } else {
                // Below close threshold: allow hold to expire, then close
                if (hold_samples[ch] > 0.0) {
                    desired_gain = 1.0;
                    hold_samples[ch] -= 1.0;
                } else {
                    desired_gain = 0.0;
                }
            }

            // Smooth transitions
            if (desired_gain > gain[ch]) {
                gain[ch] = attack_coeff * gain[ch] + (1.0 - attack_coeff) * desired_gain;
            } else {
                gain[ch] = release_coeff * gain[ch] + (1.0 - release_coeff) * desired_gain;
            }

            // Apply
            sample *= gain[ch];
            if (sample > 32767.0) sample = 32767.0;
            if (sample < -32768.0) sample = -32768.0;
            in_out_pcm[idx] = (int16_t)sample;
        }
    }

    free(gain);
    free(hold_samples);
}

/* Brickwall limiter with fast attack/release 
 * Prevents clipping after overdrive/compressor/reverb chains.
 */
AUDIODSP_API void audiodsp_limiter(int16_t* in_out_pcm, ma_uint64 n_frames, ma_uint32 n_channels, 
                                  ma_uint32 sample_rate, float threshold_db, float attack_ms, float release_ms)
{
    ma_uint64 i, ch;
    double attack_coeff, release_coeff;
    double* gain_db = (double*)calloc(n_channels, sizeof(double));
    if (!gain_db) return;

    if (attack_ms < 0.01f) attack_ms = 0.01f;
    if (release_ms < 1.0f) release_ms = 1.0f;

    attack_coeff = exp(-1.0 / ((attack_ms / 1000.0) * sample_rate));
    release_coeff = exp(-1.0 / ((release_ms / 1000.0) * sample_rate));

    for (i = 0; i < n_frames; i++) {
        for (ch = 0; ch < n_channels; ch++) {
            ma_uint64 idx = i * n_channels + ch;
            double sample = (double)in_out_pcm[idx];
            double level = fabs(sample) / 32768.0;
            double level_db = 20.0 * log10(fmax(level, 1e-10));

            double desired = (level_db > threshold_db) ? (threshold_db - level_db) : 0.0;
            if (desired < gain_db[ch])
                gain_db[ch] = attack_coeff * gain_db[ch] + (1.0 - attack_coeff) * desired;
            else
                gain_db[ch] = release_coeff * gain_db[ch] + (1.0 - release_coeff) * desired;

            double gain_lin = pow(10.0, gain_db[ch] / 20.0);
            sample *= gain_lin;
            if (sample > 32767.0) sample = 32767.0;
            if (sample < -32768.0) sample = -32768.0;
            in_out_pcm[idx] = (int16_t)lrint(sample);
        }
    }
    free(gain_db);
}

/* 10-band graphic EQ:
 * 31.25, 62.5, 125, 250, 500, 1k, 2k, 4k, 8k, 16k Hz
 */
AUDIODSP_API void audiodsp_eq(int16_t* in_out_pcm, ma_uint64 n_frames, ma_uint32 n_channels,
                             ma_uint32 sample_rate, const float* gain_db, float q)
{
    static const float bands[10] = {31.25f, 62.5f, 125.0f, 250.0f, 500.0f, 1000.0f, 2000.0f, 4000.0f, 8000.0f, 16000.0f};
    double b0[10], b1[10], b2[10], a1[10], a2[10];
    double* z1 = (double*)calloc(n_channels * 10 * 2, sizeof(double));
    if (!z1) return;
    if (!gain_db) return;

    if (q < 0.1f) q = 0.1f;
    for (int i = 0; i < 10; i++) {
        double omega = 2.0 * M_PI * bands[i] / sample_rate;
        double sin_w = sin(omega), cos_w = cos(omega);
        double alpha = sin_w / (2.0 * q);
        double A = pow(10.0, gain_db[i] / 40.0);
        double b0_ = 1.0 + alpha * A;
        double b1_ = -2.0 * cos_w;
        double b2_ = 1.0 - alpha * A;
        double a0_ = 1.0 + alpha / A;
        b0[i] = b0_/a0_; b1[i] = b1_/a0_; b2[i] = b2_/a0_;
        a1[i] = -2.0*cos_w/a0_; a2[i] = (1.0 - alpha/A)/a0_;
    }

    for (ma_uint64 i = 0; i < n_frames; i++) {
        for (ma_uint32 ch = 0; ch < n_channels; ch++) {
            double x = (double)in_out_pcm[i * n_channels + ch] / 32768.0;
            double y = 0.0;
            for (int b = 0; b < 10; b++) {
                ma_uint64 idx = ch * 20 + b * 2;
                double xn = x;
                y += b0[b] * xn + z1[idx];
                z1[idx] = b1[b] * xn + z1[idx+1];
                z1[idx+1] = b2[b] * xn + a1[b] * y + a2[b] * z1[idx+1];
            }
            if (y > 1.0) y = 1.0;
            if (y < -1.0) y = -1.0;
            in_out_pcm[i * n_channels + ch] = (int16_t)lrint(y * 32768.0);
        }
    }
    free(z1);
}

/* 
 *  Advanced Phase Vocoder (stretch, pitch shift)
 */
#include "phase_vocoder.h"
