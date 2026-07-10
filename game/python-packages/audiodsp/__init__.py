import ctypes, os, sys, struct, io, wave
from pathlib import Path

_lib = None
_lib_err_msg = "native library not available"

def _load():
    global _lib
    if _lib is not None:
        return _lib

    here = Path(__file__).parent / "lib"
    name = None

    import platform as _platform
    _machine = _platform.machine().lower()

    # Platform support: Windows, macOS, Linux, Android
    # Unsupported platforms: iOS, Web
    # Later maybe FreeBSD might be added too (which is not yet supported)
    # iOS could also be possible, but it needs a custom-made Ren'Py build due to mandatory static linking
    if sys.platform == "win32":     # Windows
        name = "audiodsp_win64.dll"
    elif sys.platform == "darwin":  # macOS (both x86_64 and arm64)
        name = "audiodsp_mac.dylib"
    elif sys.platform == "linux" and not hasattr(sys, 'getandroidapilevel'):  # Linux, but not Android
        if _machine in ("aarch64", "arm64"):
            name = "audiodsp_linux_arm64.so"
        else:
            name = "audiodsp_linux_x64.so"
    elif hasattr(sys, 'getandroidapilevel'):  # Android (arm64-v8a + armeabi-v7a for old hardware/legacy Ren'Py 7 support)
        if "arm64" in _machine:
            name = "audiodsp_android_armv8.so"
        elif "arm" in _machine:
            name = "audiodsp_android_armv7.so"
    #elif sys.platform.startswith("freebsd"):
    #    name = "audiodsp_freebsd_x64.so"

    if name is None:
        return None   # unsupported platform - graceful fallback

    path = here / name

    if not path.exists():
        return None          # graceful: pure-Python fallback kicks in

    try:
        lib = ctypes.CDLL(str(path))
        # audiodsp_decode_resample signature
        lib.audiodsp_decode_resample.argtypes = [
            ctypes.c_void_p,                  # in_data
            ctypes.c_size_t,                  # in_size
            ctypes.c_float,                   # speed_factor
            ctypes.POINTER(ctypes.c_void_p),  # out_pcm*
            ctypes.POINTER(ctypes.c_uint64),  # out_frames*
            ctypes.POINTER(ctypes.c_uint32),  # out_channels*
            ctypes.POINTER(ctypes.c_uint32),  # out_rate*
        ]
        lib.audiodsp_decode_resample.restype = ctypes.c_int
        lib.audiodsp_free.argtypes = [ctypes.c_void_p]
        lib.audiodsp_free.restype  = None

        # audiodsp_lofi signature
        lib.audiodsp_lofi.argtypes = [
            ctypes.POINTER(ctypes.c_int16),  # in_out_pcm
            ctypes.c_uint64,                 # n_frames
            ctypes.c_uint32,                 # n_channels
            ctypes.c_int,                    # bit_depth
            ctypes.c_int,                    # rate_divisor
        ]
        lib.audiodsp_lofi.restype = None

        # audiodsp_tremolo signature
        lib.audiodsp_tremolo.argtypes = [
            ctypes.POINTER(ctypes.c_int16),  # in_out_pcm
            ctypes.c_uint64,                 # n_frames
            ctypes.c_uint32,                 # n_channels
            ctypes.c_uint32,                 # sample_rate
            ctypes.c_float,                  # rate_hz
            ctypes.c_float,                  # depth
            ctypes.c_int,                    # wave
        ]
        lib.audiodsp_tremolo.restype = None

        # audiodsp_flanger signature
        lib.audiodsp_flanger.argtypes = [
            ctypes.POINTER(ctypes.c_int16),  # in_out_pcm
            ctypes.c_uint64,                 # n_frames
            ctypes.c_uint32,                 # n_channels
            ctypes.c_uint32,                 # sample_rate
            ctypes.c_float,                  # rate_hz
            ctypes.c_float,                  # depth_ms
            ctypes.c_float,                  # feedback
            ctypes.c_float,                  # manual_ms
            ctypes.c_float,                  # mix
        ]
        lib.audiodsp_flanger.restype = None

        # audiodsp_chorus signature
        lib.audiodsp_chorus.argtypes = [
            ctypes.POINTER(ctypes.c_int16),  # in_out_pcm
            ctypes.c_uint64,                 # n_frames
            ctypes.c_uint32,                 # n_channels
            ctypes.c_uint32,                 # sample_rate
            ctypes.c_float,                  # rate_hz
            ctypes.c_float,                  # depth_ms
            ctypes.c_float,                  # manual_ms
            ctypes.c_float,                  # mix
            ctypes.c_int,                    # voices
        ]
        lib.audiodsp_chorus.restype = None

        # audiodsp_compressor signature
        lib.audiodsp_compressor.argtypes = [
            ctypes.POINTER(ctypes.c_int16),  # in_out_pcm
            ctypes.c_uint64,                 # n_frames
            ctypes.c_uint32,                 # n_channels
            ctypes.c_uint32,                 # sample_rate
            ctypes.c_float,                  # threshold_db
            ctypes.c_float,                  # ratio
            ctypes.c_float,                  # attack_ms
            ctypes.c_float,                  # release_ms
            ctypes.c_float,                  # makeup_gain_db
            ctypes.c_float,                  # knee_width_db
        ]
        lib.audiodsp_compressor.restype = None

        # audiodsp_overdrive signature
        lib.audiodsp_overdrive.argtypes = [
            ctypes.POINTER(ctypes.c_int16),  # in_out_pcm
            ctypes.c_uint64,                 # n_frames
            ctypes.c_uint32,                 # n_channels
            ctypes.c_float,                  # drive
            ctypes.c_float,                  # character
            ctypes.c_float,                  # mix
        ]
        lib.audiodsp_overdrive.restype = None

        # audiodsp_vibrato signature
        lib.audiodsp_vibrato.argtypes = [
            ctypes.POINTER(ctypes.c_int16),  # in_out_pcm
            ctypes.c_uint64,                 # n_frames
            ctypes.c_uint32,                 # n_channels
            ctypes.c_uint32,                 # sample_rate
            ctypes.c_float,                  # rate_hz
            ctypes.c_float,                  # depth_ms
            ctypes.c_float,                  # manual_ms
            ctypes.c_float,                  # mix
        ]
        lib.audiodsp_vibrato.restype = None

        # audiodsp_delay signature
        lib.audiodsp_delay.argtypes = [
            ctypes.POINTER(ctypes.c_int16),  # in_out_pcm
            ctypes.c_uint64,                 # n_frames
            ctypes.c_uint32,                 # n_channels
            ctypes.c_uint32,                 # sample_rate
            ctypes.c_float,                  # delay_ms
            ctypes.c_float,                  # feedback
            ctypes.c_float,                  # wet
            ctypes.c_float,                  # pan
        ]
        lib.audiodsp_delay.restype = None

        # audiodsp_ringmod signature
        lib.audiodsp_ringmod.argtypes = [
            ctypes.POINTER(ctypes.c_int16),  # in_out_pcm
            ctypes.c_uint64,                 # n_frames
            ctypes.c_uint32,                 # n_channels
            ctypes.c_uint32,                 # sample_rate
            ctypes.c_float,                  # carrier_hz
            ctypes.c_float,                  # mix
        ]
        lib.audiodsp_ringmod.restype = None

        # audiodsp_deesser signature
        lib.audiodsp_deesser.argtypes = [
            ctypes.POINTER(ctypes.c_int16),  # in_out_pcm
            ctypes.c_uint64,                 # n_frames
            ctypes.c_uint32,                 # n_channels
            ctypes.c_uint32,                 # sample_rate
            ctypes.c_float,                  # threshold_db
            ctypes.c_float,                  # ratio
            ctypes.c_float,                  # attack_ms
            ctypes.c_float,                  # release_ms
            ctypes.c_float,                  # freq_low_hz
            ctypes.c_float,                  # freq_high_hz
            ctypes.c_float,                  # reduction_db
            ctypes.c_float,                  # pre_delay_ms
        ]
        lib.audiodsp_deesser.restype = None

        # audiodsp_reverb signature
        lib.audiodsp_reverb.argtypes = [
            ctypes.POINTER(ctypes.c_int16),  # in_out_pcm
            ctypes.c_uint64,                 # n_frames
            ctypes.c_uint32,                 # n_channels
            ctypes.c_uint32,                 # sample_rate
            ctypes.c_float,                  # decay_time_ms
            ctypes.c_float,                  # dampening_hz
            ctypes.c_float,                  # wet
        ]
        lib.audiodsp_reverb.restype = None

        # audiodsp_reverb_swell signature
        lib.audiodsp_reverb_swell.argtypes = [
            ctypes.POINTER(ctypes.c_int16),  # in_out_pcm
            ctypes.c_uint64,                 # n_frames
            ctypes.c_uint32,                 # n_channels
            ctypes.c_uint32,                 # sample_rate
            ctypes.c_float,                  # decay_time_ms
            ctypes.c_int,                    # n_taps
            ctypes.c_float,                  # feedback
            ctypes.c_float,                  # rise_shape
            ctypes.c_float,                  # mix
        ]
        lib.audiodsp_reverb_swell.restype = None

        # audiodsp_phaser signature
        lib.audiodsp_phaser.argtypes = [
            ctypes.POINTER(ctypes.c_int16),  # in_out_pcm
            ctypes.c_uint64,                 # n_frames
            ctypes.c_uint32,                 # n_channels
            ctypes.c_uint32,                 # sample_rate
            ctypes.c_float,                  # rate_hz
            ctypes.c_float,                  # depth
            ctypes.c_int,                    # stages
            ctypes.c_float,                  # resonance
            ctypes.c_float,                  # mix
        ]
        lib.audiodsp_phaser.restype = None

        # audiodsp_reverse signature
        lib.audiodsp_reverse.argtypes = [
            ctypes.POINTER(ctypes.c_int16),  # in_out_pcm
            ctypes.c_uint64,                 # n_frames
            ctypes.c_uint32,                 # n_channels
        ]
        lib.audiodsp_reverse.restype = None

        # audiodsp_dither signature
        lib.audiodsp_dither.argtypes = [
            ctypes.POINTER(ctypes.c_int16),  # in_out_pcm
            ctypes.c_uint64,                 # n_frames
            ctypes.c_uint32,                 # n_channels
            ctypes.c_float,                  # noise_floor_db
        ]
        lib.audiodsp_dither.restype = None

        # audiodsp_stereo_imager signature
        lib.audiodsp_stereo_imager.argtypes = [
            ctypes.POINTER(ctypes.c_int16),  # in_out_pcm
            ctypes.c_uint64,                 # n_frames
            ctypes.c_uint32,                 # n_channels
            ctypes.c_float,                  # mid_gain_db
            ctypes.c_float,                  # side_gain_db
            ctypes.c_float,                  # mix
        ]
        lib.audiodsp_stereo_imager.restype = None

        # audiodsp_autowah signature
        lib.audiodsp_autowah.argtypes = [
            ctypes.POINTER(ctypes.c_int16),  # in_out_pcm
            ctypes.c_uint64,                 # n_frames
            ctypes.c_uint32,                 # n_channels
            ctypes.c_uint32,                 # sample_rate
            ctypes.c_float,                  # attack_ms
            ctypes.c_float,                  # release_ms
            ctypes.c_float,                  # min_freq
            ctypes.c_float,                  # max_freq
            ctypes.c_float,                  # resonance
            ctypes.c_float,                  # mix
        ]
        lib.audiodsp_autowah.restype = None

        # audiodsp_autopan signature
        lib.audiodsp_autopan.argtypes = [
            ctypes.POINTER(ctypes.c_int16),  # in_out_pcm
            ctypes.c_uint64,                 # n_frames
            ctypes.c_uint32,                 # n_channels
            ctypes.c_uint32,                 # sample_rate
            ctypes.c_float,                  # rate_hz
            ctypes.c_float,                  # depth
            ctypes.c_int,                    # wave
        ]
        lib.audiodsp_autopan.restype = None

        # audiodsp_gate signature
        lib.audiodsp_gate.argtypes = [
            ctypes.POINTER(ctypes.c_int16),  # in_out_pcm
            ctypes.c_uint64,                 # n_frames
            ctypes.c_uint32,                 # n_channels
            ctypes.c_uint32,                 # sample_rate
            ctypes.c_float,                  # threshold_db
            ctypes.c_float,                  # hysteresis_db
            ctypes.c_float,                  # attack_ms
            ctypes.c_float,                  # hold_ms
            ctypes.c_float,                  # release_ms
        ]
        lib.audiodsp_gate.restype = None

        # audiodsp_limiter signature
        lib.audiodsp_limiter.argtypes = [
            ctypes.POINTER(ctypes.c_int16),  # in_out_pcm
            ctypes.c_uint64,                 # n_frames
            ctypes.c_uint32,                 # n_channels
            ctypes.c_uint32,                 # sample_rate
            ctypes.c_float,                  # threshold_db
            ctypes.c_float,                  # attack_ms
            ctypes.c_float,                  # release_ms
        ]
        lib.audiodsp_limiter.restype = None

        # audiodsp_eq signature
        lib.audiodsp_eq.argtypes = [
            ctypes.POINTER(ctypes.c_int16),  # in_out_pcm
            ctypes.c_uint64,                 # n_frames
            ctypes.c_uint32,                 # n_channels
            ctypes.c_uint32,                 # sample_rate
            ctypes.POINTER(ctypes.c_float),  # const float* gains_db (10 bands)
            ctypes.c_float,                  # q
        ]
        lib.audiodsp_eq.restype = None

        # audiodsp_stretch signature
        lib.audiodsp_stretch.argtypes = [
            ctypes.POINTER(ctypes.c_int16),  # in_pcm
            ctypes.c_uint64,                 # n_frames
            ctypes.c_uint32,                 # n_channels
            ctypes.c_uint32,                 # sample_rate
            ctypes.c_float,                  # stretch_factor
            ctypes.POINTER(ctypes.POINTER(ctypes.c_int16)),  # out_pcm**
            ctypes.POINTER(ctypes.c_uint64),  # out_frames*
        ]
        lib.audiodsp_stretch.restype = ctypes.c_int

        # audiodsp_pitchshift signature
        lib.audiodsp_pitchshift.argtypes = [
            ctypes.POINTER(ctypes.c_int16),  # in_pcm
            ctypes.c_uint64,                 # n_frames
            ctypes.c_uint32,                 # n_channels
            ctypes.c_uint32,                 # sample_rate
            ctypes.c_float,                  # semitones
            ctypes.POINTER(ctypes.POINTER(ctypes.c_int16)),  # out_pcm**
            ctypes.POINTER(ctypes.c_uint64),  # out_frames*
            ctypes.POINTER(ctypes.c_uint32),  # out_rate*
        ]
        lib.audiodsp_pitchshift.restype = ctypes.c_int

        # audiodsp_formant_shift signature
        lib.audiodsp_formant_shift.argtypes = [
            ctypes.POINTER(ctypes.c_int16),  # in_pcm
            ctypes.c_uint64,                 # n_frames
            ctypes.c_uint32,                 # n_channels
            ctypes.c_uint32,                 # sample_rate
            ctypes.c_float,                  # semitones
            ctypes.POINTER(ctypes.POINTER(ctypes.c_int16)),  # out_pcm**
            ctypes.POINTER(ctypes.c_uint64),  # out_frames*
            ctypes.POINTER(ctypes.c_uint32),  # out_rate*
        ]
        lib.audiodsp_formant_shift.restype = ctypes.c_int

        _lib = lib
        return lib
    except Exception:
        return None

def decode_to_pcm(file_bytes, speed_factor=1.0):
    """
    Decode any supported format + optionally resample.
    Returns (rate, n_channels, pcm_bytes_int16) or raises RuntimeError.
    """
    lib = _load()
    if lib is None:
        raise RuntimeError(_lib_err_msg)

    buf = (ctypes.c_char * len(file_bytes)).from_buffer_copy(file_bytes)
    out_pcm = ctypes.c_void_p(0)
    out_frames = ctypes.c_uint64(0)
    out_channels = ctypes.c_uint32(0)
    out_rate = ctypes.c_uint32(0)

    rc = lib.audiodsp_decode_resample(buf, len(file_bytes), ctypes.c_float(speed_factor), ctypes.byref(out_pcm), ctypes.byref(out_frames), ctypes.byref(out_channels), ctypes.byref(out_rate))
    if rc != 0:
        raise RuntimeError("audiodsp_decode_resample returned {}".format(rc))

    n_samples = out_frames.value * out_channels.value
    pcm_bytes = ctypes.string_at(out_pcm, n_samples * 2)
    lib.audiodsp_free(out_pcm)
    return out_rate.value, out_channels.value, pcm_bytes

def apply_lofi(pcm_bytes, n_frames, n_channels, bit_depth=8, rate_divisor=4):
    lib = _load()
    if lib is None:
        raise RuntimeError(_lib_err_msg)

    buf = (ctypes.c_int16 * (n_frames * n_channels)).from_buffer_copy(pcm_bytes)
    lib.audiodsp_lofi(buf, ctypes.c_uint64(n_frames), ctypes.c_uint32(n_channels), ctypes.c_int(bit_depth), ctypes.c_int(rate_divisor))
    return bytes(buf)

def apply_tremolo(pcm_bytes, n_frames, n_channels, sample_rate, rate_hz=5.0, depth=0.5, wave=0):
    lib = _load()
    if lib is None:
        raise RuntimeError(_lib_err_msg)

    buf = (ctypes.c_int16 * (n_frames * n_channels)).from_buffer_copy(pcm_bytes)
    lib.audiodsp_tremolo(buf, ctypes.c_uint64(n_frames), ctypes.c_uint32(n_channels), ctypes.c_uint32(sample_rate), ctypes.c_float(rate_hz), ctypes.c_float(depth), ctypes.c_int(wave))
    return bytes(buf)

def apply_flanger(pcm_bytes, n_frames, n_channels, sample_rate, rate_hz=0.5, depth_ms=5.0, feedback=0.5, manual_ms=1.0, mix=0.5):
    lib = _load()
    if lib is None:
        raise RuntimeError(_lib_err_msg)

    buf = (ctypes.c_int16 * (n_frames * n_channels)).from_buffer_copy(pcm_bytes)
    lib.audiodsp_flanger(buf, ctypes.c_uint64(n_frames),
                         ctypes.c_uint32(n_channels), ctypes.c_uint32(sample_rate),
                         ctypes.c_float(rate_hz), ctypes.c_float(depth_ms),
                         ctypes.c_float(feedback), ctypes.c_float(manual_ms),
                         ctypes.c_float(mix))
    return bytes(buf)

def apply_chorus(pcm_bytes, n_frames, n_channels, sample_rate, rate_hz=0.5, depth_ms=5.0, manual_ms=25.0, mix=0.5, voices=3):
    lib = _load()
    if lib is None:
        raise RuntimeError(_lib_err_msg)

    buf = (ctypes.c_int16 * (n_frames * n_channels)).from_buffer_copy(pcm_bytes)
    lib.audiodsp_chorus(buf, ctypes.c_uint64(n_frames),
                        ctypes.c_uint32(n_channels), ctypes.c_uint32(sample_rate),
                        ctypes.c_float(rate_hz), ctypes.c_float(depth_ms),
                        ctypes.c_float(manual_ms), ctypes.c_float(mix),
                        ctypes.c_int(voices))
    return bytes(buf)

def apply_compressor(pcm_bytes, n_frames, n_channels, sample_rate, threshold_db=-20.0, ratio=4.0, attack_ms=10.0, release_ms=100.0, makeup_gain_db=0.0, knee_width_db=0.0):
    lib = _load()
    if lib is None:
        raise RuntimeError(_lib_err_msg)

    buf = (ctypes.c_int16 * (n_frames * n_channels)).from_buffer_copy(pcm_bytes)
    lib.audiodsp_compressor(buf, ctypes.c_uint64(n_frames),
                            ctypes.c_uint32(n_channels), ctypes.c_uint32(sample_rate),
                            ctypes.c_float(threshold_db), ctypes.c_float(ratio),
                            ctypes.c_float(attack_ms), ctypes.c_float(release_ms),
                            ctypes.c_float(makeup_gain_db), ctypes.c_float(knee_width_db))
    return bytes(buf)

def apply_overdrive(pcm_bytes, n_frames, n_channels, drive=1.0, character=0.0, mix=0.5):
    lib = _load()
    if lib is None:
        raise RuntimeError(_lib_err_msg)

    buf = (ctypes.c_int16 * (n_frames * n_channels)).from_buffer_copy(pcm_bytes)
    lib.audiodsp_overdrive(buf, ctypes.c_uint64(n_frames), ctypes.c_uint32(n_channels), ctypes.c_float(drive), ctypes.c_float(character), ctypes.c_float(mix))
    return bytes(buf)

def apply_vibrato(pcm_bytes, n_frames, n_channels, sample_rate, rate_hz=5.0, depth_ms=5.0, manual_ms=5.0, mix=0.5):
    lib = _load()
    if lib is None:
        raise RuntimeError(_lib_err_msg)

    buf = (ctypes.c_int16 * (n_frames * n_channels)).from_buffer_copy(pcm_bytes)
    lib.audiodsp_vibrato(buf, ctypes.c_uint64(n_frames), ctypes.c_uint32(n_channels), ctypes.c_uint32(sample_rate), ctypes.c_float(rate_hz), ctypes.c_float(depth_ms), ctypes.c_float(manual_ms), ctypes.c_float(mix))
    return bytes(buf)

def apply_delay(pcm_bytes, n_frames, n_channels, sample_rate, delay_ms=100.0, feedback=0.3, wet=0.5, pan=0.0):
    lib = _load()
    if lib is None:
        raise RuntimeError(_lib_err_msg)

    buf = (ctypes.c_int16 * (n_frames * n_channels)).from_buffer_copy(pcm_bytes)
    lib.audiodsp_delay(buf, ctypes.c_uint64(n_frames), ctypes.c_uint32(n_channels), ctypes.c_uint32(sample_rate), ctypes.c_float(delay_ms), ctypes.c_float(feedback), ctypes.c_float(wet), ctypes.c_float(pan))
    return bytes(buf)

def apply_ringmod(pcm_bytes, n_frames, n_channels, sample_rate, carrier_hz=440.0, mix=1.0):
    lib = _load()
    if lib is None:
        raise RuntimeError(_lib_err_msg)

    buf = (ctypes.c_int16 * (n_frames * n_channels)).from_buffer_copy(pcm_bytes)
    lib.audiodsp_ringmod(buf, ctypes.c_uint64(n_frames), ctypes.c_uint32(n_channels), ctypes.c_uint32(sample_rate), ctypes.c_float(carrier_hz), ctypes.c_float(mix))
    return bytes(buf)

def apply_deesser(pcm_bytes, n_frames, n_channels, sample_rate, threshold_db=-30.0, ratio=4.0, attack_ms=1.0, release_ms=10.0, freq_low_hz=4000.0, freq_high_hz=8000.0, reduction_db=12.0, pre_delay_ms=2.5):
    lib = _load()
    if lib is None:
        raise RuntimeError(_lib_err_msg)

    buf = (ctypes.c_int16 * (n_frames * n_channels)).from_buffer_copy(pcm_bytes)
    lib.audiodsp_deesser(buf, ctypes.c_uint64(n_frames),
                         ctypes.c_uint32(n_channels), ctypes.c_uint32(sample_rate),
                         ctypes.c_float(threshold_db), ctypes.c_float(ratio),
                         ctypes.c_float(attack_ms), ctypes.c_float(release_ms),
                         ctypes.c_float(freq_low_hz), ctypes.c_float(freq_high_hz),
                         ctypes.c_float(reduction_db), ctypes.c_float(pre_delay_ms))
    return bytes(buf)

def apply_reverb(pcm_bytes, n_frames, n_channels, sample_rate, decay_time_ms=2000.0, dampening_hz=800.0, wet=0.5):
    lib = _load()
    if lib is None:
        raise RuntimeError(_lib_err_msg)

    buf = (ctypes.c_int16 * (n_frames * n_channels)).from_buffer_copy(pcm_bytes)
    lib.audiodsp_reverb(buf, ctypes.c_uint64(n_frames), ctypes.c_uint32(n_channels), ctypes.c_uint32(sample_rate),
                        ctypes.c_float(decay_time_ms), ctypes.c_float(dampening_hz), ctypes.c_float(wet))
    return bytes(buf)

def apply_reverb_swell(pcm_bytes, n_frames, n_channels, sample_rate, decay_time_ms=2000.0, n_taps=8, feedback=0.7, rise_shape=0.0, mix=0.5):
    lib = _load()
    if lib is None:
        raise RuntimeError(_lib_err_msg)

    buf = (ctypes.c_int16 * (n_frames * n_channels)).from_buffer_copy(pcm_bytes)
    lib.audiodsp_reverb_swell(buf, ctypes.c_uint64(n_frames),
                              ctypes.c_uint32(n_channels), ctypes.c_uint32(sample_rate),
                              ctypes.c_float(decay_time_ms), ctypes.c_int(n_taps),
                              ctypes.c_float(feedback), ctypes.c_float(rise_shape),
                              ctypes.c_float(mix))
    return bytes(buf)

def apply_phaser(pcm_bytes, n_frames, n_channels, sample_rate, rate_hz=0.5, depth=1.0, stages=8, resonance=0.5, mix=0.5):
    lib = _load()
    if lib is None:
        raise RuntimeError(_lib_err_msg)

    buf = (ctypes.c_int16 * (n_frames * n_channels)).from_buffer_copy(pcm_bytes)
    lib.audiodsp_phaser(buf, ctypes.c_uint64(n_frames),
                        ctypes.c_uint32(n_channels), ctypes.c_uint32(sample_rate),
                        ctypes.c_float(rate_hz), ctypes.c_float(depth),
                        ctypes.c_int(stages), ctypes.c_float(resonance),
                        ctypes.c_float(mix))
    return bytes(buf)

def apply_reverse(pcm_bytes, n_frames, n_channels):
    lib = _load()
    if lib is None:
        raise RuntimeError(_lib_err_msg)

    buf = (ctypes.c_int16 * (n_frames * n_channels)).from_buffer_copy(pcm_bytes)
    lib.audiodsp_reverse(buf, ctypes.c_uint64(n_frames), ctypes.c_uint32(n_channels))
    return bytes(buf)

def apply_dither(pcm_bytes, n_frames, n_channels, noise_floor_db=-90.0):
    lib = _load()
    if lib is None:
        raise RuntimeError(_lib_err_msg)
    buf = (ctypes.c_int16 * (n_frames * n_channels)).from_buffer_copy(pcm_bytes)
    lib.audiodsp_dither(buf, ctypes.c_uint64(n_frames), ctypes.c_uint32(n_channels), ctypes.c_float(noise_floor_db))
    return bytes(buf)

def apply_stereo_imager(pcm_bytes, n_frames, n_channels, mid_gain_db=0.0, side_gain_db=0.0, mix=1.0):
    lib = _load()
    if lib is None:
        raise RuntimeError(_lib_err_msg)
    buf = (ctypes.c_int16 * (n_frames * n_channels)).from_buffer_copy(pcm_bytes)
    lib.audiodsp_stereo_imager(buf, ctypes.c_uint64(n_frames), ctypes.c_uint32(n_channels),
                               ctypes.c_float(mid_gain_db), ctypes.c_float(side_gain_db), ctypes.c_float(mix))
    return bytes(buf)

def apply_autowah(pcm_bytes, n_frames, n_channels, sample_rate, attack_ms=10.0, release_ms=100.0, min_freq=200.0, max_freq=4000.0, resonance=5.0, mix=0.5):
    lib = _load()
    if lib is None:
        raise RuntimeError(_lib_err_msg)
    buf = (ctypes.c_int16 * (n_frames * n_channels)).from_buffer_copy(pcm_bytes)
    lib.audiodsp_autowah(buf, ctypes.c_uint64(n_frames), ctypes.c_uint32(n_channels), ctypes.c_uint32(sample_rate),
                         ctypes.c_float(attack_ms), ctypes.c_float(release_ms),
                         ctypes.c_float(min_freq), ctypes.c_float(max_freq),
                         ctypes.c_float(resonance), ctypes.c_float(mix))
    return bytes(buf)

def apply_autopan(pcm_bytes, n_frames, n_channels, sample_rate, rate_hz=1.0, depth=1.0, wave=0):
    lib = _load()
    if lib is None:
        raise RuntimeError(_lib_err_msg)

    buf = (ctypes.c_int16 * (n_frames * n_channels)).from_buffer_copy(pcm_bytes)
    lib.audiodsp_autopan(buf, ctypes.c_uint64(n_frames), ctypes.c_uint32(n_channels), ctypes.c_uint32(sample_rate), ctypes.c_float(rate_hz), ctypes.c_float(depth), ctypes.c_int(wave))
    return bytes(buf)

def apply_gate(pcm_bytes, n_frames, n_channels, sample_rate, threshold_db=-40.0, hysteresis_db=6.0, attack_ms=1.0, hold_ms=100.0, release_ms=50.0):
    lib = _load()
    if lib is None:
        raise RuntimeError(_lib_err_msg)

    buf = (ctypes.c_int16 * (n_frames * n_channels)).from_buffer_copy(pcm_bytes)
    lib.audiodsp_gate(buf, ctypes.c_uint64(n_frames),
                      ctypes.c_uint32(n_channels), ctypes.c_uint32(sample_rate),
                      ctypes.c_float(threshold_db), ctypes.c_float(hysteresis_db),
                      ctypes.c_float(attack_ms), ctypes.c_float(hold_ms),
                      ctypes.c_float(release_ms))
    return bytes(buf)

def apply_limiter(pcm_bytes, n_frames, n_channels, sample_rate, threshold_db=-1.0, attack_ms=1.0, release_ms=50.0):
    lib = _load()
    if lib is None:
        raise RuntimeError(_lib_err_msg)

    buf = (ctypes.c_int16 * (n_frames * n_channels)).from_buffer_copy(pcm_bytes)
    lib.audiodsp_limiter(buf, ctypes.c_uint64(n_frames), ctypes.c_uint32(n_channels), ctypes.c_uint32(sample_rate), 
                         ctypes.c_float(threshold_db), ctypes.c_float(attack_ms), ctypes.c_float(release_ms))
    return bytes(buf)

def apply_eq(pcm_bytes, n_frames, n_channels, sample_rate, gains_db, q=0.707):
    lib = _load()
    if lib is None:
        raise RuntimeError(_lib_err_msg)

    buf = (ctypes.c_int16 * (n_frames * n_channels)).from_buffer_copy(pcm_bytes)
    # Convert list/tuple to ctypes array for C pointer
    gains_arr = (ctypes.c_float * 10)(*gains_db)
    lib.audiodsp_eq(buf, ctypes.c_uint64(n_frames), ctypes.c_uint32(n_channels), ctypes.c_uint32(sample_rate), gains_arr, ctypes.c_float(q))
    return bytes(buf)

def stretch_pcm(pcm_bytes, n_frames, n_channels, sample_rate, stretch_factor):
    lib = _load()
    if lib is None:
        raise RuntimeError(_lib_err_msg)

    buf = (ctypes.c_int16 * (n_frames * n_channels)).from_buffer_copy(pcm_bytes)
    out_pcm = ctypes.POINTER(ctypes.c_int16)()
    out_frames = ctypes.c_uint64(0)
    rc = lib.audiodsp_stretch(buf, ctypes.c_uint64(n_frames), ctypes.c_uint32(n_channels), ctypes.c_uint32(sample_rate), ctypes.c_float(stretch_factor), ctypes.byref(out_pcm), ctypes.byref(out_frames))
    if rc != 0:
        raise RuntimeError("audiodsp_stretch returned {}".format(rc))
    n_samples = out_frames.value * n_channels
    result = ctypes.string_at(out_pcm, n_samples * 2)
    lib.audiodsp_free(out_pcm)
    return result, out_frames.value

def pitchshift_pcm(pcm_bytes, n_frames, n_channels, sample_rate, semitones):
    lib = _load()
    if lib is None:
        raise RuntimeError(_lib_err_msg)

    buf = (ctypes.c_int16 * (n_frames * n_channels)).from_buffer_copy(pcm_bytes)
    out_pcm = ctypes.POINTER(ctypes.c_int16)()
    out_frames = ctypes.c_uint64(0)
    out_rate = ctypes.c_uint32(0)
    rc = lib.audiodsp_pitchshift(buf, ctypes.c_uint64(n_frames), ctypes.c_uint32(n_channels), ctypes.c_uint32(sample_rate), ctypes.c_float(semitones),
                                 ctypes.byref(out_pcm), ctypes.byref(out_frames),
                                 ctypes.byref(out_rate))
    if rc != 0:
        raise RuntimeError("audiodsp_pitchshift returned {}".format(rc))
    n_samples = out_frames.value * n_channels
    result = ctypes.string_at(out_pcm, n_samples * 2)
    lib.audiodsp_free(out_pcm)
    return result, out_frames.value, out_rate.value

def formant_shift_pcm(pcm_bytes, n_frames, n_channels, sample_rate, semitones):
    lib = _load()
    if lib is None:
        raise RuntimeError(_lib_err_msg)
    buf = (ctypes.c_int16 * (n_frames * n_channels)).from_buffer_copy(pcm_bytes)
    out_pcm = ctypes.POINTER(ctypes.c_int16)()
    out_frames = ctypes.c_uint64(0)
    out_rate = ctypes.c_uint32(0)
    rc = lib.audiodsp_formant_shift(buf, ctypes.c_uint64(n_frames), ctypes.c_uint32(n_channels),
                                    ctypes.c_uint32(sample_rate), ctypes.c_float(semitones),
                                    ctypes.byref(out_pcm), ctypes.byref(out_frames), ctypes.byref(out_rate))
    if rc != 0:
        raise RuntimeError("audiodsp_formant_shift returned {}".format(rc))
    n_samples = out_frames.value * n_channels
    result = ctypes.string_at(out_pcm, n_samples * 2)
    lib.audiodsp_free(out_pcm)
    return result, out_frames.value, out_rate.value

def available():
    return _load() is not None
