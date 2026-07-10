#!/usr/bin/env python3
"""
bake_audio.py - Standalone DSP pre-generation tool
Pre-process audio files with the audiodsp system without running Ren'Py.
Uses ffmpeg for I/O, audiodsp (native or pure-python) for processing.

1. Extract pure-Python DSP functions to audiodsp_core.py (same directory as this script):
(Copy the content of "01_audiodsp_core.rpy" into "audiodsp_core.py")

2. Install optional, but recommended dependencies:
    pip install numpy soundfile  # faster I/O, better float/int16 conversion
    # ffmpeg must be in PATH (standard on most dev machines)

3. Run as needed:
    python bake_audio.py input.ogg output.wav --effect reverb --decay_time_ms 3000 --wet 0.6

Example #1:
python bake_audio.py bgm.ogg bgm_hall.wav --effect reverb --decay_time_ms 3000 --wet 0.6

Example #2:
python bake_audio.py dialogue.wav dialogue_master.wav \
  --chain "deesser,threshold_db=-25,reduction_db=10;limiter,threshold_db=-1,attack_ms=0.5"

Example #3:
for f in audio/raw/*.ogg; do
  python bake_audio.py "$f" "audio/baked/$(basename ${f%.ogg}_processed.wav)" \
    --effect compressor --ratio 4 --threshold_db -18
done

"""
import argparse
import array
import os
import sys
import subprocess
import tempfile
from pathlib import Path
from typing import List, Tuple

# Try numpy for faster array ops
try:
    import numpy as np
    HAS_NUMPY = True
except ImportError:
    HAS_NUMPY = False

# Try soundfile for robust audio I/O
try:
    import soundfile as sf
    HAS_SOUNDFILE = True
except ImportError:
    HAS_SOUNDFILE = False

# DSP Engine
try:
    import audiodsp as _nd
    HAS_NATIVE = _nd.available() if hasattr(_nd, 'available') else False
except ImportError:
    HAS_NATIVE = False
    print("Warning: audiodsp is not available!")

# Get the absolute path to the project root
project_root = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
sys.path.insert(0, project_root)

# Ensure the current directory is also in the path
current_dir = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, current_dir)
sys.path.insert(0, os.path.dirname(current_dir))

# Import pure-Python DSP functions (expects audiodsp_core.py in same dir)
try:
    from audiodsp_core import (
        _speedx_mono, _stretch_mono, _lofi_mono, _tremolo_mono,
        _flanger_mono, _chorus_mono, _compressor_mono, _overdrive_mono,
        _vibrato_mono, _delay_wet_mono, _ringmod_mono, _deesser_mono,
        _reverb_mono, _reverb_swell_mono, _phaser_mono, _reverse_mono,
        _dither_mono, _autowah_mono, _autopan_mono, _gate_mono,
        _limiter_mono, _eq_mono,
        _process_channels
    )
    HAS_PYTHON_DSP = True
except ImportError:
    HAS_PYTHON_DSP = False
    print("Warning: audiodsp_core.py not found. DSP processing will be skipped.", file=sys.stderr)


# ------------------------------------------------------------------
# Audio I/O Helpers (ffmpeg + optional soundfile/numpy)
# ------------------------------------------------------------------
def decode_to_int16(filepath: str) -> Tuple[List[int], int, int]:
    """Decode audio to interleaved int16 list, sample_rate, n_channels."""
    # Native path: handles any format the bundled decoder supports, no extra deps needed
    if HAS_NATIVE:
        try:
            with open(filepath, 'rb') as fh:
                file_bytes = fh.read()
            rate, n_channels, pcm_bytes = _nd.decode_to_pcm(file_bytes)
            return array.array('h', pcm_bytes).tolist(), rate, n_channels
        except Exception as e:
            print(f"Warning: native decode failed ({e}), falling back.", file=sys.stderr)

    if HAS_SOUNDFILE:
        data, rate = sf.read(filepath, dtype='float32', always_2d=True)
        # always_2d=True guarantees shape is (frames, channels) - no shape check needed
        channels = data.shape[1]
        # Convert to int16
        int16_data = (data * 32767.0).astype(np.int16)
        # Interleave channels
        interleaved = int16_data.flatten()
        return interleaved.tolist(), int(rate), channels

    # Probe actual sample rate and channel count before decoding
    try:
        probe = subprocess.run(
            [
                "ffprobe", "-v", "quiet", "-select_streams", "a:0",
                "-show_entries", "stream=sample_rate,channels",
                "-of", "csv=p=0", filepath,
            ],
            capture_output=True, check=True, text=True,
        )
        rate_str, ch_str = probe.stdout.strip().split(",")
        rate = int(rate_str)
        n_channels = int(ch_str)
    except Exception:
        rate, n_channels = 44100, 2  # safe fallback if ffprobe is unavailable

    # Fallback: ffmpeg -> raw PCM at native rate/channels
    cmd = [
        "ffmpeg", "-y", "-i", filepath,
        "-acodec", "pcm_s16le", "-f", "s16le",
        "-ar", str(rate), "-ac", str(n_channels),
        "/dev/stdout",
    ]
    proc = subprocess.run(cmd, capture_output=True, check=True)
    raw = proc.stdout
    samples = array.array('h', raw)
    return list(samples), rate, n_channels


def encode_from_int16(filepath: str, samples: List[int], rate: int, n_channels: int):
    """Encode int16 list to target format using ffmpeg."""
    # Convert sample list to bytes via array - avoids struct.pack(*samples) argument-count limit
    raw_bytes = array.array('h', samples).tobytes()

    ext = Path(filepath).suffix.lower()
    if ext in ('.wav', ''):
        # Use wave module for perfect lossless WAV
        import wave
        with wave.open(filepath, 'wb') as wf:
            wf.setnchannels(n_channels)
            wf.setsampwidth(2)
            wf.setframerate(rate)
            wf.writeframes(raw_bytes)
        return

    # Fallback: ffmpeg for OGG/MP3/FLAC/etc.
    tmp_raw = tempfile.NamedTemporaryFile(suffix='.raw', delete=False)
    try:
        tmp_raw.write(raw_bytes)
        tmp_raw.close()
        cmd = [
            "ffmpeg", "-y",
            "-f", "s16le", "-ar", str(rate), "-ac", str(n_channels),
            "-i", tmp_raw.name,
            filepath,
        ]
        subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    finally:
        if os.path.exists(tmp_raw.name):
            os.unlink(tmp_raw.name)


# ------------------------------------------------------------------
# Native DSP dispatcher
# ------------------------------------------------------------------
def _apply_effect_native(samples: List[int], rate: int, n_ch: int, effect: str, kwargs: dict):
    """
    Apply an effect using the native audiodsp library.
    Returns a processed List[int], or None if this effect has no native
    implementation (caller should fall back to pure Python).

    The native API works on interleaved pcm bytes directly, so there is no
    per-channel splitting here. All effect defaults match the __init__.py
    function signatures.
    """
    pcm = array.array('h', samples).tobytes()
    n_frames = len(samples) // n_ch
    kw = kwargs

    try:
        if effect == "speedx":
            # speedx is a decode-time speed_factor in the native library
            # (audiodsp_decode_resample). There is no standalone post-decode
            # equivalent, so we signal the caller to fall back to pure Python.
            return None

        elif effect == "stretch":
            out_bytes, _ = _nd.stretch_pcm(
                pcm, n_frames, n_ch, rate,
                float(kw.get("factor", 1.0)),
            )
            return array.array('h', out_bytes).tolist()

        elif effect == "formant_shift":
            out_bytes, _, _ = _nd.formant_shift_pcm(
                pcm, n_frames, n_ch, rate,
                float(kw.get("semitones", 0.0)),
            )
            # Note: frame count may vary slightly due to PV + resample pipeline.
            # n_frames is safely recalculated per-call via len(samples) // n_ch.
            out = out_bytes

        elif effect == "lofi":
            out = _nd.apply_lofi(
                pcm, n_frames, n_ch,
                int(kw.get("bit_depth", 8)),
                int(kw.get("rate_divisor", 4)),
            )

        elif effect == "tremolo":
            # CLI param is "waveshape"; native uses "wave" - accept both
            wave = int(kw.get("waveshape", kw.get("wave", 0)))
            out = _nd.apply_tremolo(
                pcm, n_frames, n_ch, rate,
                float(kw.get("rate_hz", 5.0)),
                float(kw.get("depth", 0.5)),
                wave,
            )

        elif effect == "flanger":
            out = _nd.apply_flanger(
                pcm, n_frames, n_ch, rate,
                float(kw.get("rate_hz", 0.5)),
                float(kw.get("depth_ms", 5.0)),
                float(kw.get("feedback", 0.5)),
                float(kw.get("manual_ms", 1.0)),
                float(kw.get("mix", 0.5)),
            )

        elif effect == "chorus":
            out = _nd.apply_chorus(
                pcm, n_frames, n_ch, rate,
                float(kw.get("rate_hz", 0.5)),
                float(kw.get("depth_ms", 5.0)),
                float(kw.get("manual_ms", 25.0)),
                float(kw.get("mix", 0.5)),
                int(kw.get("voices", 3)),
            )

        elif effect == "compressor":
            out = _nd.apply_compressor(
                pcm, n_frames, n_ch, rate,
                float(kw.get("threshold_db", -20.0)),
                float(kw.get("ratio", 4.0)),
                float(kw.get("attack_ms", 10.0)),
                float(kw.get("release_ms", 100.0)),
                float(kw.get("makeup_gain_db", 0.0)),
                float(kw.get("knee_width_db", 0.0)),
            )

        elif effect == "overdrive":
            out = _nd.apply_overdrive(
                pcm, n_frames, n_ch,
                float(kw.get("drive", 1.0)),
                float(kw.get("character", 0.0)),
                float(kw.get("mix", 0.5)),
            )

        elif effect == "vibrato":
            out = _nd.apply_vibrato(
                pcm, n_frames, n_ch, rate,
                float(kw.get("rate_hz", 5.0)),
                float(kw.get("depth_ms", 5.0)),
                float(kw.get("manual_ms", 5.0)),
                float(kw.get("mix", 0.5)),
            )

        elif effect == "delay":
            # Native delay exposes two extra params (wet, pan) beyond EFFECT_PARAMS;
            # they default gracefully if the user hasn't supplied them.
            out = _nd.apply_delay(
                pcm, n_frames, n_ch, rate,
                float(kw.get("delay_ms", 100.0)),
                float(kw.get("feedback", 0.3)),
                float(kw.get("wet", 0.5)),
                float(kw.get("pan", 0.0)),
            )

        elif effect == "ringmod":
            out = _nd.apply_ringmod(
                pcm, n_frames, n_ch, rate,
                float(kw.get("carrier_hz", 440.0)),
                float(kw.get("mix", 1.0)),
            )

        elif effect == "deesser":
            out = _nd.apply_deesser(
                pcm, n_frames, n_ch, rate,
                float(kw.get("threshold_db", -30.0)),
                float(kw.get("ratio", 4.0)),
                float(kw.get("attack_ms", 1.0)),
                float(kw.get("release_ms", 10.0)),
                float(kw.get("freq_low_hz", 4000.0)),
                float(kw.get("freq_high_hz", 8000.0)),
                float(kw.get("reduction_db", 12.0)),
                float(kw.get("pre_delay_ms", 2.5)),
            )

        elif effect == "reverb":
            out = _nd.apply_reverb(
                pcm, n_frames, n_ch, rate,
                float(kw.get("decay_time_ms", 2000.0)),
                float(kw.get("dampening_hz", 800.0)),
                float(kw.get("wet", 0.5)),
            )

        elif effect == "reverb_swell":
            out = _nd.apply_reverb_swell(
                pcm, n_frames, n_ch, rate,
                float(kw.get("decay_time_ms", 2000.0)),
                int(kw.get("n_taps", 8)),
                float(kw.get("feedback", 0.7)),
                float(kw.get("rise_shape", 0.0)),
                float(kw.get("mix", 0.5)),
            )

        elif effect == "phaser":
            out = _nd.apply_phaser(
                pcm, n_frames, n_ch, rate,
                float(kw.get("rate_hz", 0.5)),
                float(kw.get("depth", 1.0)),
                int(kw.get("stages", 8)),
                float(kw.get("resonance", 0.5)),
                float(kw.get("mix", 0.5)),
            )

        elif effect == "reverse":
            out = _nd.apply_reverse(pcm, n_frames, n_ch)

        elif effect == "dither":
            out = _nd.apply_dither(
                pcm, n_frames, n_ch,
                float(kw.get("noise_floor_db", -90.0)),
            )

        elif effect == "stereo_imager":
            out = _nd.apply_stereo_imager(
                pcm, n_frames, n_ch,
                float(kw.get("mid_gain_db", 0.0)),
                float(kw.get("side_gain_db", 0.0)),
                float(kw.get("mix", 1.0)),
            )

        elif effect == "autowah":
            out = _nd.apply_autowah(
                pcm, n_frames, n_ch, rate,
                float(kw.get("attack_ms", 10.0)),
                float(kw.get("release_ms", 100.0)),
                float(kw.get("min_freq", 200.0)),
                float(kw.get("max_freq", 4000.0)),
                float(kw.get("resonance", 5.0)),
                float(kw.get("mix", 0.5)),
            )

        elif effect == "autopan":
            out = _nd.apply_autopan(
                pcm, n_frames, n_ch, rate,
                float(kw.get("rate_hz", 1.0)),
                float(kw.get("depth", 1.0)),
                int(kw.get("wave", 0)),
            )

        elif effect == "gate":
            out = _nd.apply_gate(
                pcm, n_frames, n_ch, rate,
                float(kw.get("threshold_db", -40.0)),
                float(kw.get("hysteresis_db", 6.0)),
                float(kw.get("attack_ms", 1.0)),
                float(kw.get("hold_ms", 100.0)),
                float(kw.get("release_ms", 50.0)),
            )

        elif effect == "limiter":
            out = _nd.apply_limiter(
                pcm, n_frames, n_ch, rate,
                float(kw.get("threshold_db", -1.0)),
                float(kw.get("attack_ms", 1.0)),
                float(kw.get("release_ms", 50.0)),
            )

        elif effect == "eq":
            gains = kw.get("gains_db", [0.0] * 10)
            if isinstance(gains, str):
                gains = [float(x) for x in gains.split(",")]
            out = _nd.apply_eq(
                pcm, n_frames, n_ch, rate,
                gains,
                float(kw.get("q", 0.707)),
            )

        else:
            return None  # unknown effect - let caller fall back

    except Exception as e:
        print(f"Warning: native '{effect}' failed ({e}), falling back to pure Python.",
              file=sys.stderr)
        return None

    return array.array('h', out).tolist()


# ------------------------------------------------------------------
# DSP Router & Effect Definitions
# ------------------------------------------------------------------

# Parameter metadata - always available even without audiodsp_core (used by --list-effects)
EFFECT_PARAMS = {
    "speedx":        ["factor"],
    "stretch":       ["factor", "window_size", "h"],
    "formant_shift": ["semitones"],
    "lofi":          ["bit_depth", "rate_divisor"],
    "tremolo":       ["rate_hz", "depth", "waveshape"],
    "flanger":       ["rate_hz", "depth_ms", "feedback", "manual_ms", "mix"],
    "chorus":        ["rate_hz", "depth_ms", "manual_ms", "mix", "voices"],
    "compressor":    ["threshold_db", "ratio", "attack_ms", "release_ms", "makeup_gain_db", "knee_width_db"],
    "overdrive":     ["drive", "character", "mix"],
    "vibrato":       ["rate_hz", "depth_ms", "manual_ms", "mix"],
    "delay":         ["delay_ms", "feedback"],
    "ringmod":       ["carrier_hz", "mix"],
    "deesser":       ["threshold_db", "ratio", "attack_ms", "release_ms", "freq_low_hz", "freq_high_hz", "reduction_db", "pre_delay_ms"],
    "reverb":        ["decay_time_ms", "dampening_hz", "wet"],
    "reverb_swell":  ["decay_time_ms", "n_taps", "feedback", "rise_shape", "mix"],
    "phaser":        ["rate_hz", "depth", "stages", "resonance", "mix"],
    "reverse":       [],
    "dither":        ["noise_floor_db"],
    "stereo_imager": ["mid_gain_db", "side_gain_db", "mix"],
    "autowah":       ["attack_ms", "release_ms", "min_freq", "max_freq", "resonance", "mix"],
    "autopan":       ["rate_hz", "depth", "wave"],
    "gate":          ["threshold_db", "hysteresis_db", "attack_ms", "hold_ms", "release_ms"],
    "limiter":       ["threshold_db", "attack_ms", "release_ms"],
    "eq":            ["gains_db", "q"],
}

# Full effect table with function references - only built when DSP functions are importable.
# Keeping this separate from EFFECT_PARAMS avoids a NameError at module load when
# audiodsp_core is missing (the function names would be undefined).
if HAS_PYTHON_DSP:
    EFFECTS = {
        "speedx":       {"fn": _speedx_mono,        "params": EFFECT_PARAMS["speedx"]},
        "stretch":      {"fn": _stretch_mono,       "params": EFFECT_PARAMS["stretch"]},
        "lofi":         {"fn": _lofi_mono,          "params": EFFECT_PARAMS["lofi"]},
        "tremolo":      {"fn": _tremolo_mono,       "params": EFFECT_PARAMS["tremolo"]},
        "flanger":      {"fn": _flanger_mono,       "params": EFFECT_PARAMS["flanger"]},
        "chorus":       {"fn": _chorus_mono,        "params": EFFECT_PARAMS["chorus"]},
        "compressor":   {"fn": _compressor_mono,    "params": EFFECT_PARAMS["compressor"]},
        "overdrive":    {"fn": _overdrive_mono,     "params": EFFECT_PARAMS["overdrive"]},
        "vibrato":      {"fn": _vibrato_mono,       "params": EFFECT_PARAMS["vibrato"]},
        "delay":        {"fn": _delay_wet_mono,     "params": EFFECT_PARAMS["delay"]},
        "ringmod":      {"fn": _ringmod_mono,       "params": EFFECT_PARAMS["ringmod"]},
        "deesser":      {"fn": _deesser_mono,       "params": EFFECT_PARAMS["deesser"]},
        "reverb":       {"fn": _reverb_mono,        "params": EFFECT_PARAMS["reverb"]},
        "reverb_swell": {"fn": _reverb_swell_mono,  "params": EFFECT_PARAMS["reverb_swell"]},
        "phaser":       {"fn": _phaser_mono,        "params": EFFECT_PARAMS["phaser"]},
        "reverse":      {"fn": _reverse_mono,       "params": EFFECT_PARAMS["reverse"]},
        "dither":       {"fn": _dither_mono,        "params": EFFECT_PARAMS["dither"]},
        "autowah":      {"fn": _autowah_mono,       "params": EFFECT_PARAMS["autowah"]},
        "autopan":      {"fn": _autopan_mono,       "params": EFFECT_PARAMS["autopan"]},
        "gate":         {"fn": _gate_mono,          "params": EFFECT_PARAMS["gate"]},
        "limiter":      {"fn": _limiter_mono,       "params": EFFECT_PARAMS["limiter"]},
        "eq":           {"fn": _eq_mono,            "params": EFFECT_PARAMS["eq"]},
    }
else:
    EFFECTS = {}

# Effects that require the compiled audiodsp library
NATIVE_ONLY_EFFECTS = {"formant_shift", "stereo_imager"}

def apply_effect(samples: List[int], rate: int, n_ch: int, effect: str, kwargs: dict) -> List[int]:
    """Apply a single DSP effect to int16 samples."""
    if not HAS_PYTHON_DSP and not HAS_NATIVE:
        raise RuntimeError("No DSP engine available. Place audiodsp_core.py next to this script or install audiodsp.")

    effect = effect.lower()
    if effect not in EFFECTS and effect not in EFFECT_PARAMS:
        raise ValueError(f"Unknown effect '{effect}'. Use --list-effects to see valid names.")

    # Prefer native: works on interleaved PCM bytes directly, no channel splitting needed
    if HAS_NATIVE:
        result = _apply_effect_native(samples, rate, n_ch, effect, kwargs)
        if result is not None:
            return result
        # None means "not implemented natively" (e.g. speedx) - fall through

    # Pure-Python fallback
    if not HAS_PYTHON_DSP:
        raise RuntimeError(
            f"Effect '{effect}' has no native implementation and audiodsp_core.py is not available."
        )

    if effect not in EFFECTS:
        if effect in NATIVE_ONLY_EFFECTS:
            raise RuntimeError(
                f"Effect '{effect}' requires the native audiodsp library and has no pure-Python fallback."
            )
        raise ValueError(f"Unknown effect '{effect}'. Use --list-effects to see valid names.")

    info = EFFECTS[effect]
    args = [kwargs.get(p, None) for p in info["params"]]

    # Handle special cases
    if effect == "eq":
        gains = args[0]
        if isinstance(gains, str):
            gains = [float(x) for x in gains.split(",")]
        args[0] = gains

    if effect == "stretch":
        args[0] = float(args[0]) if args[0] is not None else 1.0

    fn = info["fn"]

    # Trim only trailing Nones so positional order of provided params is preserved.
    # Filtering *all* Nones would shift later args into wrong positions when a middle
    # param is omitted (e.g. passing ratio=4 without threshold_db for compressor).
    while args and args[-1] is None:
        args.pop()
    filtered_args = args

    # Split into per-channel lists for the pure-Python mono functions
    channels = [samples[i::n_ch] for i in range(n_ch)]

    # Check if the function needs sample_rate by inspecting its parameters
    import inspect
    try:
        sig = inspect.signature(fn)
        param_names = list(sig.parameters.keys())
        needs_rate = len(param_names) > 1 and param_names[1] == 'sample_rate'
    except (ValueError, TypeError):
        effects_without_rate = {"reverse", "speedx", "lofi"}
        needs_rate = effect not in effects_without_rate

    if needs_rate:
        processed = [_process_channels(ch, fn, rate, *filtered_args) for ch in channels]
    else:
        processed = [_process_channels(ch, fn, *filtered_args) for ch in channels]

    # Interleave channels back
    min_len = min(len(c) for c in processed)
    result = [0] * (min_len * n_ch)
    for i in range(min_len):
        for ch in range(n_ch):
            result[i * n_ch + ch] = processed[ch][i]
    return result


# ------------------------------------------------------------------
# CLI & Main
# ------------------------------------------------------------------
def convert_value(val):
    """Convert string to int, float, or keep as string."""
    if not isinstance(val, str):
        return val
    try:
        if '.' in val or 'e' in val.lower():
            return float(val)
        else:
            return int(val)
    except ValueError:
        return val


def parse_chain(chain_str: str) -> List[dict]:
    """Parse 'effect1,arg1=val1;effect2,arg2=val2' into list of dicts."""
    effects = []
    for step in chain_str.split(";"):
        step = step.strip()
        if not step: continue
        parts = step.split(",")
        name = parts[0]
        params = {}
        for p in parts[1:]:
            if '=' in p:
                k, v = p.split("=", 1)
                params[k.strip()] = convert_value(v.strip())
        effects.append({"name": name, "params": params})
    return effects


def main():
    parser = argparse.ArgumentParser(
        description="Pre-generate DSP-processed audio without Ren'Py",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  %(prog)s bgm.ogg bgm_hall.wav --effect reverb --decay_time_ms 3000 --wet 0.6
  %(prog)s sfx.wav sfx_chain.wav --chain "lofi,bit_depth=6,rate_divisor=3;compressor,ratio=4,threshold=-20"
  %(prog)s dialogue.wav dialogue_clean.wav --effect deesser --threshold_db -25 --reduction_db 10
        """
    )

    # Check for --list-effects early, before parsing other args.
    # Uses EFFECT_PARAMS (always available) so it works even without audiodsp_core.
    if '--list-effects' in sys.argv:
        print("Supported effects:")
        for name, params in EFFECT_PARAMS.items():
            suffix = " (native library required)" if name in NATIVE_ONLY_EFFECTS else ""
            params_str = ", ".join(params)
            if params_str:
                print(f"  {name:14} -> {params_str}{suffix}")
            else:
                print(f"  {name:14}{suffix}")
        sys.exit(0)

    parser.add_argument("input", help="Input audio file")
    parser.add_argument("output", help="Output audio file (extension determines format)")
    parser.add_argument("--effect", help="Single effect name (use --chain for multiple)")
    parser.add_argument("--chain", help="Semicolon-separated effect chain: effect1,k=v;effect2,k=v")
    parser.add_argument("--list-effects", action="store_true", help="Print supported effects and exit")
    parser.add_argument("-v", "--verbose", action="store_true", help="Verbose output")

    # Pre-strip unknown --key value kwargs from sys.argv before argparse sees them.
    # parse_known_args leaves unknown option *values* as positionals, which causes
    # e.g. "--factor 1.0 input.wav output.wav" to assign "1.0" to args.input.
    known_flags = {
        '--effect', '--chain', '--list-effects', '-v', '--verbose', '-h', '--help'
    }
    clean_argv = [sys.argv[0]]
    kwargs = {}
    idx = 1
    while idx < len(sys.argv):
        tok = sys.argv[idx]
        if tok.startswith('--') and tok not in known_flags:
            key = tok[2:]
            if idx + 1 < len(sys.argv) and not sys.argv[idx + 1].startswith('--'):
                kwargs[key] = convert_value(sys.argv[idx + 1])
                idx += 2
            else:
                kwargs[key] = True
                idx += 1
        else:
            clean_argv.append(tok)
            idx += 1

    # Parse only the known args (positionals + registered flags)
    _orig_argv, sys.argv = sys.argv, clean_argv
    args = parser.parse_args()
    sys.argv = _orig_argv

    if not args.effect and not args.chain:
        parser.error("Specify --effect or --chain")

    if not Path(args.input).exists():
        print(f"Input file not found: {args.input}", file=sys.stderr)
        sys.exit(1)

    if args.verbose:
        print(f"Decoding: {args.input}")

    samples, rate, n_ch = decode_to_int16(args.input)
    if args.verbose:
        print(f"   {len(samples)//n_ch} frames, {rate}Hz, {n_ch}ch")

    effects = parse_chain(args.chain) if args.chain else [{"name": args.effect, "params": kwargs}]

    current_samples = samples
    for i, eff in enumerate(effects):
        if args.verbose:
            print(f"Applying step {i+1}/{len(effects)}: {eff['name']}")
        current_samples = apply_effect(current_samples, rate, n_ch, eff["name"], eff["params"])

    if args.verbose:
        print(f"Encoding: {args.output}")
    encode_from_int16(args.output, current_samples, rate, n_ch)
    print(f"Done: {args.output}")


if __name__ == "__main__":
    main()
