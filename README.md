# Ren'Py Audio DSP Library

Provides in-memory digital signal processing for Ren'Py audio files. Effects are applied at load time and returned as standard `AudioData` objects, which is fully compatible with Ren'Py's audio commands/statements and the Python API.

If you wish to compile the library yourself (if it's not yet available for a platform), feel free to get acquainted with the `audiodsp-lib` folder and the `audiodsp.c` file. This uses [miniaudio](https://miniaud.io/) and [Kiss FFT](https://github.com/mborgerding/kissfft) for the phase vocoder.

## Option 1. - Ren'Py

The main use case which I had in mind while developing this module was to extend Ren'Py, to be able to do more cool audio stuff with it - things that are not yet possible with the bundled [audio filters](https://www.renpy.org/doc/html/audio_filters.html). I know this might be a niche utilization that many game developers may not care about, but I personally wanted additional options in this department. And I may not be the only one needing [things like this](https://github.com/renpy/renpy/issues/3782) - for the earlier linked issue (control the playback speed of an audio file), you can use the `AudioSpeed` effect.

To use this for your Ren'Py game, simply copy the folders from the `game` subfolder into your game's project folder. That's it. The `python-packages` should stay in the location where it is, but you can put the backend `.rpy` files to wherever you prefer within your `game` folder - there's also an optional helper `.rpy` file that you don't need to use.

**Structure explanation:**

```
game\python-packages\audiodsp\lib\<compiled libraries for platforms here>
game\python-packages\audiodsp\__init__.py (the Python wrapper for the C lib)
game\backend\audiodsp\01_audiodsp_*.rpy (the backend module itself, in split files for easier maintenance and readability)
```

## Option 2. - Offline processing

While the main intention was to use this for Ren'Py projects, but it is not mandatory to use Ren'Py for this. You can simply use the `bake_audio.py` file from the `offline` folder to do offline processing, without needing to use Ren'Py and firing up a test game project to do this. This requires Python to be installed in your system. I'd also recommend you to install the following packages if they're not already available in Python, with pip: `pip install numpy soundfile`. If you don't have `soundfile`, you may need to have `ffmpeg` and `ffprobe` installed as a fallback, or have their binaries available in your `PATH`.

**Structure explanation:**

```
offline\audiodsp\lib\<compiled libraries for platforms here>
offline\audiodsp\__init__.py (the Python wrapper for the C lib)
offline\audiodsp_core.py (the backend Python code, mirrors the relevant code from the backend module)
offline\bake_audio.py (the file to use for processing)
```

---

## Included Effects
- **Time & Pitch:** `Speed`, `Stretch`, `Pitch`, `FormantShift`
- **Dynamics:** `Compressor`, `Limiter`, `Gate`
- **Modulation:** `Tremolo`, `Vibrato`, `Flanger`, `Chorus`, `Phaser`, `RingMod`, `Overdrive`, `AutoWah`
- **Spatial & Delay:** `Delay`, `Reverb`, `ReverbSwell`, `AutoPan`, `StereoImager`
- **Filters & EQ:** `EQ` (10-band), `Deesser`, `Lofi` (bitcrush/downsample), `Dither`
- **Utility:** `Reverse`

Each effect has two variants:
1. **Eager classes** (`AudioSpeed`, `AudioReverb`, etc.) - gets processed immediately
2. **Lazy classes** (`LazyAudioSpeed`, `LazyAudioReverb`, etc.) - gets processed on-demand or in background

## Eager vs. Lazy Processing

| Feature | Eager (`AudioX`) | Lazy (`LazyAudioX`) |
|---------|------------------|---------------------|
| **Processing** | Runs immediately in `__new__` | Defers until `.get()` is called |
| **Returns** | Subclass of `AudioData` (playable directly) | Wrapper object (requires `.get()` or helper) |
| **Threading** | Blocks init/label until finished | `.load_threaded()` processes in background |
| **Best For** | Short SFX, UI sounds, quick effects | Long files, many voice lines, hiding load time behind splash screens |

> **Lazy Warning:** Calling `.get()` without prior `.load_threaded()` will stall gameplay until processing finishes. Always preload during loading screens or use Ren'Py's interaction cycles to spread the load.

## Performance Guidelines

- **Pure Python Fallback:** The library ships with a native `audiodsp` DLL for OGG/MP3/FLAC. If unavailable or unsupported, it falls back to pure-Python WAV processing. (In other words, the library works best with WAV source files.)
- **Phase Vocoder (`Stretch`/`Pitch`/`FormantShift`):** Extremely CPU-intensive. I don't recommend using it, for two reasons: 1) my implementation might be basic and not satisfying enough in sound compared to [Rubber Band](https://breakfastquay.com/rubberband/), so it's better to use that offline and 2) because it can take a significant amount of time, and it's simply better to pre-generate them, rather than do them on the fly (consider the lower end devices or hardware too). This exists as an option _if you must do this_, but be aware of the implications.
- **Recommendation:** Keep pure-Python DSP to **<30 seconds** per file. Best for SFX, short dialogue, or UI sounds.
- **BGM/Long Tracks:** Pre-process externally (e.g., Rubber Band Library, Audacity, Ableton) and load as separate files. If you must use DSP, rely on the native DLL and split into intro/loop files (if you want an intro part to be played only once with a BGM - don't attempt to do tricks using only one file, that will not really work well with DSP).
- **Loading Strategy:** Place heavy Eager processing in `label splashscreen` or `label before_main_menu`. Use Lazy classes for bulk voicelines, calling `.load_threaded()` in batches as needed.

## Class Reference & Usage

All classes accept a `path` (string or `audio.` namespace reference) and effect-specific parameters. Returns an `AudioData`-compatible object.

### Universal Parameters

Every eager and lazy class accepts two optional parameters in addition to their effect-specific ones:

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `save_path` | `str` or `None` | `None` | If set, writes the processed audio as a WAV file to this path after processing. |
| `overwrite` | `bool` | `False` | If `False`, skips writing if the file already exists. Set to `True` to always overwrite. |

**`save_path` / `overwrite` - Pre-baking workflow**

These parameters are intended for a development-time workflow: process a file once with DSP, save the result as a plain WAV, then ship that WAV in your final build and load it directly - skipping all DSP cost entirely in production.

Important behaviour to be aware of:

- **Developer mode only.** `save_path` is silently ignored when `renpy.config.developer` is `False`, so it will never write files in a player's installation.
- **Web is excluded.** The save is also skipped on the Web platform regardless of developer mode.
- **Relative paths** resolve to `renpy.config.savedir` (typically the player's save folder), not your game folder. For development use, an absolute path or a path within `renpy.config.gamedir` is usually more practical.
- **Skip on existing.** With `overwrite=False` (the default), if the file already exists the save is skipped and a note is written to `renpy.log`. Set `overwrite=True` to always regenerate.
- Results and errors are written to `renpy.log` (`[audiodsp] Saved processed audio to: ...` / `[audiodsp] Save failed for ...`).

```renpy
# Process once and save during development; then swap path to the baked WAV for release
define sfx_hall = AudioReverb(
    "audio/footstep.wav",
    decay_time_ms=2000.0, dampening_hz=800.0, wet=0.3,
    save_path="audio/baked/footstep_hall.wav",
    overwrite=False
)
```

### Time & Pitch
| Class | Description | Key Parameters |
|-------|-------------|----------------|
| `AudioSpeed` / `LazyAudioSpeed` | Resample to change speed & pitch | `factor` (float, e.g., `1.25` = faster) |
| `AudioStretch` / `LazyAudioStretch` | Time-stretch without pitch change | `factor`, `window_size`, `h` (hop) |
| `AudioPitch` / `LazyAudioPitch` | Pitch-shift without duration change | `semitones`, `window_size`, `h` |
| `AudioFormantShift` / `LazyAudioFormantShift` | Pitch-shift preserving vocal formants (timbre) | `semitones` |

When to use which:

- **AudioSpeed**: Changes the duration, pitch and formants. If unsure (or you only need to change the playback speed), use this. *The other three are more experimental.*
- **AudioStretch**: Changes the duration, but preserves the pitch and formants. (Use when keeping the pitch is important.)
- **AudioPitch**: Preserves the duration, but changes the pitch and formants. (Use when the voice change doesn't matter, e.g. chipmunk effect.)
- **AudioFormantShift**: Changes the pitch, but preserves the duration and formants. (Use when you intend to keep the voice similar within ±2 octaves or ±24 semitones.)

**Example:**
```renpy
# Eager: speeds up a sound effect immediately
define sfx_fast_click = AudioSpeed("audio/click.wav", 1.4)
label scene:
    play sound sfx_fast_click

# Lazy: defers heavy pitch-shift to background
define bgm_minor = LazyAudioPitch("audio/theme.ogg", -2.0)
label loading_screen:
    $ bgm_minor.load_threaded()
    # ... show progress bar ...
label scene:
    $ bgm_data = bgm_minor.get()
    play music bgm_data
```

### Dynamics
| Class | Description | Key Parameters |
|-------|-------------|----------------|
| `AudioCompressor` / `LazyAudioCompressor` | Reduce dynamic range | `threshold_db`, `ratio`, `attack_ms`, `release_ms`, `knee_width_db` |
| `AudioLimiter` / `LazyAudioLimiter` | Brickwall peak limiter | `threshold_db`, `attack_ms`, `release_ms` |
| `AudioGate` / `LazyAudioGate` | Silence below threshold | `threshold_db`, `hysteresis_db`, `hold_ms` |

### Modulation & Texture
| Class | Description | Key Parameters |
|-------|-------------|----------------|
| `AudioTremolo` / `LazyAudioTremolo` | Amplitude modulation | `rate_hz`, `depth`, `waveshape` (0=sine, 1=triangle, 2=square) |
| `AudioVibrato` / `LazyAudioVibrato` | Pitch modulation via delay | `rate_hz`, `depth_ms`, `manual_ms`, `mix` |
| `AudioFlanger` / `LazyAudioFlanger` | Sweeping short delay | `rate_hz`, `depth_ms`, `feedback`, `manual_ms`, `mix` |
| `AudioChorus` / `LazyAudioChorus` | Thickened multi-voice delay | `rate_hz`, `depth_ms`, `manual_ms`, `voices`, `mix` |
| `AudioPhaser` / `LazyAudioPhaser` | Allpass filter sweep | `rate_hz`, `depth`, `stages`, `resonance`, `mix` |
| `AudioRingMod` / `LazyAudioRingMod` | Metallic/robotic multiplication | `carrier_hz`, `mix` |
| `AudioOverdrive` / `LazyAudioOverdrive` | Saturation/distortion | `drive`, `character` (0=soft, 1=hard), `mix` |
| `AudioAutowah` / `LazyAudioAutowah` | Envelope-driven auto-wah filter | `attack_ms`, `release_ms`, `min_freq`, `max_freq`, `resonance` (Q factor, 0.1-10.0), `mix` |

### Spatial, Delay & Reverb
| Class | Description | Key Parameters |
|-------|-------------|----------------|
| `AudioDelay` / `LazyAudioDelay` | Feedback delay with pan | `delay_ms`, `feedback`, `wet`, `pan` |
| `AudioReverb` / `LazyAudioReverb` | Algorithmic room/hall reverb | `decay_time_ms`, `dampening_hz`, `wet` |
| `AudioReverbSwell` / `LazyAudioReverbSwell` | Reverse/building reverb tail | `decay_time_ms`, `n_taps`, `feedback`, `rise_shape`, `mix` |
| `AudioAutoPan` / `LazyAudioAutoPan` | LFO stereo panning | `rate_hz`, `depth`, `wave` (0=sine, 1=triangle, 2=square) |
| `AudioStereoImager` / `LazyAudioStereoImager` | Mid/Side stereo width processor | `mid_gain_db`, `side_gain_db`, `mix` |

### Filters & EQ
| Class | Description | Key Parameters |
|-------|-------------|----------------|
| `AudioEQ` / `LazyAudioEQ` | 10-band graphic EQ (AES standard) | `gains_db` (list of 10 floats), `q` (bandwidth) |
| `AudioDeesser` / `LazyAudioDeesser` | Sibilance reduction (4-10kHz) | `threshold_db`, `ratio`, `freq_low_hz`, `freq_high_hz`, `reduction_db` |
| `AudioLofi` / `LazyAudioLofi` | Bitcrush & downsample | `bit_depth` (2-16), `rate_divisor` (1=none, 4=quarter rate) |
| `AudioDither` / `LazyAudioDither` | TPDF triangular dither to mask quantization artifacts | `noise_floor_db` |

### Utility
| Class | Description |
|-------|-------------|
| `AudioReverse` / `LazyAudioReverse` | Reverses audio playback |

## Effect Examples & Usage Guide

Each effect is demonstrated with Ren'Py script examples, typical visual novel/game contexts, and recommended chaining patterns. All examples assume your helper functions (`play_bgm`, `play_sfx`, `audio_chain`, `resolve_audio`) are loaded.

### Time & Pitch
| Effect | Use Case | Example | Chaining Tip |
|--------|----------|---------|--------------|
| `AudioSpeed` | Tense chase scenes, chipmunk/demon voices, fast-forward UI | `define sfx_rapid = AudioSpeed("audio/heartbeat.wav", 1.8)`<br>`$ play_sfx(sfx_rapid)` | Chain with `Limiter` to prevent peaks. Works great with `Reverb` for "rushed" ambience. |
| `AudioStretch` / `LazyAudioStretch` | Slow-motion horror, dream sequences, stretched ambience | `define bgm_slow = LazyAudioStretch("audio/ambience.ogg", 0.5)`<br>`$ bgm_slow.load_threaded()`<br>`$ play_bgm(bgm_slow.get())` | **Always use Lazy**. Chain with `Low-Pass EQ` (`gains_db=[0]*3 + [-12, -24, -36] + [0]*6`) to simulate muffled/slow space. |
| `AudioPitch` / `LazyAudioPitch` | Robot voices, angel/demon filters, character quirks | `define voiceline_robot = AudioPitch("audio/char_talk.wav", -3.0)`<br>`play sound voiceline_robot` | Chain with `RingMod` or `Overdrive` for synthetic textures. Add `Gate` to clean up noise floor. |
| `AudioFormantShift` | NPC voice variants, harmonies, pitch change without "chipmunk" effect | `define npc_alt = AudioFormantShift("audio/voice.wav", -5.0)`<br>`play sound npc_alt` | **Prefer Lazy for voice lines** - this runs the same phase vocoder pipeline as `Stretch`. Use `save_path` to pre-bake during development. Chain with `Compressor` or `Gate` to smooth dynamics. Best kept within ±24 semitones for phase-locking stability. |

### Modulation & Texture
| Effect | Use Case | Example | Chaining Tip |
|--------|----------|---------|--------------|
| `AudioTremolo` | Eerie drones, underwater effects, pulsing UI feedback | `define sfx_pulse = AudioTremolo("audio/drone.wav", rate_hz=2.5, depth=0.7, waveshape=1)`<br>`play sound sfx_pulse` | Chain with `Delay` for rhythmic echoes. Pair with `AutoPan` for swirling ambience. |
| `AudioVibrato` | Musical instrument simulation, stylized vocal delivery | `define music_vib = AudioVibrato("audio/flute.ogg", rate_hz=4.0, depth_ms=4.0, mix=0.5)`<br>`play music music_vib` | Chain with `Compressor` to smooth amplitude peaks. Works well under `Chorus`. |
| `AudioFlanger` / `Chorus` / `Phaser` | Sci-fi pads, ethereal BGMs, vintage synth replacement | `define pad_swirl = audio_chain("audio/synth.ogg", (AudioPhaser, {'rate_hz':0.3, 'depth':0.8, 'stages':6}), (AudioChorus, {'voices':4, 'mix':0.4}))`<br>`play music pad_swirl` | Chain order: `Phaser` → `Chorus` → `Flanger` (pick 1-2). Always follow with `EQ` to tame harsh resonance. |
| `AudioRingMod` | Robot comms, metallic impacts, glitch UI sounds | `define sfx_comms = AudioRingMod("audio/beep.wav", carrier_hz=150.0, mix=0.9)`<br>`play sound sfx_comms` | Chain with `High-Pass EQ` (`gains_db=[-24,-24,-12,0,0,0,0,0,0,0]`) to remove low rumble. Add short `Delay` for spatial width. |
| `AudioOverdrive` | Distorted radio, rage SFX, retro game sounds | `define sfx_distort = AudioOverdrive("audio/impact.wav", drive=3.0, character=0.7, mix=0.8)`<br>`play sound sfx_distort` | **Always chain with `Limiter`** (`threshold_db=-1.0`) to prevent clipping. Pair with `Lofi` for degraded tape/vintage feel. |
| `AudioAutowah` | Retro synth vocals, dynamic vocal filtering, expressive articulation | `define vocal_wah = AudioAutowah("audio/line.wav", min_freq=300, max_freq=4000, resonance=6.0, mix=0.6)`<br>`play sound vocal_wah` | `resonance` is a Q factor - higher values like `8.0` produce a sharper, more pronounced wah peak; lower values like `1.0` give a broader, gentler sweep. Works well with `Compressor` to even out dynamics before the envelope follower. Pair with `Reverb` for studio-style vocal chains. |

### Dynamics & Control
| Effect | Use Case | Example | Chaining Tip |
|--------|----------|---------|--------------|
| `AudioCompressor` | Dialogue leveling, punchy SFX, radio broadcast effect | `define sfx_radio = audio_chain("audio/announcer.wav", (AudioCompressor, {'threshold_db':-18, 'ratio':4.0, 'attack_ms':5}), (AudioEQ, {'gains_db':[-24,-24,-12,0,3,3,0,-6,-12,-24]}))`<br>`play sound sfx_radio` | Chain first in processing chain. Follow with `Limiter` for safe headroom. |
| `AudioLimiter` | Final stage protection, loud SFX/BGM mastering | `define bgm_mastered = audio_chain("audio/theme.ogg", (AudioCompressor, {'ratio':2.5}), (AudioReverb, {'wet':0.2}), (AudioLimiter, {'threshold_db':-0.5}))`<br>`$ play_bgm(bgm_mastered)` | **Always place last**. Prevents inter-sample clipping and platform-specific distortion. |
| `AudioGate` | Clean breath noise, rhythmic gating, ambient cleanup | `define sfx_clean = AudioGate("audio/wind.wav", threshold_db=-45.0, attack_ms=1.0, hold_ms=50.0)`<br>`play sound sfx_clean` | Chain before `Compressor` or `Reverb`. Use low `hysteresis_db` (3-6) to prevent pumping. |
| `AudioDeesser` | Fix harsh "S/SH" in voice acting | `define voice_smooth = AudioDeesser("audio/char_line.wav", threshold_db=-28.0, reduction_db=10.0)`<br>`play sound voice_smooth` | Chain after `Compressor`, before `EQ` or `Reverb`. Narrow `freq_low/high` to 4k-8k for transparency. |

### Spatial & Reverb
| Effect | Use Case | Example | Chaining Tip |
|--------|----------|---------|--------------|
| `AudioDelay` | Echoes, canyon/room ambience, slapback vocals | `define sfx_echo = AudioDelay("audio/footstep.wav", delay_ms=250.0, feedback=0.4, wet=0.6, pan=0.5)`<br>`play sound sfx_echo` | Chain with `Low-Pass EQ` on feedback path (simulate with overall EQ cut above 8k). Pair with `Reverb` for depth. |
| `AudioReverb` | Room/hall ambience, dream sequences, underground caves | `define bgm_hall = LazyAudioReverb("audio/piano.ogg", decay_time_ms=3500.0, dampening_hz=700.0, wet=0.35)`<br>`$ bgm_hall.load_threaded()`<br>`$ play_bgm(bgm_hall.get())` | **Use Lazy for BGMs**. Chain `EQ` before reverb to remove mud. Follow with `Limiter` to control tail peaks. |
| `AudioReverbSwell` | Flashbacks, memory triggers, ethereal track intros | `define sfx_swell = AudioReverbSwell("audio/cymbal.wav", decay_time_ms=2000.0, rise_shape=0.0, mix=0.8)`<br>`play sound sfx_swell` | Chain with `High-Pass EQ` to avoid low-end buildup. Works beautifully under `Tremolo` or `Chorus`. |
| `AudioAutoPan` | Spinning effects, radar/ping SFX, psychedelic ambience | `define sfx_sweep = AudioAutoPan("audio/drip.wav", rate_hz=0.8, depth=0.9, wave=0)`<br>`play sound sfx_sweep` | Chain with `Delay` or `Reverb` for stereo width. Avoid on mono dialogue; best for SFX/BGM pads. |
| `AudioStereoImager` | Dialogue centering, music widening, phase correction | `define dialogue_center = AudioStereoImager("audio/dialogue.wav", mid_gain_db=0, side_gain_db=-6.0)`<br>`play sound dialogue_center` | Apply early in dialogue chains. Use `mix` to blend with original if full M/S replacement is too drastic. Mono input passes through unchanged. |

### Filters & EQ
| Effect | Use Case | Example | Chaining Tip |
|--------|----------|---------|--------------|
| `AudioEQ` | Telephone/radio filter, bass boost/cut, character voice shaping | `define sfx_phone = AudioEQ("audio/voice.wav", gains_db=[-24,-24,-18,-12,-6,0,0,-12,-24,-24], q=0.5)`<br>`play sound sfx_phone` | Chain early. Use for room correction, character distinction, or creative filtering. Follow with dynamics. |
| `AudioLofi` | Retro 8/16-bit games, damaged tapes, underwater/muffled sounds | `define bgm_chiptune = audio_chain("audio/theme.ogg", (AudioLofi, {'bit_depth':6, 'rate_divisor':3}), (AudioChorus, {'voices':2, 'mix':0.3}))`<br>`$ play_bgm(bgm_chiptune)` | Chain before modulation effects. Add `Reverb` or `Tape-style Delay` for degraded media feel. |
| `AudioDither` | Final mastering step, masks quantization artifacts after bitcrush/resampling | `define sfx_final = audio_chain("audio/sfx.wav", (AudioLofi, {'bit_depth':8}), (AudioDither, {'noise_floor_db':-90}))`<br>`play sound sfx_final` | Always place **last** in a processing chain. Use `-90dBFS` for transparent masking, `-60dBFS` if audible noise is acceptable. |

### Utility
| Effect | Use Case | Example | Chaining Tip |
|--------|----------|---------|--------------|
| `AudioReverse` | Reverse cymbals, horror jumpscares, memory wipes | `define sfx_reverse = AudioReverse("audio/impact.wav")`<br>`play sound sfx_reverse` | Chain with `ReverbSwell` or `Low-Pass EQ` for ethereal/muffled reverse tails. |

## Chaining Best Practices

Audio effects are **stateful and order-sensitive**. Follow this signal flow for predictable, professional results:

```
Source → [StereoImager] → EQ/Filters → Dynamics (Gate → Compressor → Deesser) → Modulation/Distortion → Delay → Reverb → Limiter → [Dither]
```

### Recommended Chains
| Goal | Chain |
|------|-------|
| **Radio/Telephone** | `EQ` (bandpass) → `Compressor` → `Overdrive` (low drive) → `Limiter` |
| **Sci-Fi Ambience** | `Phaser` → `Chorus` → `AutoPan` → `Reverb` → `Limiter` |
| **Horror/Ghostly** | `Pitch` (-3 to -6 semitones) → `Stretch` (0.6-0.8) → `Low-Pass EQ` → `Reverb` |
| **Clean Dialogue** | `Deesser` → `Compressor` → `Gate` → `EQ` (subtle high-shelf) |
| **Retro/Chiptune** | `Lofi` → `Tremolo` → `Chorus` → `Delay` → `Limiter` |
| **Clean Vocal/Dialogue** | `Deesser` → `StereoImager` (narrow side) → `Compressor` → `Limiter` |
| **Retro Synth/Vocal** | `AutoWah` → `Overdrive` (low drive) → `Delay` → `Dither` |

### Chain Warnings
- **Never place `Limiter` before distortion/compression** - clipping will be frozen into the audio.
- **Avoid chaining multiple heavy spatial effects** (`Reverb` + `ReverbSwell` + `Delay`) - causes muddy phase cancellation and CPU spikes.
- **Phase vocoder effects (`Stretch`/`Pitch`/`FormantShift`) destroy transients** - pair with `Gate` or `Compressor` to rebuild punch.
- **`AutoPan` + `Stereo Delays`** - can cause center-image cancellation on mono speakers. Test on headphones + mono.

## Factory & Helper Functions

### `audio_alter(path, effect="speed", **kwargs)`
Quickly create an eager effect without remembering class names.
```renpy
$ heavy_trem = audio_alter("audio/drone.ogg", "tremolo", rate_hz=3.0, depth=0.8)
```

### `lazy_audio_alter(path, effect="speed", **kwargs)`
Same as above, but returns a Lazy class.
```renpy
$ lazy_pitch = lazy_audio_alter("audio/vocal.wav", "pitch", semitones=-4.0)
$ lazy_pitch.load_threaded()
```

### `audio_chain(path, *effects)`
Apply multiple effects sequentially. Accepts tuples of `(EffectClass, kwargs_dict)`.
```renpy
$ retro_sfx = audio_chain(
    "audio/beep.wav",
    (AudioLofi, {'bit_depth': 6, 'rate_divisor': 3}),
    (AudioFlanger, {'rate_hz': 0.4, 'depth_ms': 7.0}),
    (AudioTremolo, {'rate_hz': 4.0, 'depth': 0.6})
)
```

### `make_reverb_preset(preset, size, wet)`
Returns `(decay_time_ms, dampening_hz, wet)` for `AudioReverb`. Useful for quickly dialling in a natural-sounding space without manually tuning decay and dampening values.

| Preset | Character |
|--------|-----------|
| `"ambience"` | Subtle environmental haze; very short, nearly invisible tail |
| `"room"` | Small enclosed space with early reflections |
| `"chamber"` | Stone or hard-walled room; denser, longer tail |
| `"hall"` | Concert or performance hall; full, spacious |
| `"cathedral"` | Massive, dark decay; very long tail |
| `"plate"` | Bright, dense studio plate reverb |
| `"spring"` | Vintage spring reverb coloration |

Sizes: `"small"`, `"medium"`, `"big"`.

```renpy
$ decay, damp, wet = make_reverb_preset("hall", "medium", 0.4)
$ hall_bgm = AudioReverb("audio/bgm.ogg", decay_time_ms=decay, dampening_hz=damp, wet=wet)
```

---

## Optional Helper Functions (`01_audiodsp_helpers.rpy`)

This file is **optional** - only include it if you want to use the functions below. If you leave it out, none of the classes or factory functions above are affected. The helpers also register four custom audio channels on load (`music_dsp_alt`, `sfx1`, `sfx2`, `sfx3`) which some of these functions depend on.

### `resolve_audio(track)`
Safely unwraps any DSP object into something playable. Calls `.get()` on Lazy objects, and passes `AudioData` or plain strings through unchanged. Useful when writing your own wrapper functions that need to accept any mix of processed and unprocessed audio.

```renpy
$ audio = resolve_audio(lazy_bgm)   # calls .get() if needed
renpy.music.play(audio, channel="music")
```

### `play_sfx(sfx1=None, sfx2=None, sfx3=None, delay1=0.0, delay2=0.0, delay3=0.0)`
Plays up to three SFX simultaneously across the dedicated `sfx1`, `sfx2`, and `sfx3` channels. Each sound can have an independent delay (in seconds) before it starts, using a queued silence for precision. Accepts strings, `AudioData`, or Lazy objects.

```renpy
# Two overlapping SFX, the second starting 0.3s after the first
$ play_sfx(sfx_impact, sfx_debris, delay2=0.3)

# Single sound on sfx1 with no delay
$ play_sfx(sfx_click)
```

### `play_bgm(track, track_loop=None, fadein=0.0, channel="music")`
Plays a BGM track with an optional seamless intro-then-loop handoff. When `track_loop` is provided, `track` plays once and then `track_loop` is queued to loop forever - useful for BGMs that have a non-repeating intro section. Both arguments accept strings, `AudioData`, or Lazy objects.

If the target channel is currently paused, a warning is written to `renpy.log`.

```renpy
# Standard looping BGM with a 1-second fade-in
$ play_bgm("audio/theme.ogg", fadein=1.0)

# Intro plays once, then the loop section repeats
$ play_bgm("audio/theme_intro.ogg", track_loop="audio/theme_loop.ogg")

# With a DSP-processed track
$ play_bgm(bgm_hall.get(), fadein=0.5)
```

### `pause_bgm(channel="music", fadeout=True, delay=0.5)`
Temporarily pauses the BGM on the given channel. When `fadeout=True`, fades the volume to zero over `delay` seconds before pausing, so the transition isn't a hard cut. To play a different track while the original is paused, use a different channel - Ren'Py's pause state is per-channel.

```renpy
$ pause_bgm()                          # fade out then pause
$ pause_bgm(fadeout=False)             # instant pause, no fade
$ pause_bgm(channel="music_dsp_alt")   # pause the secondary music channel
```

### `restore_bgm(channel="music", fadein=True, delay=0.5)`
Resumes a paused BGM. When `fadein=True`, fades volume back to the user's current mixer volume (read from `preferences`) over `delay` seconds, so the return feels natural rather than abrupt. Falls back to full volume if the mixer value can't be read.

```renpy
$ restore_bgm()                   # unpause with fade-in
$ restore_bgm(fadein=False)       # instant resume, no fade
```

### `stop_channel(channel=None, fadeout=None)`
Stops a custom channel cleanly. `fadeout` is passed directly to `renpy.music.stop()` - use a float (seconds) for a fade, or `None` for an instant stop. Primarily useful for stopping `sfx1`/`sfx2`/`sfx3` or `music_dsp_alt` when you need explicit channel control.

```renpy
$ stop_channel("sfx2", fadeout=0.3)
$ stop_channel("music_dsp_alt")
```

### `play_at_speed(audio_new, factor, loop=True, fadein_time=0.2, fadeout_time=0.2, main_channel="music", alt_channel="music_dsp_alt")`
Cross-fades from the currently playing track on `main_channel` to a speed-shifted version on `alt_channel`, attempting to sync playback position. The position conversion is `new_pos = current_pos * factor`.

**Important caveat:** position sync only works when `audio_new` is a plain file path string. If it is an `AudioData` or DSP object, Ren'Py's `<from>/<loop>` tags cannot be applied and the new track starts from 0.0s instead. If seamless sync matters, export the speed-shifted version as a separate file and pass that path as a string.

To switch back to the original speed, swap `main_channel` and `alt_channel` and pass the inverse factor.

```renpy
init python:
    bgm_normal = "audio/bgm.ogg"
    bgm_fast   = AudioSpeed("audio/bgm.ogg", 1.25)

label tense_scene:
    # Speed up: cross-fade to the fast version
    $ play_at_speed(bgm_fast, 1.25)
    # ... scene plays ...
    # Slow back down: swap channels, invert factor
    $ play_at_speed(bgm_normal, 1.0 / 1.25, main_channel="music_dsp_alt", alt_channel="music")
```

### Registered Channels (from `01_audiodsp_helpers.rpy`)

The helpers file registers these channels during `init python`. They are only available if the helpers file is included:

| Channel | Mixer | Loops | Purpose |
|---------|-------|-------|---------|
| `music_dsp_alt` | `music` | Yes | Secondary music channel for `play_at_speed` cross-fades |
| `sfx1` | `sfx` | No | First dedicated SFX slot for `play_sfx` |
| `sfx2` | `sfx` | No | Second dedicated SFX slot for `play_sfx` |
| `sfx3` | `sfx` | No | Third dedicated SFX slot for `play_sfx` |

All four use `tight=True`, meaning Ren'Py will not insert automatic gaps between queued audio on those channels.

---

## Requirements & Limitations
- **Python:** Standard library only (`io`, `wave`, `array`, `math`, `cmath`, `threading`)
- **Native Support:** Ships with `audiodsp` DLL for OGG/MP3/FLAC decoding and accelerated effects. This has platform limitations (Web probably doesn't work with it).
- **Pure Python Fallback:** 16-bit WAV only (mono + stereo). _Multiple channels above stereo was not tested._ Performance scales linearly with length.
- **Native-Only Effect(s):** `FormantShift` requires the compiled `audiodsp` library (no pure-Python fallback, due to phase-locking peak tracking requirements). All other effects have a pure-Python WAV fallback.
- **`StereoImager` on mono input:** passes through unchanged (both the native path and the Python fallback).
- **Ren'Py Compatibility:** All outputs are valid `AudioData` instances. Works with `play`, `queue`, `renpy.music.play()`, and custom channel setups.
- **Memory:** Processed audio is cached per `(path, params)` hash. Long/heavy chains may increase RAM usage. (The increased RAM usage could be a deal-breaker for low-end PCs/mobiles/tablets.)
- **Processing issues:** There may potentially be slow performance or lagging until the processing finishes (with background loading), and potential "jittery" audio playback (even if only for a moment).
- **Speed differences:** Pure Python can be a lot slower than the C compiled library for longer audio files - and the more files you have, the more the load time adds up at init, even if Lazy loaded (that doesn't prevent the game hanging if the resource you need is loaded quickly from a saved file).

## Eager vs. Lazy classes

**Eager classes:** more files means linearly more time. Each class call in `init python` or a label blocks the startup thread until that file is fully decoded, processed, and cached. Ten 10-second files requires 10x the cost of one. There is no parallelism in Ren'Py's init phase, so this is strictly additive. This is why the lazy classes were added - if you must manipulate dozens of audio files, that's the more suitable option, to defer processing them later in the background, otherwise your game will never get to boot for solid minutes, if not longer.

**Lazy classes:** may prevent the game stalling with `.load_threaded()`, but longer audio or multiple requests at once will make the game laggy. Also, if you immediately use `.get()` without `.load_threaded()` first, the game will stall until the audio gets loaded during gameplay. This is a very jarring experience for the player, so you should always preload them first. Put these audio preprocessing calls in `label splashscreen`, so the player sees a loading screen until then, where you may also say "Preparing audio..." or a similar message. For many audio files, you may use a progressbar as well. If there is no splashscreen, use `label before_main_menu` or simply accept the pre-window delay for small SFX.

> **Error handling:** If a background thread raised an exception during processing, `.get()` will re-raise it rather than returning broken or silent audio. Wrap `.get()` in a try/except if you need graceful degradation (e.g. falling back to the unprocessed file path).
> ```renpy
> $ try:
> $     bgm = lazy_bgm.get()
> $ except Exception as e:
> $     renpy.log("[audiodsp] Failed to load processed BGM: {}".format(e))
> $     bgm = "audio/bgm.ogg"  # fall back to original
> play music bgm
> ```

In summary, for numerous files (or files that load/process very slowly): use the *Lazy* classes. And load the shortest/most quickly loading audio files with the *Eager* classes, if they process fast - until the time required to wait at boot is still not drastic. A decent rule of thumb is: for the most important audio alterations or SFX, use *Eager* (if possible and they aren't very long in duration), and the rest with *Lazy*.

## Tips / Reminders
1. Use `define audio.xxx = "path/file.ext"` to keep the script clean.
2. Pair Lazy classes with `label splashscreen` and progress bars for professional loading UX - or at `label before_main_menu` (if no splash screen) for audio that can load rather quickly.
   ```renpy
   label splashscreen:
       $ lazy_bgm = LazyAudioReverb("audio/bgm.ogg", decay_time_ms=4000.0)
       $ lazy_bgm.load_threaded()
       # Optionally display some loading text or progress bar
       $ renpy.pause(0.5) # yield to thread
       return
   ```
3. For BGMs with intros + loops, split files externally and use `play music intro; queue music loop loop` instead of DSP slicing.
4. Chain effects sparingly. Each pass regenerates PCM data, increasing CPU/RAM cost.
5. **Use `audio_alter()` for rapid prototyping**:
   ```renpy
   $ test_sfx = audio_alter("audio/click.wav", "tremolo", rate_hz=8.0, depth=0.4)
   play sound test_sfx
   ```
6. Use `Dither` as the absolute final step in any offline bake chain to clean up quantization artifacts from `Lofi`, `EQ`, or resampling.
7. **Memory vs CPU**: Long chains increase RAM (processed PCM is held). If you hit memory limits, break chains into separate files or use `Lazy` to process on-demand and discard raw bytes after `.get()`.
8. Test on the target platform. The native DLL dramatically outperforms pure Python on stretch/pitch/formant shift effects.
9. If possible, try to optimize your loading process assuming that the DSP library is unavailable, as it is quite platform-dependent (make it intentionally not available for testing) and test how you fare with only the Python performance - you will learn which effects take longer or slower to apply on what kind of audio files.
10. **Use `save_path` during development to pre-bake heavy effects.** Process once with DSP, save as WAV, then ship the WAV and skip all processing in production. This is the recommended strategy for phase vocoder effects (`Stretch`/`Pitch`/`FormantShift`) which are too slow for runtime use (or generate them using a library like [Rubber Band](https://breakfastquay.com/rubberband/)).
