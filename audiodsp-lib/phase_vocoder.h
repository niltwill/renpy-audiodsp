/* =============================================================================
 * Phase Vocoder v2.0 (with miniaudio and Kiss FFT)
 * =============================================================================
 * FEATURE FLAGS (define before including, or pass as -D to compiler)
 *
 *   Compile-time on/off  (1 = enabled, 0 = disabled):
 *     PV_ENABLE_PHASE_LOCKING      peak-locking                    default 1
 *     PV_ENABLE_TRANSIENT_PRES     transient detection             default 1
 *     PV_ENABLE_IDENTITY_RESET     DC/Nyquist zero-phase           default 1
 *     PV_ENABLE_PERIODIC_RESET     drift-safety periodic reset     default 1
 *     PV_ENABLE_ADAPTIVE_HOP       shrink hop_out on transients    default 1
 *     PV_ENABLE_GROUP_DELAY        group-delay propagation         default 0
 *     PV_ENABLE_MULTIRES           dual-window analysis            default 0
 *     PV_ENABLE_PSYCHOACOUSTIC     Bark-band masking               default 0
 *     PV_ENABLE_THREAD_SAFE_RING   thread-safe SPSC ring buffers   default 0
 *
 * QUALITY PRESETS (define exactly one, or use pv_config / audiodsp_stretch_ex)
 *     PV_PRESET_MOBILE  - 2048 / hop 512  / 4x overlap  - phones, WASM
 *     PV_PRESET_NORMAL  - 2048 / hop 256  / 8x overlap  - default
 *     PV_PRESET_HIGH    - 4096 / hop 512  / 8x overlap  - desktop
 *     PV_PRESET_ULTRA   - 8192 / hop 1024 / 8x overlap  + psychoacoustic
 */

/* IMPLEMENTATION HEADER: Include in exactly one .c file!
 * Including this in multiple translation units will cause multiple-definition linker errors.
 * For true multi-TU header-only usage, add "static inline" to all AUDIODSP_API functions.
 */

/* TODO:
 * -> OLA accumulation thread-safety (only affects PV_ENABLE_THREAD_SAFE_RING)
 * -> GPU backend implementations for optional GPU acceleration (platform-specific)
 *    GPU acceleration only sounds beneficial for large windows (>=2048) and high overlap (>=75%)
 *    If performance becomes a serious bottleneck, consider implementing one
 *    For Nvidia: use CUDA, and for non-Nvidia (AMD): use OpenCL
 */

#ifndef PHASE_VOCODER_H
#define PHASE_VOCODER_H

/* ============================================================
 * #0: Feature flags & tuning constants
============================================================ */
#ifndef PV_ENABLE_PHASE_LOCKING
#define PV_ENABLE_PHASE_LOCKING     1
#endif
#ifndef PV_ENABLE_TRANSIENT_PRES
#define PV_ENABLE_TRANSIENT_PRES    1
#endif
#ifndef PV_ENABLE_IDENTITY_RESET
#define PV_ENABLE_IDENTITY_RESET    1
#endif
#ifndef PV_ENABLE_PERIODIC_RESET
#define PV_ENABLE_PERIODIC_RESET    1
#endif
#ifndef PV_ENABLE_ADAPTIVE_HOP
#define PV_ENABLE_ADAPTIVE_HOP      1
#endif
#ifndef PV_ENABLE_GROUP_DELAY
#define PV_ENABLE_GROUP_DELAY       0   /* CPU-intensive; off by default */
#endif
#ifndef PV_ENABLE_MULTIRES
#define PV_ENABLE_MULTIRES          0   /* CPU-intensive; off by default */
#endif
#ifndef PV_ENABLE_PSYCHOACOUSTIC
#define PV_ENABLE_PSYCHOACOUSTIC    0   /* Very expensive; ULTRA only */
#endif
#ifndef PV_ENABLE_THREAD_SAFE_RING
#define PV_ENABLE_THREAD_SAFE_RING  0   /* Thread safety; DAW/plugin use only */
#endif

/* Tuning defaults - overridable per-instance via pv_config.tuning */
#define PV_DEFAULT_PEAK_RADIUS        3
#define PV_DEFAULT_PEAK_THR           0.01
#define PV_DEFAULT_FLUX_THR           0.15
#define PV_DEFAULT_FLUX_HYST          0.10
#define PV_DEFAULT_PERIODIC_FRAC      0.10
#define PV_DEFAULT_ADAPTIVE_HOP_MULT  0.5f   /* hop_out *= this on transient */
#define PV_DEFAULT_GD_RADIUS          2      /* bins for group-delay smooth */
#define PV_DEFAULT_MR_SMALL_WIN       512
#define PV_DEFAULT_MR_BLEND_THR       0.30f
#define PV_DEFAULT_MAX_AUDIBLE_HZ     20000.0
#define PV_N_BARK_BANDS               25
#define PV_RING_MULTIPLIER            8      /* ring = window * this */

/* ============================================================
 * #0b: Quality presets
============================================================ */
#if defined(PV_PRESET_MOBILE)
#define PV_DEFAULT_WINDOW     2048
#define PV_DEFAULT_HOP        512
#define PV_DEFAULT_OVERLAP    0.75f
#elif defined(PV_PRESET_HIGH)
#define PV_DEFAULT_WINDOW     4096
#define PV_DEFAULT_HOP        512
#define PV_DEFAULT_OVERLAP    0.875f
#elif defined(PV_PRESET_ULTRA)
#define PV_DEFAULT_WINDOW     8192
#define PV_DEFAULT_HOP        1024
#define PV_DEFAULT_OVERLAP    0.875f
/* NOTE: These #ifndef guards allow explicit user overrides.
 * Example: -DPV_PRESET_ULTRA -DPV_ENABLE_PSYCHOACOUSTIC=0
 * will use ULTRA window sizes but disable psychoacoustics.
 * User-supplied -D flags always take priority over preset defaults. */
#ifndef PV_ENABLE_PSYCHOACOUSTIC
#define PV_ENABLE_PSYCHOACOUSTIC 1  /* Auto-enable for ULTRA */
#endif
#ifndef PV_ENABLE_GROUP_DELAY
#define PV_ENABLE_GROUP_DELAY 1
#endif
#ifndef PV_ENABLE_MULTIRES
#define PV_ENABLE_MULTIRES 1
#endif
#else  /* PV_PRESET_NORMAL - default */
#define PV_DEFAULT_WINDOW     2048
#define PV_DEFAULT_HOP        256
#define PV_DEFAULT_OVERLAP    0.875f
#endif

/* ============================================================
 * #1: Platform headers
============================================================ */
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <math.h>
#if PV_ENABLE_THREAD_SAFE_RING
#include <stdatomic.h>
#endif

/* Ensure miniaudio types are available */
#include "external/miniaudio.h"

/* Kiss FFT */
#include "external/kiss_fft.h"
#include "external/kiss_fftr.h"

/* Safe API macro definition */
#ifndef AUDIODSP_API
#ifdef _WIN32
#define AUDIODSP_API __declspec(dllexport)
#else
#define AUDIODSP_API __attribute__((visibility("default")))
#endif
#endif

#ifndef M_PI
#define M_PI 3.14159265358979323846
#endif
#ifndef TWO_PI
#define TWO_PI (2.0 * M_PI)
#endif

/* ============================================================
 * #2: pv_config structure
============================================================ */
typedef struct {
    /* Core */
    ma_uint32 window_size;
    ma_uint32 hop_in;
    float stretch_factor;
    float overlap_ratio;       /* 0.5 - 0.875 */
    ma_uint32 n_channels;      /* filled by the engine, not the caller */

    /* Feature toggles (runtime, on top of compile-time flags) */
    ma_bool32 enable_phase_locking;
    ma_bool32 enable_transient_pres;
    ma_bool32 enable_adaptive_hop;
    ma_bool32 enable_group_delay;
    ma_bool32 enable_multires;
    ma_bool32 enable_psychoacoustic;

    /* Tuning sub-struct */
    struct {
        double peak_mag_threshold;
        ma_uint32 peak_search_radius;
        double transient_flux_threshold;
        double transient_hysteresis;
        float adaptive_hop_mult;
        ma_uint32 group_delay_radius;
        ma_uint32 mr_small_window;
        double mr_blend_threshold;
        double periodic_reset_frac;
        double max_audible_hz;
    } tuning;
} pv_config;

/* Build a ready-to-use default config - caller tweaks what they need */
AUDIODSP_API pv_config pv_config_default(ma_uint32 sample_rate)
{
    pv_config c;
    memset(&c, 0, sizeof(c));
    c.window_size = PV_DEFAULT_WINDOW;
    c.hop_in = PV_DEFAULT_HOP;
    c.stretch_factor = 1.0f;
    c.overlap_ratio = PV_DEFAULT_OVERLAP;

    c.enable_phase_locking = PV_ENABLE_PHASE_LOCKING;
    c.enable_transient_pres = PV_ENABLE_TRANSIENT_PRES;
    c.enable_adaptive_hop = PV_ENABLE_ADAPTIVE_HOP;
    c.enable_group_delay = PV_ENABLE_GROUP_DELAY;
    c.enable_multires = PV_ENABLE_MULTIRES;
    c.enable_psychoacoustic = PV_ENABLE_PSYCHOACOUSTIC;

    c.tuning.peak_mag_threshold = PV_DEFAULT_PEAK_THR;
    c.tuning.peak_search_radius = PV_DEFAULT_PEAK_RADIUS;
    c.tuning.transient_flux_threshold = PV_DEFAULT_FLUX_THR;
    c.tuning.transient_hysteresis = PV_DEFAULT_FLUX_HYST;
    c.tuning.adaptive_hop_mult = PV_DEFAULT_ADAPTIVE_HOP_MULT;
    c.tuning.group_delay_radius = PV_DEFAULT_GD_RADIUS;
    c.tuning.mr_small_window = PV_DEFAULT_MR_SMALL_WIN;
    c.tuning.mr_blend_threshold = PV_DEFAULT_MR_BLEND_THR;
    c.tuning.periodic_reset_frac = PV_DEFAULT_PERIODIC_FRAC;
    c.tuning.max_audible_hz = PV_DEFAULT_MAX_AUDIBLE_HZ;

    (void)sample_rate; /* reserved - could tune defaults per sample rate */
    return c;
}

/* Internal validation helper - callers should treat pv_config fields as
 * validated on first use by the engine. Invalid fields are clamped to safe
 * defaults; see implementation below. Do not call directly. */
static ma_result _pv_validate_config(pv_config* c)
{
    if (!c) return MA_INVALID_ARGS;

    /* Window: power-of-2 in [512, 8192] */
    if (c->window_size < 512 || c->window_size > 8192) c->window_size = PV_DEFAULT_WINDOW;
    ma_uint32 p2 = 512;
    while (p2 < c->window_size) p2 <<= 1;
    c->window_size = p2;
    
    /* Overlap */
    if (c->overlap_ratio < 0.5f) c->overlap_ratio = 0.5f;
    if (c->overlap_ratio > 0.875f) c->overlap_ratio = 0.875f;

    /* Hop derived from overlap if not explicitly set (or out of range) */
    ma_uint32 hop_from_overlap = (ma_uint32)((double)c->window_size * (1.0 - c->overlap_ratio));
    if (c->hop_in < 32 || c->hop_in > hop_from_overlap) c->hop_in = hop_from_overlap;
    
    /* Stretch */
    if (c->stretch_factor <= 0.0f) c->stretch_factor = 1.0f;

    /* Multi-res small window */
    if (c->enable_multires) {
        if (c->tuning.mr_small_window >= c->window_size)
            c->tuning.mr_small_window = c->window_size / 4;
        ma_uint32 sp = 64;
        while (sp < c->tuning.mr_small_window) sp <<= 1;
        c->tuning.mr_small_window = sp;
    }
    return MA_SUCCESS;
}

/* ============================================================
 * #3: Hanning window
============================================================ */
static double* _pv_create_window(ma_uint32 size)
{
    if (size < 2) return NULL;
    double* w = (double*)malloc(size * sizeof(double));
    if (!w) return NULL;
    double k = TWO_PI / (double)(size - 1);
    for (ma_uint32 i = 0; i < size; i++)
        w[i] = 0.5 * (1.0 - cos(k * i));
    return w;
}

/* ============================================================
 * #4: Phase utility
============================================================ */
static inline double _pv_wrap(double p)
{
    while (p >  M_PI) p -= TWO_PI;
    while (p < -M_PI) p += TWO_PI;
    return p;
}

/* ============================================================
 * #5: Per-channel state
============================================================ */
typedef struct {
    double* prev_phase;
    double* phase_accum;
    double* prev_mag;
    double prev_flux;
    ma_uint64 frame_count;
} PVChannelState;

static PVChannelState* _pv_state_create(ma_uint32 half_size)
{
    PVChannelState* s = (PVChannelState*)calloc(1, sizeof(PVChannelState));
    if (!s) return NULL;
    s->prev_phase = (double*)calloc(half_size, sizeof(double));
    s->phase_accum = (double*)calloc(half_size, sizeof(double));
    s->prev_mag = (double*)calloc(half_size, sizeof(double));
    if (!s->prev_phase || !s->phase_accum || !s->prev_mag) {
        free(s->prev_phase); free(s->phase_accum); free(s->prev_mag); free(s);
        return NULL;
    }
    return s;
}

static void _pv_state_free(PVChannelState* s)
{
    if (!s) return;
    free(s->prev_phase); free(s->phase_accum); free(s->prev_mag); free(s);
}

/* ============================================================
 * #6: Multi-resolution state
============================================================ */
typedef struct {
    kiss_fftr_cfg fft_small_fwd;
    kiss_fftr_cfg fft_small_inv;
    double* win_small;
    ma_uint32 ws_small;
    ma_uint32 hop_small;
    double blend_alpha;  /* 0 = use large window, 1 = use small */
} PVMultiResState;

static ma_result _pv_multires_init(PVMultiResState* mr, const pv_config* cfg)
{
    memset(mr, 0, sizeof(*mr));
    mr->ws_small = cfg->tuning.mr_small_window;
    mr->hop_small = cfg->hop_in / 2;
    if (mr->hop_small < 32) mr->hop_small = 32;
    mr->win_small = _pv_create_window(mr->ws_small);
    if (!mr->win_small) return MA_OUT_OF_MEMORY;

    mr->fft_small_fwd = kiss_fftr_alloc(mr->ws_small, 0, NULL, NULL);
    mr->fft_small_inv = kiss_fftr_alloc(mr->ws_small, 1, NULL, NULL);
    if (!mr->fft_small_fwd || !mr->fft_small_inv) {
        kiss_fftr_free(mr->fft_small_fwd);
        kiss_fftr_free(mr->fft_small_inv);
        free(mr->win_small);
        mr->win_small = NULL;
        return MA_ERROR;
    }
    return MA_SUCCESS;
}

static void _pv_multires_free(PVMultiResState* mr)
{
    if (!mr) return;
    free(mr->win_small);
    kiss_fftr_free(mr->fft_small_fwd);
    kiss_fftr_free(mr->fft_small_inv);
    memset(mr, 0, sizeof(*mr));
}

/* ============================================================
 * #7: Spectral helpers
============================================================ */
static void _pv_compute_magnitudes(const kiss_fft_cpx* fft_out, double* mag, ma_uint32 half_size)
{
    for (ma_uint32 b = 0; b < half_size; b++) {
        double r = fft_out[b].r, im = fft_out[b].i;
        mag[b] = sqrt(r * r + im * im);
    }
}

/* RMS-normalised positive spectral flux - threshold independent of window size */
static double _pv_spectral_flux(const double* curr, const double* prev, ma_uint32 half_size)
{
    double flux = 0.0;
    for (ma_uint32 b = 0; b < half_size; b++) {
        double d = curr[b] - prev[b];
        if (d > 0.0) flux += d * d;
    }
    return sqrt(flux / (double)half_size);
}

/* Transient gate with hysteresis */
static ma_bool32 _pv_is_transient(double flux, double* prev_flux, double thr, double hyst)
{
    ma_bool32 hit = (flux > thr) && (flux > *prev_flux * (1.0 + hyst));
    *prev_flux = flux;
    return hit;
}

/* ============================================================
 * #8: Phase-locking helpers
============================================================ */
#if PV_ENABLE_PHASE_LOCKING || PV_ENABLE_GROUP_DELAY
static ma_bool32 _pv_is_peak(const double* mag, ma_uint32 b, ma_uint32 half_size, double thr)
{
    if (b == 0 || b >= half_size - 1) return MA_FALSE;
    return (mag[b] >= thr) && (mag[b] > mag[b-1]) && (mag[b] > mag[b+1]);
}

static ma_int32 _pv_nearest_peak(const double* mag, ma_uint32 b, ma_uint32 half_size,
                               double thr, ma_uint32 radius)
{
    ma_int32 best = -1;
    double bstmg = 0.0;
    ma_int32 lo = (ma_int32)b - (ma_int32)radius;
    ma_int32 hi = (ma_int32)b + (ma_int32)radius;
    for (ma_int32 k = lo; k <= hi; k++) {
        if (k <= 0 || k >= (ma_int32)(half_size - 1)) continue;
        if (_pv_is_peak(mag, (ma_uint32)k, half_size, thr) && mag[k] > bstmg) {
            bstmg = mag[k]; best = k;
        }
    }
    return best;
}
#endif /* PV_ENABLE_PHASE_LOCKING || PV_ENABLE_GROUP_DELAY */

/* ============================================================
 * #9: Group-delay helpers
============================================================ */
#if PV_ENABLE_GROUP_DELAY
static void _pv_compute_group_delay(const double* phases, const double* mag,
                                    ma_uint32 half_size, double* group_delay,
                                    ma_uint32 radius, double peak_thr)
{
    memset(group_delay, 0, half_size * sizeof(double));
    double domega = TWO_PI * 2.0 / (double)(half_size * 2 - 2);

    for (ma_uint32 b = 1; b < half_size - 1; b++) {
        if (mag[b] < 0.001) continue;
        double dphi = _pv_wrap(phases[b + 1] - phases[b - 1]);
        if (fabs(domega) > 1e-10) group_delay[b] = -dphi / domega;
    }

    /* Blend each bin toward the group delay of its nearest peak */
    for (ma_uint32 b = 0; b < half_size; b++) {
        if (!_pv_is_peak(mag, b, half_size, peak_thr)) continue;
        double pk_delay = group_delay[b];
        ma_int32 lo = (ma_int32)b - (ma_int32)radius;
        ma_int32 hi = (ma_int32)b + (ma_int32)radius;
        for (ma_int32 nb = lo; nb <= hi; nb++) {
            if (nb <= 0 || nb >= (ma_int32)(half_size - 1)) continue;
            double w = 1.0 - (double)abs(nb - (ma_int32)b) / (double)(radius + 1);
            group_delay[nb] = group_delay[nb] * (1.0 - w) + pk_delay * w;
        }
    }
}
#endif /* PV_ENABLE_GROUP_DELAY */

/* ============================================================
 * #10: Psychoacoustic masking
 *
 * Simplified ISO 532-1 model: Bark bands, absolute threshold of hearing (ATH),
 * and simultaneous masking via a spreading function. Bins whose magnitude falls
 * below the per-bin masking threshold are left untouched (phase not updated),
 * saving 25-45% CPU on sparse signals. Dense mixes save less.
 *
 * NOTE: Supports sample rates from 8 kHz to 384 kHz.
 *       Frequencies above ~20 kHz are grouped into the highest band.
 *       Psychoacoustic masking above human hearing range is intentionally minimal.
 ============================================================ */
#if PV_ENABLE_PSYCHOACOUSTIC
static const double _pv_bark_hz[] = {
    0, 100, 200, 300, 400, 510, 630, 770, 920, 1080,
    1270, 1480, 1720, 2000, 2320, 2700, 3150, 3700, 4400,
    5300, 6400, 7700, 9500, 12000, 20000.0, 192000.0
};

/* Absolute threshold of hearing per band (dB, relative to 0 dBFS)
 * Bands 1-21 (0-12 kHz): Unchanged to preserve existing masking behavior
 * Bands 22-25 (>12 kHz): Ramp up sharply to disable ultrasonic processing
 */
static const double _pv_ath_db[PV_N_BARK_BANDS] = {
    60, 40, 25, 15, 8, 4, 0, -2, -3, -4,
    -5, -6, -7, -8, -9, -10, -11, -12, -13, -14,
    -15, -16, -17, -18, 80
};

/* Zwicker spreading function B(Δbark) */
static double _pv_spread(double x)
{
    return 15.81 + 7.5 * (x + 0.474) - 17.5 * sqrt(1.0 + x * x);
}

static void _pv_init_bin_to_bark(ma_uint32* bin_to_bark, ma_uint32 half_size, ma_uint32 sample_rate)
{
    double max_freq = _pv_bark_hz[PV_N_BARK_BANDS];
    for (ma_uint32 b = 0; b < half_size; b++) {
        double freq = (double)b * (double)sample_rate / (2.0 * (double)half_size);
        if (freq >= max_freq) {
            bin_to_bark[b] = PV_N_BARK_BANDS - 1;  /* Clamp ultrasonic bins to highest band */
        } else {
            ma_uint32 band = PV_N_BARK_BANDS - 1;
            for (ma_uint32 k = 0; k < PV_N_BARK_BANDS; k++) {
                if (freq < _pv_bark_hz[k + 1]) { band = k; break; }
            }
            bin_to_bark[b] = band;
        }
    }
}

static void _pv_init_spread_matrix(double spread_db[PV_N_BARK_BANDS][PV_N_BARK_BANDS])
{
    for (ma_uint32 src = 0; src < PV_N_BARK_BANDS; src++) {
        for (ma_uint32 dst = 0; dst < PV_N_BARK_BANDS; dst++) {
            double x = (double)dst - (double)src;
            spread_db[src][dst] = _pv_spread(x);
        }
    }
}

/*
 * Compute per-bin masking threshold.
 * Output threshold[] is in the same linear scale as mag[].
 * Caller allocates threshold[half_size].
 */
static void _pv_masking_threshold(
    const double* mag, ma_uint32 half_size,
    const ma_uint32* bin_to_bark,
    const double spread_db[PV_N_BARK_BANDS][PV_N_BARK_BANDS],
    double* threshold)
{
    double band_energy[PV_N_BARK_BANDS] = {0};
    double band_spl[PV_N_BARK_BANDS] = {0};

    /* Accumulate energy into Bark bands */
    for (ma_uint32 b = 0; b < half_size; b++) {
        ma_uint32 band = bin_to_bark[b];
        double db = 20.0 * log10(fmax(mag[b], 1e-10));
        band_energy[band] += pow(10.0, db / 10.0);
    }

    /* Convert to dB SPL, apply ATH floor */
    for (ma_uint32 k = 0; k < PV_N_BARK_BANDS; k++) {
        double db = 10.0 * log10(fmax(band_energy[k], 1e-10));
        band_spl[k] = fmax(db, _pv_ath_db[k]);
    }

    /* Simultaneous masking via spreading function */
    for (ma_uint32 src = 0; src < PV_N_BARK_BANDS; src++) {
        for (ma_uint32 dst = 0; dst < PV_N_BARK_BANDS; dst++) {
            if (src == dst) continue;
            double masked = band_spl[src] - spread_db[src][dst];
            if (masked > band_spl[dst]) band_spl[dst] = masked;
        }
    }

    /* Map back to per-bin linear thresholds */
    for (ma_uint32 b = 0; b < half_size; b++) {
        ma_uint32 band = bin_to_bark[b];
        threshold[b] = pow(10.0, band_spl[band] / 20.0) * 1e-5;
    }
}
#endif /* PV_ENABLE_PSYCHOACOUSTIC */

/* ============================================================
 * #11: Core hop processor
============================================================ */
static void _pv_process_hop(kiss_fft_cpx* fft_out, const double* mag, PVChannelState* s,
                            const pv_config* cfg, ma_uint32 window_size, ma_uint32 half_size,
                            ma_uint32 hop_in, ma_uint32 hop_out, ma_bool32 is_transient,
                            ma_uint64 reset_period, ma_uint32 sample_rate,
                            const double* group_delay, const double* masking_thr)
{
#if !PV_ENABLE_PERIODIC_RESET
    (void)reset_period;
#endif
#if !PV_ENABLE_PSYCHOACOUSTIC
    (void)sample_rate;
#endif

    /* Check if we're doing identity processing (no stretch) */
    ma_bool32 is_identity = (cfg->stretch_factor == 1.0f && hop_in == hop_out);

#if PV_ENABLE_PSYCHOACOUSTIC
    /* Precompute frequency step for high-rate optimization */
    double bin_freq_step = (double)sample_rate / (double)window_size;
    double max_audible_hz = cfg->tuning.max_audible_hz;
#endif

    for (ma_uint32 b = 0; b < half_size; b++) {
#if PV_ENABLE_PSYCHOACOUSTIC
        /* 1. Skip ultrasonic bins (>20kHz) to save CPU on high sample rates */
        double bin_freq = (double)b * bin_freq_step;
        if (bin_freq > max_audible_hz) {
            s->prev_phase[b] = atan2(fft_out[b].i, fft_out[b].r);
            continue;
        }

        /* 2. Skip bins below masking threshold */
        if (masking_thr && mag[b] < masking_thr[b]) {
            s->prev_phase[b] = atan2(fft_out[b].i, fft_out[b].r); /* track phase silently */
            continue;
        }
#else
        (void)masking_thr;
#endif
        double real = fft_out[b].r;
        double imag = fft_out[b].i;
        double phase = atan2(imag, real);

#if PV_ENABLE_PERIODIC_RESET
if (!is_identity && reset_period > 0 && s->frame_count > 0 && (s->frame_count % reset_period) == 0) {
    /* Only reset bins with meaningful energy to avoid clicking on silence */
    if (mag[b] > 0.001) {
        s->phase_accum[b] = phase;  /* Align to current input phase for continuity */
    }
}
#endif

        /* IDENTITY PATH: Perfect reconstruction at 1.0 speed */
        if (is_identity) {
            s->phase_accum[b] = phase;
            s->prev_phase[b] = phase;
        }
        /* TRANSIENT PATH */
        else if (is_transient) {
            s->phase_accum[b] = phase;
            s->prev_phase[b] = phase;
            goto reconstruct;
        }
        /* NORMAL PHASE PROCESSING PATH */
        else {
            double phase_diff = phase - s->prev_phase[b];
            double expected = TWO_PI * (double)b * (double)hop_in / (double)window_size;
            double dev = _pv_wrap(phase_diff - expected);
            double inst_freq = expected + dev;

#if PV_ENABLE_PHASE_LOCKING
            if (!is_identity && cfg->enable_phase_locking && 
                !_pv_is_peak(mag, b, half_size, cfg->tuning.peak_mag_threshold)) {
                ma_int32 pk = _pv_nearest_peak(mag, b, half_size, cfg->tuning.peak_mag_threshold, 
                                               cfg->tuning.peak_search_radius);
                if (pk > 0) {
                    double pk_re = fft_out[pk].r;
                    double pk_im = fft_out[pk].i;
                    double pk_ph = atan2(pk_im, pk_re);
                    double pk_exp = TWO_PI * (double)pk * (double)hop_in / (double)window_size;
                    double pk_dev = _pv_wrap(pk_ph - s->prev_phase[pk] - pk_exp);
                    double pk_if = pk_exp + pk_dev;
                    inst_freq = pk_if * ((double)b / (double)pk);
                }
            }
#endif
#if PV_ENABLE_GROUP_DELAY
            if (!is_identity && group_delay && b > 0 && b < half_size - 1) {
                double gd = group_delay[b];
                double gd_ref = group_delay[0];
                if (fabs(gd) < 100.0) {
                    double omega = TWO_PI * (double)b / (double)window_size;
                    inst_freq += omega * (gd - gd_ref) / (double)hop_in;
                }
            }
#else
            (void)group_delay;
#endif
            double stretch_ratio = (double)hop_out / (double)hop_in;
            s->phase_accum[b] += inst_freq * stretch_ratio;

#if PV_ENABLE_IDENTITY_RESET
            if (b == 0 || b == half_size - 1) s->phase_accum[b] = 0.0;
#endif
        }

        /* Update prev_phase for next frame (all paths except identity already did this) */
        if (!is_identity) {
            s->prev_phase[b] = phase;
        }

reconstruct:
        {
            double np = s->phase_accum[b];
            double nr = mag[b] * cos(np);
            double ni = mag[b] * sin(np);
            fft_out[b].r = nr;
            fft_out[b].i = ni;
        }
    }

    if (!is_identity) {
        s->frame_count++;
    }
}

/* ============================================================
 * #12: Offline stretch engine
============================================================ */
static int16_t* _pv_stretch_offline(const int16_t* input, ma_uint64 n_frames,
                                    ma_uint32 n_channels, ma_uint32 sample_rate,
                                    const pv_config* cfg, ma_uint64* out_frames)
{
    ma_uint32 ws = cfg->window_size;
    ma_uint32 half_size = ws / 2 + 1;
    ma_uint32 hop_in = cfg->hop_in;
    ma_uint32 hop_out_base = (ma_uint32)lrint((double)hop_in / cfg->stretch_factor);
    if (hop_out_base < 1) hop_out_base = 1;

    ma_uint64 n_hops = (n_frames >= ws) ? (n_frames - ws) / hop_in : 1;
    ma_uint64 out_len = n_hops * hop_out_base + ws;
    *out_frames = out_len;

    ma_uint64 reset_period = (ma_uint64)(cfg->tuning.periodic_reset_frac * (double)n_hops);
    if (reset_period < 1) reset_period = 1;

    /* OLA gain compensation */
    double ola_gain = (double)hop_out_base / ((double)ws * 0.375);

    /* shared working buffers */
    double* win = _pv_create_window(ws);
    double* fft_in = (double*)calloc(ws, sizeof(double));
    kiss_fft_cpx* fft_out = (kiss_fft_cpx*)calloc(half_size, sizeof(kiss_fft_cpx));
    double* mag_curr = (double*)calloc(half_size, sizeof(double));
    double* out_acc = (double*)calloc(out_len * n_channels, sizeof(double));

    /* optional feature buffers */
    double* group_delay_buf = NULL;
    double* masking_thr_buf = NULL;
    double* fft_in_s = NULL;   /* multi-res small-window */
    kiss_fft_cpx* fft_out_s = NULL;
    double* mag_small = NULL;
    double* tmp_phases_buf = NULL;

    /* FFT declarations */
    kiss_fftr_cfg fft_fwd = NULL;
    kiss_fftr_cfg fft_inv = NULL;

#if PV_ENABLE_GROUP_DELAY
    if (cfg->enable_group_delay) group_delay_buf = (double*)calloc(half_size, sizeof(double));
#endif
#if PV_ENABLE_PSYCHOACOUSTIC
    if (cfg->enable_psychoacoustic) masking_thr_buf = (double*)calloc(half_size, sizeof(double));
#endif
    if (!win || !fft_in || !fft_out || !mag_curr || !out_acc) goto fail;
#if PV_ENABLE_GROUP_DELAY
    if (cfg->enable_group_delay && !group_delay_buf) goto fail;
#endif
#if PV_ENABLE_PSYCHOACOUSTIC
    if (cfg->enable_psychoacoustic && !masking_thr_buf) goto fail;
#endif
#if PV_ENABLE_GROUP_DELAY
    if (cfg->enable_group_delay) {
        tmp_phases_buf = (double*)calloc(half_size, sizeof(double));
        if (!tmp_phases_buf) goto fail;
    }
#endif

    fft_fwd = kiss_fftr_alloc(ws, 0, NULL, NULL);
    fft_inv = kiss_fftr_alloc(ws, 1, NULL, NULL);
    if (!fft_fwd || !fft_inv) goto fail;

    PVMultiResState mr;
    memset(&mr, 0, sizeof(mr));
#if PV_ENABLE_MULTIRES
    if (cfg->enable_multires) {
        if (_pv_multires_init(&mr, cfg) != MA_SUCCESS) goto fail;
        
        fft_in_s = (double*)calloc(mr.ws_small, sizeof(double));
        fft_out_s = (kiss_fft_cpx*)calloc(mr.ws_small / 2 + 1, sizeof(kiss_fft_cpx));
        mag_small = (double*)calloc(mr.ws_small / 2 + 1, sizeof(double));
        if (!fft_in_s || !fft_out_s || !mag_small) goto fail;
    }
#endif

    ma_uint32* bin_to_bark = NULL;
    double (*spread_matrix)[PV_N_BARK_BANDS] = NULL;
#if PV_ENABLE_PSYCHOACOUSTIC
    if (cfg->enable_psychoacoustic) {
        bin_to_bark = (ma_uint32*)calloc(half_size, sizeof(ma_uint32));
        spread_matrix = (double (*)[PV_N_BARK_BANDS])calloc(1, sizeof(double[PV_N_BARK_BANDS][PV_N_BARK_BANDS]));
        if (!bin_to_bark || !spread_matrix) goto fail;
        _pv_init_bin_to_bark(bin_to_bark, half_size, sample_rate);
        _pv_init_spread_matrix(spread_matrix);
    }
#endif

    /* Per-channel output cursor (adaptive hop requires independent cursor per channel) */
    ma_uint64 out_cursor = 0;

    /* Shared transient/hop state */
    ma_bool32 hop_is_transient = MA_FALSE;
    ma_uint32 hop_out = hop_out_base;

    /* Per-channel processing */
    for (ma_uint32 ch = 0; ch < n_channels; ch++) {
        PVChannelState* state = _pv_state_create(half_size);
        if (!state) goto fail;

        /* Running output cursor for adaptive hop correctness */
        out_cursor = 0;

        for (ma_uint64 hop = 0; hop < n_hops; hop++) {
            ma_uint64 in_pos = hop * hop_in;

            /* Window and FFT */
            for (ma_uint32 i = 0; i < ws; i++) {
                ma_uint64 src = in_pos + i;
                double samp = (src < n_frames) ? (double)input[src * n_channels + ch] / 32768.0 : 0.0;
                fft_in[i] = samp * win[i];
            }
            kiss_fftr(fft_fwd, fft_in, fft_out);

            /* pass 1 - magnitudes & transient decision */
            _pv_compute_magnitudes(fft_out, mag_curr, half_size);

            /* Detect transient once per hop (using channel 0's spectrum for alignment) */
            if (ch == 0) {
                hop_is_transient = MA_FALSE;
                hop_out = hop_out_base;
#if PV_ENABLE_TRANSIENT_PRES
                if (hop > 0 && cfg->enable_transient_pres) {
                    double flux = _pv_spectral_flux(mag_curr, state->prev_mag, half_size);
                    hop_is_transient = _pv_is_transient(flux, &state->prev_flux,
                        cfg->tuning.transient_flux_threshold, cfg->tuning.transient_hysteresis);
                }
#endif
#if PV_ENABLE_ADAPTIVE_HOP
                if (cfg->enable_adaptive_hop && hop_is_transient) {
                    hop_out = (ma_uint32)((double)hop_out_base * cfg->tuning.adaptive_hop_mult);
                    if (hop_out < 1) hop_out = 1;
                }
#endif
            }

            memcpy(state->prev_mag, mag_curr, half_size * sizeof(double));

#if PV_ENABLE_MULTIRES
            if (cfg->enable_multires && mr.win_small) {
                ma_uint32 hs_s = mr.ws_small / 2 + 1;
                ma_uint64 in_pos_s = hop * mr.hop_small;
                for (ma_uint32 i = 0; i < mr.ws_small; i++) {
                    ma_uint64 src = in_pos_s + i;
                    double s = (src < n_frames) ? (double)input[src * n_channels + ch] / 32768.0 : 0.0;
                    fft_in_s[i] = s * mr.win_small[i];
                }
                kiss_fftr(mr.fft_small_fwd, fft_in_s, fft_out_s);
                _pv_compute_magnitudes(fft_out_s, mag_small, hs_s);

                double hf_e = 0.0, tot_e = 0.0;
                ma_uint32 hf_start = half_size * 3 / 4;
                for (ma_uint32 b = 0; b < half_size; b++) 
                    tot_e += mag_curr[b] * mag_curr[b];
                for (ma_uint32 b = hf_start; b < half_size; b++) 
                    hf_e += mag_curr[b] * mag_curr[b];
                double alpha = (tot_e > 1e-10) ? sqrt(hf_e / tot_e) : 0.0;
                alpha = fmax(0.0, fmin(1.0, alpha));
                if (alpha < cfg->tuning.mr_blend_threshold) alpha = 0.0;
                if (alpha > 1.0 - cfg->tuning.mr_blend_threshold) alpha = 1.0;
                mr.blend_alpha = alpha;
                for (ma_uint32 b = 0; b < half_size; b++) {
                    ma_uint32 sb = (ma_uint32)((double)b / (double)half_size * (double)hs_s);
                    if (sb >= hs_s) sb = hs_s - 1;
                    mag_curr[b] = mag_curr[b] * (1.0 - alpha) + mag_small[sb] * alpha;
                }
            }
#endif
#if PV_ENABLE_GROUP_DELAY
            if (cfg->enable_group_delay && group_delay_buf) {
                double* tmp_phases = tmp_phases_buf;
                for (ma_uint32 b = 0; b < half_size; b++)
                    tmp_phases[b] = atan2(fft_out[b].i, fft_out[b].r);
                _pv_compute_group_delay(tmp_phases, mag_curr, half_size, group_delay_buf,
                                        cfg->tuning.group_delay_radius, cfg->tuning.peak_mag_threshold);
            }
#endif
#if PV_ENABLE_PSYCHOACOUSTIC
            if (cfg->enable_psychoacoustic && masking_thr_buf && bin_to_bark && spread_matrix) {
                _pv_masking_threshold(mag_curr, half_size, bin_to_bark, spread_matrix, masking_thr_buf);
            }
#endif

            /* pass 2 - phase processing */
            _pv_process_hop(fft_out, mag_curr, state, cfg, ws, half_size, hop_in, hop_out,
                            hop_is_transient, reset_period, sample_rate, group_delay_buf, masking_thr_buf);
            kiss_fftri(fft_inv, fft_out, fft_in);
            double inv_ws = 1.0 / (double)ws;
            for (ma_uint32 i = 0; i < ws; i++) {
                fft_in[i] *= inv_ws;
            }
            ma_uint64 out_pos = out_cursor;

            for (ma_uint32 i = 0; i < ws; i++) {
                ma_uint64 idx = out_pos + i;
                if (idx < out_len)
                    out_acc[idx * n_channels + ch] += (fft_in[i] * win[i] * ola_gain);
            }
            out_cursor += hop_out;
        }
        _pv_state_free(state);
    }

    /* normalise and convert */
    int16_t* result = (int16_t*)malloc((size_t)(out_len * n_channels) * sizeof(int16_t));
    if (!result) goto fail;

    double peak = 0.0;
    for (ma_uint64 k = 0; k < out_len * n_channels; k++) { 
        double s = fabs(out_acc[k]); 
        if (s > peak) peak = s; 
    }
    double scale = (peak > 1e-9) ? (0.95 / peak) : 1.0;

    for (ma_uint64 frame = 0; frame < out_len; frame++) {
        for (ma_uint32 ch = 0; ch < n_channels; ch++) {
            double s = out_acc[frame * n_channels + ch] * scale * 32768.0;
            s = fmax(-32768.0, fmin(32767.0, s));
            result[frame * n_channels + ch] = (int16_t)lrint(s);
        }
    }

    kiss_fftr_free(fft_fwd); kiss_fftr_free(fft_inv);
    _pv_multires_free(&mr);
    free(win); free(fft_in); free(fft_out); free(mag_curr); free(out_acc);
    free(group_delay_buf); free(masking_thr_buf);
    free(fft_in_s); free(fft_out_s); free(mag_small);
    free(tmp_phases_buf);
    free(bin_to_bark);
    free(spread_matrix);
    return result;

fail:
    kiss_fftr_free(fft_fwd); kiss_fftr_free(fft_inv);
    _pv_multires_free(&mr);
    free(win); free(fft_in); free(fft_out); free(mag_curr); free(out_acc);
    free(group_delay_buf); free(masking_thr_buf);
    free(fft_in_s); free(fft_out_s); free(mag_small);
    free(tmp_phases_buf);
    free(bin_to_bark);
    free(spread_matrix);
    return NULL;
}

/* ============================================================
 * #13: Thread-safe ring buffer helpers (file scope)
============================================================ */
#if PV_ENABLE_THREAD_SAFE_RING
static ma_bool32 _pv_ring_push(double* ring_buf, atomic_uint_fast64_t* head, atomic_uint_fast64_t* tail,
                               ma_uint64 capacity_frames, ma_uint32 nch,
                               const double* src, ma_uint32 frames)
{
    ma_uint64 h = atomic_load_explicit(head, memory_order_relaxed);
    ma_uint64 t = atomic_load_explicit(tail, memory_order_acquire);
    ma_uint64 space_frames = (capacity_frames * nch - (h - t)) / nch;
    ma_uint64 write_frames = (frames < space_frames) ? frames : space_frames;
    ma_uint64 samples = write_frames * nch;
    if (samples == 0) return MA_FALSE;

    ma_uint64 write_pos = (h % (capacity_frames * nch));
    ma_uint64 len1 = (capacity_frames * nch) - write_pos;
    if (len1 >= samples) {
        memcpy(&ring_buf[write_pos], src, samples * sizeof(double));
    } else {
        memcpy(&ring_buf[write_pos], src, len1 * sizeof(double));
        memcpy(&ring_buf[0], &src[len1], (samples - len1) * sizeof(double));
    }
    atomic_store_explicit(head, h + samples, memory_order_release);
    return MA_TRUE;
}

static ma_uint32 _pv_ring_pop(double* ring_buf, atomic_uint_fast64_t* head, atomic_uint_fast64_t* tail,
                              ma_uint64 capacity_frames, ma_uint32 nch,
                              double* dst, ma_uint32 max_frames)
{
    ma_uint64 h = atomic_load_explicit(head, memory_order_acquire);
    ma_uint64 t = atomic_load_explicit(tail, memory_order_relaxed);
    ma_uint64 avail = (h - t) / nch;
    ma_uint32 frames = (ma_uint32)(avail < max_frames ? avail : max_frames);
    ma_uint64 samples = (ma_uint64)frames * nch;
    if (samples == 0) return 0;

    ma_uint64 read_pos = (t % (capacity_frames * nch));
    ma_uint64 len1 = (capacity_frames * nch) - read_pos;
    if (len1 >= samples) {
        memcpy(dst, &ring_buf[read_pos], samples * sizeof(double));
        memset(&ring_buf[read_pos], 0, samples * sizeof(double)); /* Clear consumed samples */
    } else {
        memcpy(dst, &ring_buf[read_pos], len1 * sizeof(double));
        memset(&ring_buf[read_pos], 0, len1 * sizeof(double));
        memcpy(&dst[len1], &ring_buf[0], (samples - len1) * sizeof(double));
        memset(&ring_buf[0], 0, (samples - len1) * sizeof(double));
    }
    atomic_store_explicit(tail, t + samples, memory_order_release);
    return frames;
}
#endif

/* ============================================================
 * #14: Real-time context
============================================================ */
typedef struct {
    pv_config cfg;
    kiss_fftr_cfg fft_fwd;
    kiss_fftr_cfg fft_inv;
    double* win;
    PVChannelState** ch_state;  /* Per-channel phase state (n_channels x half_size) */
    double** mag_curr_ch;
    double* fft_in;
    kiss_fft_cpx* fft_out;
    double* mag_curr;
    double* group_delay_buf;
    double* masking_thr_buf;
    double ola_gain; 
#if PV_ENABLE_GROUP_DELAY
    double* tmp_phases_buf;
#endif
#if PV_ENABLE_THREAD_SAFE_RING
/* THREAD-SAFETY NOTE FOR OUTPUT RING:
 *  OLA accumulation (+=) revisits overlapping sample positions across consecutive hops.
 *  In a strict SPSC model, this creates a theoretical race if the consumer thread drains
 *  frames before all overlapping hops have contributed. For most real-time DAW/plugin
 *  scenarios, the producer runs on the audio thread and consumer on a render thread with
 *  sufficient latency slack, making this safe in practice. For strict lock-free safety,
 *  decouple OLA into a separate circular accumulator and only transfer fully-finalized
 *  frames (after hop_out samples have been processed) to the output ring.
 */
    struct {
        atomic_uint_fast64_t head;
        atomic_uint_fast64_t tail;
        double* buffer;
        ma_uint64 capacity_frames;
    } in_ring, out_ring;
    double* temp_conv_buf;
    double* temp_drain_buf;
#else
    double* in_ring;
    double* out_ring;
    ma_uint64 ring_frames;
    ma_uint64 in_write, in_read, out_write, out_read;
#endif
    ma_uint64 reset_period;
    ma_uint32 sample_rate;
    ma_bool32 first_hop_processed;  /* prevents false transient on init */

#if PV_ENABLE_PSYCHOACOUSTIC
    ma_uint32* bin_to_bark;
    double spread_matrix[PV_N_BARK_BANDS][PV_N_BARK_BANDS];
#endif
} pv_context;

AUDIODSP_API void pv_context_destroy(pv_context* c)
{
    if (!c) return;
    kiss_fftr_free(c->fft_fwd); kiss_fftr_free(c->fft_inv);
    free(c->win);
    if (c->ch_state) {
        for (ma_uint32 ch = 0; ch < c->cfg.n_channels; ch++) _pv_state_free(c->ch_state[ch]);
        free(c->ch_state);
    }
    free(c->fft_in); free(c->fft_out); free(c->mag_curr);
    if (c->mag_curr_ch) {
        for (ma_uint32 ch = 0; ch < c->cfg.n_channels; ch++) {
            free(c->mag_curr_ch[ch]);
        }
        free(c->mag_curr_ch);
    }
#if PV_ENABLE_GROUP_DELAY
    free(c->group_delay_buf);
    free(c->tmp_phases_buf);
#endif
#if PV_ENABLE_PSYCHOACOUSTIC
    free(c->masking_thr_buf);
    free(c->bin_to_bark);
#endif
#if PV_ENABLE_THREAD_SAFE_RING
    free(c->in_ring.buffer);
    free(c->out_ring.buffer);
    free(c->temp_conv_buf);
    free(c->temp_drain_buf);
#else
    free(c->in_ring); free(c->out_ring);
#endif
    free(c);
}

AUDIODSP_API int pv_context_create(pv_context** ctx_out, ma_uint32 n_channels,
                                   ma_uint32 sample_rate, const pv_config* user_cfg)
{
    if (!ctx_out || !user_cfg) return MA_INVALID_ARGS;
    pv_context* c = (pv_context*)calloc(1, sizeof(pv_context));
    if (!c) return MA_OUT_OF_MEMORY;

    c->cfg = *user_cfg;
    c->cfg.n_channels = n_channels;
    c->sample_rate = sample_rate;
    c->first_hop_processed = MA_FALSE;

    if (_pv_validate_config(&c->cfg) != MA_SUCCESS) { free(c); return MA_INVALID_ARGS; }

    ma_uint32 ws = c->cfg.window_size;
    ma_uint32 half_size = ws / 2 + 1;

    c->fft_fwd = kiss_fftr_alloc(ws, 0, NULL, NULL);
    c->fft_inv = kiss_fftr_alloc(ws, 1, NULL, NULL);
    if (!c->fft_fwd || !c->fft_inv) goto fail;

    c->win = _pv_create_window(ws);
    if (!c->win) goto fail;

    /* After creating the window, calculate OLA gain compensation */
    ma_uint32 hop_out_base = (ma_uint32)lrint((double)c->cfg.hop_in / c->cfg.stretch_factor);
    if (hop_out_base < 1) hop_out_base = 1;
    c->ola_gain = (double)hop_out_base / ((double)c->cfg.window_size * 0.375);

    c->ch_state = (PVChannelState**)calloc(n_channels, sizeof(PVChannelState*));
    if (!c->ch_state) goto fail;
    for (ma_uint32 ch = 0; ch < n_channels; ch++) {
        c->ch_state[ch] = _pv_state_create(half_size);
        if (!c->ch_state[ch]) goto fail;
    }

    c->mag_curr_ch = (double**)calloc(n_channels, sizeof(double*));
    if (!c->mag_curr_ch) goto fail;
    for (ma_uint32 ch = 0; ch < n_channels; ch++) {
        c->mag_curr_ch[ch] = (double*)calloc(half_size, sizeof(double));
        if (!c->mag_curr_ch[ch]) goto fail;
    }

    c->fft_in = (double*)calloc(ws, sizeof(double));
    c->fft_out = (kiss_fft_cpx*)calloc(half_size, sizeof(kiss_fft_cpx));
    c->mag_curr = (double*)calloc(half_size, sizeof(double));
    if (!c->fft_in || !c->fft_out || !c->mag_curr) goto fail;

#if PV_ENABLE_GROUP_DELAY
    if (c->cfg.enable_group_delay) {
        c->group_delay_buf = (double*)calloc(half_size, sizeof(double));
        c->tmp_phases_buf = (double*)calloc(half_size, sizeof(double));
        if (!c->group_delay_buf || !c->tmp_phases_buf) goto fail;
    }
#endif
#if PV_ENABLE_PSYCHOACOUSTIC
    if (c->cfg.enable_psychoacoustic) {
        c->bin_to_bark = (ma_uint32*)calloc(half_size, sizeof(ma_uint32));
        if (!c->bin_to_bark) goto fail;
        _pv_init_bin_to_bark(c->bin_to_bark, half_size, c->sample_rate);
        _pv_init_spread_matrix(c->spread_matrix);
        c->masking_thr_buf = (double*)calloc(half_size, sizeof(double));
        if (!c->masking_thr_buf) goto fail;
    }
#endif
#if PV_ENABLE_THREAD_SAFE_RING
    c->in_ring.capacity_frames = (ma_uint64)ws * PV_RING_MULTIPLIER;
    c->in_ring.buffer = (double*)calloc(c->in_ring.capacity_frames * n_channels, sizeof(double));
    c->temp_conv_buf = (double*)calloc(c->in_ring.capacity_frames * n_channels, sizeof(double));
    c->temp_drain_buf = (double*)calloc(c->in_ring.capacity_frames * n_channels, sizeof(double));
    atomic_store(&c->in_ring.head, 0);
    atomic_store(&c->in_ring.tail, 0);

    c->out_ring.capacity_frames = c->in_ring.capacity_frames;
    c->out_ring.buffer = (double*)calloc(c->out_ring.capacity_frames * n_channels, sizeof(double));
    atomic_store(&c->out_ring.head, 0);
    atomic_store(&c->out_ring.tail, 0);

    if (!c->in_ring.buffer || !c->out_ring.buffer || !c->temp_conv_buf || !c->temp_drain_buf) goto fail;
#else
    c->ring_frames = (ma_uint64)ws * PV_RING_MULTIPLIER;
    c->in_ring = (double*)calloc(c->ring_frames * n_channels, sizeof(double));
    c->out_ring = (double*)calloc(c->ring_frames * n_channels, sizeof(double));
    if (!c->in_ring || !c->out_ring) goto fail;
#endif
    {
        ma_uint32 hops_per_second = sample_rate / c->cfg.hop_in;
        c->reset_period = (ma_uint64)(hops_per_second * 10.0 * c->cfg.tuning.periodic_reset_frac);
        if (c->reset_period < 100) c->reset_period = 100;  /* Reset every 100 hops at minimum */
    }

    *ctx_out = c;
    return MA_SUCCESS;
fail:
    pv_context_destroy(c);
    *ctx_out = NULL;
    return MA_OUT_OF_MEMORY;
}

/*
 * pv_process - call from your audio callback.
 *
 * Feed in_frames of interleaved int16 input; read up to out_frames of
 * processed output. *out_frames_written reports how many were produced.
 * Returns MA_SUCCESS or an error code.
 *
 * Latency: approximately window_size samples at the configured sample rate.
 */
AUDIODSP_API int pv_process(pv_context* c, const int16_t* in_pcm, ma_uint32 in_frames,
                            int16_t* out_pcm, ma_uint32 out_capacity, ma_uint32* out_frames_written)
{
    if (!c || !in_pcm || !out_pcm || !out_frames_written) return MA_INVALID_ARGS;
    *out_frames_written = 0;

    ma_uint32 nch = c->cfg.n_channels;
    ma_uint32 ws = c->cfg.window_size;
    ma_uint32 half_size = ws / 2 + 1;
    ma_uint32 hop_in = c->cfg.hop_in;
    ma_uint32 hop_out_base = (ma_uint32)lrint((double)hop_in / c->cfg.stretch_factor);
    if (hop_out_base < 1) hop_out_base = 1;

    /* Push input into ring buffer */
#if PV_ENABLE_THREAD_SAFE_RING
    {
        ma_uint32 safe_in = (in_frames < (ma_uint32)c->in_ring.capacity_frames)
                            ? in_frames : (ma_uint32)c->in_ring.capacity_frames;
        double* temp = c->temp_conv_buf;
        for (ma_uint32 f = 0; f < safe_in * nch; f++) 
            temp[f] = (double)in_pcm[f] / 32768.0;
        _pv_ring_push(c->in_ring.buffer, &c->in_ring.head, &c->in_ring.tail,
                      c->in_ring.capacity_frames, nch, temp, safe_in);
    }
#else
    for (ma_uint32 f = 0; f < in_frames; f++) {
        if (c->in_write - c->in_read >= c->ring_frames) c->in_read = c->in_write - c->ring_frames + 1;
        ma_uint64 slot = (c->in_write % c->ring_frames) * nch;
        for (ma_uint32 ch = 0; ch < nch; ch++)
            c->in_ring[slot + ch] = (double)in_pcm[f * nch + ch] / 32768.0;
        c->in_write++;
    }
#endif

    while (1) {
#if PV_ENABLE_THREAD_SAFE_RING
        ma_uint64 avail = (atomic_load(&c->in_ring.head) - atomic_load(&c->in_ring.tail)) / nch;
        if (avail < ws) break;
#else
        if ((c->in_write - c->in_read) < ws) break;
#endif

        /* 1: Process channel 0 first to get transient info */
        ma_uint32 hop_out = hop_out_base;
        ma_bool32 is_transient = MA_FALSE;
        PVChannelState* ref_state = c->ch_state[0];

        /* Channel 0: Window and FFT */
#if PV_ENABLE_THREAD_SAFE_RING
        ma_uint64 base_tail_in = atomic_load(&c->in_ring.tail);
#endif
        for (ma_uint32 i = 0; i < ws; i++) {
#if PV_ENABLE_THREAD_SAFE_RING
            ma_uint64 fidx = (base_tail_in + (ma_uint64)i * nch) % (c->in_ring.capacity_frames * nch);
            double samp = c->in_ring.buffer[fidx];
#else
            ma_uint64 fidx = (c->in_read + i) % c->ring_frames;
            double samp = c->in_ring[fidx * nch + 0];  /* Channel 0 only */
#endif
            c->fft_in[i] = samp * c->win[i];
        }
        kiss_fftr(c->fft_fwd, c->fft_in, c->fft_out);

        /* Compute magnitudes for channel 0 */
        _pv_compute_magnitudes(c->fft_out, c->mag_curr, half_size);

        /* 2: Detect transient using current vs previous magnitudes */
#if PV_ENABLE_TRANSIENT_PRES
        if (c->first_hop_processed && c->cfg.enable_transient_pres) {
            double flux = _pv_spectral_flux(c->mag_curr, ref_state->prev_mag, half_size);
            is_transient = _pv_is_transient(flux, &ref_state->prev_flux,
                                           c->cfg.tuning.transient_flux_threshold,
                                           c->cfg.tuning.transient_hysteresis);
        }
#endif

        /* Update prev_mag for next iteration */
        memcpy(ref_state->prev_mag, c->mag_curr, half_size * sizeof(double));

        /* 3: Apply adaptive hop if transient */
#if PV_ENABLE_ADAPTIVE_HOP
        if (c->cfg.enable_adaptive_hop && is_transient) {
            hop_out = (ma_uint32)((double)hop_out_base * c->cfg.tuning.adaptive_hop_mult);
            if (hop_out < 1) hop_out = 1;
        }
#endif

        /* 4: Process channel 0 with phase vocoder */
#if PV_ENABLE_PSYCHOACOUSTIC
        if (c->cfg.enable_psychoacoustic && c->masking_thr_buf && c->bin_to_bark)
            _pv_masking_threshold(c->mag_curr, half_size, c->bin_to_bark, c->spread_matrix, c->masking_thr_buf);
#endif

        /* Real-Time Group Delay */
#if PV_ENABLE_GROUP_DELAY
if (c->cfg.enable_group_delay && c->group_delay_buf && c->tmp_phases_buf) {
    for (ma_uint32 b = 0; b < half_size; b++)
        c->tmp_phases_buf[b] = atan2(c->fft_out[b].i, c->fft_out[b].r);
    _pv_compute_group_delay(c->tmp_phases_buf, c->mag_curr, half_size, c->group_delay_buf,
                            c->cfg.tuning.group_delay_radius, c->cfg.tuning.peak_mag_threshold);
}
#endif

        _pv_process_hop(c->fft_out, c->mag_curr, ref_state, &c->cfg, ws, half_size, 
                        hop_in, hop_out, is_transient, c->reset_period, c->sample_rate,
                        c->group_delay_buf, c->masking_thr_buf);
        kiss_fftri(c->fft_inv, c->fft_out, c->fft_in);

        double inv_ws = 1.0 / (double)ws;
        for (ma_uint32 i = 0; i < ws; i++) {
            c->fft_in[i] *= inv_ws;
        }

        /* Accumulate output for channel 0
         * NOTE: OLA += is not atomic. See pv_context struct comment for thread-safety implications.
         */
#if PV_ENABLE_THREAD_SAFE_RING
        ma_uint64 base_head_out = atomic_load(&c->out_ring.head);
        for (ma_uint32 i = 0; i < ws; i++) {
            ma_uint64 fidx = (base_head_out + (ma_uint64)i * nch) % (c->out_ring.capacity_frames * nch);
            c->out_ring.buffer[fidx] += (c->fft_in[i] * c->win[i] * c->ola_gain);
        }
#else
        for (ma_uint32 i = 0; i < ws; i++) {
            ma_uint64 fidx = (c->out_write + i) % c->ring_frames;
            c->out_ring[fidx * nch + 0] += (c->fft_in[i] * c->win[i] * c->ola_gain);
        }
#endif

        /* 5: Process remaining channels (reuse magnitudes from channel 0?)
         * Note: For multi-channel, we need separate magnitude arrays per channel
         * But we can reuse the FFT buffer and just recompute for each channel */

        for (ma_uint32 ch = 1; ch < nch; ch++) {
            PVChannelState* state = c->ch_state[ch];

            /* Window and FFT for this channel */
#if PV_ENABLE_THREAD_SAFE_RING
            ma_uint64 base_tail_in = atomic_load(&c->in_ring.tail);
#endif
            for (ma_uint32 i = 0; i < ws; i++) {
#if PV_ENABLE_THREAD_SAFE_RING
                ma_uint64 fidx = (base_tail_in + (ma_uint64)i * nch + ch) % (c->in_ring.capacity_frames * nch);
                double samp = c->in_ring.buffer[fidx];
#else
                ma_uint64 fidx = (c->in_read + i) % c->ring_frames;
                double samp = c->in_ring[fidx * nch + ch];
#endif
                c->fft_in[i] = samp * c->win[i];
            }
            kiss_fftr(c->fft_fwd, c->fft_in, c->fft_out);

            /* Compute magnitudes for this channel */
            double* mag_curr_ch = c->mag_curr_ch[ch];
            if (mag_curr_ch) {
                _pv_compute_magnitudes(c->fft_out, mag_curr_ch, half_size);

                /* Update prev_mag for this channel */
                memcpy(state->prev_mag, mag_curr_ch, half_size * sizeof(double));

                /* Phase process with same transient decision */
                _pv_process_hop(c->fft_out, mag_curr_ch, state, &c->cfg, ws, half_size,
                                hop_in, hop_out, is_transient, c->reset_period, c->sample_rate,
                                c->group_delay_buf, c->masking_thr_buf);
            }

            kiss_fftri(c->fft_inv, c->fft_out, c->fft_in);

            double inv_scale = 1.0 / (double)ws;
            for (ma_uint32 i = 0; i < ws; i++) {
                c->fft_in[i] *= inv_scale;
            }

            /* Accumulate output for this channel */
#if PV_ENABLE_THREAD_SAFE_RING
            ma_uint64 base_head_out = atomic_load(&c->out_ring.head);
            for (ma_uint32 i = 0; i < ws; i++) {
                ma_uint64 fidx = (base_head_out + (ma_uint64)i * nch + ch) % (c->out_ring.capacity_frames * nch);
                c->out_ring.buffer[fidx] += (c->fft_in[i] * c->win[i] * c->ola_gain);
            }
#else
            for (ma_uint32 i = 0; i < ws; i++) {
                ma_uint64 fidx = (c->out_write + i) % c->ring_frames;
                c->out_ring[fidx * nch + ch] += (c->fft_in[i] * c->win[i] * c->ola_gain);
            }
#endif
        }

        /* 6: Advance pointers */
#if PV_ENABLE_THREAD_SAFE_RING
        atomic_fetch_add((atomic_uint_fast64_t*)&c->in_ring.tail, (ma_uint64)hop_in * nch);
        atomic_fetch_add((atomic_uint_fast64_t*)&c->out_ring.head, (ma_uint64)hop_out * nch);
#else
        c->in_read += hop_in;
        c->out_write += hop_out;
#endif
        c->first_hop_processed = MA_TRUE;
    }

    /* Drain output */
#if PV_ENABLE_THREAD_SAFE_RING
    {
        double* temp = c->temp_drain_buf;
        ma_uint32 max_safe_frames = (ma_uint32)c->out_ring.capacity_frames;
        ma_uint32 drain_limit = (out_capacity < max_safe_frames) ? out_capacity : max_safe_frames;
        ma_uint32 got = _pv_ring_pop(c->out_ring.buffer, &c->out_ring.head, &c->out_ring.tail,
                                     c->out_ring.capacity_frames, nch, temp, drain_limit);

        for (ma_uint32 f = 0; f < got; f++) {
            for (ma_uint32 ch = 0; ch < nch; ch++) {
                double s = temp[f * nch + ch] * 32768.0;
                s = fmax(-32768.0, fmin(32767.0, s));
                out_pcm[f * nch + ch] = (int16_t)lrint(s);
            }
        }
        *out_frames_written = got;
    }
#else
    ma_uint64 available = c->out_write - c->out_read;
    ma_uint32 to_emit = (ma_uint32)(available < out_capacity ? available : out_capacity);
    for (ma_uint32 f = 0; f < to_emit; f++) {
        ma_uint64 slot = (c->out_read % c->ring_frames) * nch;
        for (ma_uint32 ch = 0; ch < nch; ch++) {
            double s = c->out_ring[slot + ch] * 32768.0;
            s = fmax(-32768.0, fmin(32767.0, s));
            out_pcm[f * nch + ch] = (int16_t)lrint(s);
            c->out_ring[slot + ch] = 0.0;
        }
        c->out_read++;
    }
    *out_frames_written = to_emit;
#endif

    return MA_SUCCESS;
}

/* ============================================================
 * #15: Public API for audiodsp.c
============================================================ */
/*
 * audiodsp_stretch_ex - full configuration control.
 * Pass a pv_config built with pv_config_default() and customise as needed.
 * Passing NULL uses compile-time defaults.
 */
AUDIODSP_API int audiodsp_stretch_ex(const int16_t* in_pcm, ma_uint64 n_frames, ma_uint32 n_channels, ma_uint32 sample_rate, const pv_config* user_cfg, int16_t** out_pcm, ma_uint64* out_frames)
{
    if (!in_pcm || n_frames == 0 || !out_pcm || !out_frames) return -1;
    pv_config cfg = user_cfg ? *user_cfg : pv_config_default(sample_rate);
    cfg.n_channels = n_channels;
    if (_pv_validate_config(&cfg) != MA_SUCCESS) return -2;
    *out_pcm = _pv_stretch_offline(in_pcm, n_frames, n_channels, sample_rate, &cfg, out_frames);
    if (!*out_pcm) return -3;
    return 0;
}

/*
 * audiodsp_stretch - uses compile-time defaults.
 */
AUDIODSP_API int audiodsp_stretch(const int16_t* in_pcm, ma_uint64 n_frames, ma_uint32 n_channels, ma_uint32 sample_rate, float stretch_factor, int16_t** out_pcm, ma_uint64* out_frames)
{
    if (!in_pcm || n_frames == 0 || !out_pcm || !out_frames || stretch_factor <= 0.0f) return -1;
    pv_config cfg = pv_config_default(sample_rate);
    cfg.stretch_factor = stretch_factor;
    return audiodsp_stretch_ex(in_pcm, n_frames, n_channels, sample_rate, &cfg, out_pcm, out_frames);
}

/*
 * audiodsp_pitchshift_ex - pitch-shift with full config control.
 */
AUDIODSP_API int audiodsp_pitchshift_ex(const int16_t* in_pcm, ma_uint64 n_frames, ma_uint32 n_channels, ma_uint32 sample_rate, float semitones, const pv_config* user_cfg, int16_t** out_pcm, ma_uint64* out_frames, ma_uint32* out_rate)
{
    if (!in_pcm || n_frames == 0 || !out_pcm || !out_frames || !out_rate) return -1;
    double pitch_factor = pow(2.0, semitones / 12.0);
    if (pitch_factor <= 0.0) return -1;
    pv_config cfg = user_cfg ? *user_cfg : pv_config_default(sample_rate);
    cfg.stretch_factor = (float)(1.0 / pitch_factor);
    if (_pv_validate_config(&cfg) != MA_SUCCESS) return -2;

    /* step 1: time-stretch */
    int16_t* stretched = NULL;
    ma_uint64 stretched_frames = 0;

    int rc = audiodsp_stretch_ex(in_pcm, n_frames, n_channels, sample_rate, &cfg, &stretched, &stretched_frames);
    if (rc != 0 || !stretched) return -3;

    /* step 2: resample back to original frame count (pitch shift) */
    ma_uint32 target_rate = (ma_uint32)lrint((double)sample_rate * pitch_factor);
    ma_resampler_config rcfg = ma_resampler_config_init(ma_format_s16, n_channels, sample_rate, target_rate, ma_resample_algorithm_linear);
    rcfg.linear.lpfOrder = 8;  /* Better anti-aliasing quality */
    ma_resampler resampler;
    if (ma_resampler_init(&rcfg, NULL, &resampler) != MA_SUCCESS) { free(stretched); return -4; }

    /* Output frame count should match original input frames */
    *out_pcm = (int16_t*)malloc((size_t)(n_frames * n_channels) * sizeof(int16_t));
    if (!*out_pcm) { ma_resampler_uninit(&resampler, NULL); free(stretched); return -1; }

    ma_uint64 frames_in = stretched_frames;
    ma_uint64 frames_out = n_frames; /* Target original duration */
    ma_result res = ma_resampler_process_pcm_frames(&resampler, stretched, &frames_in, *out_pcm, &frames_out);
    ma_resampler_uninit(&resampler, NULL);
    free(stretched);

    if (res != MA_SUCCESS) { free(*out_pcm); *out_pcm = NULL; return -5; }
    *out_frames = frames_out;
    *out_rate = sample_rate;
    return 0;
}

/*
 * audiodsp_pitchshift - uses compile-time defaults.
 *
 * Two-step algorithm:
 *   1. Time-stretch by 1/pitch_factor (same pitch, changed duration)
 *   2. Resample to original frame count (original duration, shifted pitch)
 */
AUDIODSP_API int audiodsp_pitchshift(const int16_t* in_pcm, ma_uint64 n_frames, ma_uint32 n_channels, ma_uint32 sample_rate, float semitones, int16_t** out_pcm, ma_uint64* out_frames, ma_uint32* out_rate)
{
    if (!in_pcm || n_frames == 0 || !out_pcm || !out_frames || !out_rate) return -1;
    return audiodsp_pitchshift_ex(in_pcm, n_frames, n_channels, sample_rate, semitones, NULL, out_pcm, out_frames, out_rate);
}

/*
 * audiodsp_formant_shift_ex - Shift pitch while optimizing for vocal formant preservation.
 * Uses a two-stage phase vocoder + resampler pipeline, tuned for speech harmonics.
 * 
 * in_pcm: interleaved int16_t input buffer
 * n_frames: number of PCM frames
 * n_channels: channel count
 * sample_rate: sample rate in Hz
 * semitones: pitch shift in semitones (-24.0 to +24.0 recommended for speech)
 * user_cfg: pv_config struct for full control (pass NULL for speech-optimized defaults)
 * out_pcm: receives malloc'd output buffer (call audiodsp_free() when done)
 * out_frames: receives output frame count
 * out_rate: receives output sample rate (same as input)
 */
AUDIODSP_API int audiodsp_formant_shift_ex(const int16_t* in_pcm, ma_uint64 n_frames, ma_uint32 n_channels, ma_uint32 sample_rate, float semitones, const pv_config* user_cfg, int16_t** out_pcm, ma_uint64* out_frames, ma_uint32* out_rate)
{
    if (!in_pcm || n_frames == 0 || !out_pcm || !out_frames || !out_rate) return -1;
    if (semitones < -24.0f) semitones = -24.0f;
    if (semitones > 24.0f) semitones = 24.0f;

    double pitch_factor = pow(2.0, semitones / 12.0);
    if (pitch_factor <= 0.0) return -1;

    pv_config cfg = user_cfg ? *user_cfg : pv_config_default(sample_rate);

    /* Speech-optimized defaults when user passes NULL */
    if (!user_cfg) {
        cfg.window_size = 2048;
        cfg.hop_in = 256;
        cfg.enable_phase_locking = MA_TRUE;
        cfg.enable_transient_pres = MA_TRUE;
        cfg.tuning.peak_mag_threshold = 0.04;  // Track weaker formant resonances
        cfg.tuning.peak_search_radius = 2;     // Narrow tracking for vocal harmonics
        cfg.tuning.transient_flux_threshold = 0.20f; // Preserve plosives/fricatives
    }

    cfg.stretch_factor = (float)(1.0 / pitch_factor);
    if (_pv_validate_config(&cfg) != MA_SUCCESS) return -2;

    /* 1. Time-stretch (preserves pitch & spectral envelope shape) */
    int16_t* stretched = NULL;
    ma_uint64 stretched_frames = 0;
    int rc = audiodsp_stretch_ex(in_pcm, n_frames, n_channels, sample_rate, &cfg, &stretched, &stretched_frames);
    if (rc != 0 || !stretched) return -3;

    /* 2. Resample to original duration (shifts pitch, restores frame count) */
    ma_uint32 target_rate = (ma_uint32)lrint((double)sample_rate * pitch_factor);
    ma_resampler_config rcfg = ma_resampler_config_init(ma_format_s16, n_channels, sample_rate, target_rate, ma_resample_algorithm_linear);
    rcfg.linear.lpfOrder = 8;
    ma_resampler resampler;
    if (ma_resampler_init(&rcfg, NULL, &resampler) != MA_SUCCESS) {
        free(stretched);
        return -4;
    }

    *out_pcm = (int16_t*)malloc((size_t)(n_frames * n_channels) * sizeof(int16_t));
    if (!*out_pcm) {
        ma_resampler_uninit(&resampler, NULL);
        free(stretched);
        return -5;
    }

    ma_uint64 frames_in = stretched_frames;
    ma_uint64 frames_out = n_frames;
    ma_result res = ma_resampler_process_pcm_frames(&resampler, stretched, &frames_in, *out_pcm, &frames_out);
    ma_resampler_uninit(&resampler, NULL);
    free(stretched);

    if (res != MA_SUCCESS) {
        free(*out_pcm);
        *out_pcm = NULL;
        return -6;
    }

    *out_frames = frames_out;
    *out_rate = sample_rate;
    return 0;
}

/*
 * audiodsp_formant_shift - Convenience wrapper using speech-optimized defaults
 */
AUDIODSP_API int audiodsp_formant_shift(const int16_t* in_pcm, ma_uint64 n_frames, ma_uint32 n_channels, ma_uint32 sample_rate, float semitones, int16_t** out_pcm, ma_uint64* out_frames, ma_uint32* out_rate)
{
    return audiodsp_formant_shift_ex(in_pcm, n_frames, n_channels, sample_rate, semitones, NULL, out_pcm, out_frames, out_rate);
}

#endif /* PHASE_VOCODER_H */
