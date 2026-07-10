##############################################################################
# 01_audiodsp_eager.rpy
# Contains: The Eager audio classes
# You should use these over their "Lazy" variants,
# unless you specifically need deferred background processing.
##############################################################################

init -1300 python:

    # ------------------------------------------------------------------
    # EAGER classes
    # ------------------------------------------------------------------

    class AudioSpeed(renpy.audio.audio.AudioData):
        """Resample a WAV to change speed (and pitch). Builds immediately."""
        _cache = {}
        _cache_lock = threading.Lock()

        @classmethod
        def _build_wav_bytes(cls, file_bytes, factor=1.0):
            """
            Process raw file bytes into WAV bytes.
            Native path accepts any format; pure-Python fallback requires WAV input.
            """
            wav_bytes = _native_speed(file_bytes, float(factor))
            if wav_bytes is not None:
                return wav_bytes

            # Pure-Python fallback (WAV only)
            pcm_bytes, rate, n_channels, _ = _read_wav_raw_from_bytes(file_bytes)
            data, n_ch = _wav_data_from_bytes(pcm_bytes, n_channels)
            altered = _process_channels(data, _speedx_mono, factor)
            return _wav_write(altered, rate, n_ch)

        def __new__(cls, path, factor, save_path=None, overwrite=False):
            key = (path, float(factor))
            with cls._cache_lock:
                if key in cls._cache:
                    return cls._cache[key]

            try:
                file_bytes = renpy.exports.file(path).read()
            except Exception:
                with open(path, "rb") as f:
                    file_bytes = f.read()

            wav_bytes = _build_with_fallback(
                path, file_bytes, cls, factor=factor)

            if save_path:
                _try_save_processed_wav(wav_bytes, save_path, overwrite)

            label = "AudioSpeed({},{})".format(path, factor)
            instance = renpy.audio.audio.AudioData.__new__(cls, wav_bytes, label)
            instance._key = key
            instance._path = path
            instance._factor = float(factor)
            with cls._cache_lock:
                cls._cache[key] = instance
            return instance

        def __init__(self, path, factor, save_path=None, overwrite=False):
            # Swallow the extra args here so Python doesn't forward them to AudioData.__init__
            pass

        def __repr__(self):
            return "AudioSpeed({!r}, {})".format(self._path, self._factor)

        @property
        def audio_data(self):
            return self


    class AudioStretch(renpy.audio.audio.AudioData):
        """Time-stretch a WAV without changing pitch. Builds immediately."""
        _cache = {}
        _cache_lock = threading.Lock()

        @classmethod
        def _build_wav_bytes(cls, file_bytes, factor, window_size=2**13, h=2**11):
            try:
                import audiodsp as _nd
                if _nd.available():
                    # Need to decode to PCM first, then call stretch
                    rate, n_ch, pcm = _nd.decode_to_pcm(file_bytes, 1.0)
                    n_frames = len(pcm) // (n_ch * 2)
                    stretched_pcm, out_frames = _nd.stretch_pcm(pcm, n_frames, n_ch, rate, float(factor))
                    buf = io.BytesIO()
                    with wave.open(buf, "wb") as wf:
                        wf.setnchannels(n_ch)
                        wf.setsampwidth(2)
                        wf.setframerate(rate)
                        wf.writeframes(stretched_pcm)
                    buf.seek(0)
                    return buf.read()
            except Exception:
                pass

            # Pure-Python fallback (WAV only)
            pcm_bytes, rate, n_channels, _ = _read_wav_raw_from_bytes(file_bytes)
            data, n_ch = _wav_data_from_bytes(pcm_bytes, n_channels)
            altered = _process_channels(data, _stretch_mono, factor, window_size, h)
            return _wav_write(altered, rate, n_ch)

        def __new__(cls, path, factor, window_size=2**13, h=2**11, save_path=None, overwrite=False):
            key = (path, float(factor), window_size, h)
            with cls._cache_lock:
                if key in cls._cache:
                    return cls._cache[key]

            try:
                file_bytes = renpy.exports.file(path).read()
            except Exception:
                with open(path, "rb") as f:
                    file_bytes = f.read()

            wav_bytes = _build_with_fallback(path, file_bytes, cls, factor=factor, window_size=window_size, h=h)

            if save_path:
                _try_save_processed_wav(wav_bytes, save_path, overwrite)

            label = "AudioStretch({},{})".format(path, factor)
            instance = renpy.audio.audio.AudioData.__new__(cls, wav_bytes, label)
            instance._key = key
            instance._path = path
            instance._factor = float(factor)
            instance._window_size = window_size
            instance._h = h
            with cls._cache_lock:
                cls._cache[key] = instance
            return instance

        def __init__(self, path, factor, window_size=2**13, h=2**11, save_path=None, overwrite=False):
            pass

        def __repr__(self):
            return "AudioStretch({!r}, {})".format(self._path, self._factor)

        @property
        def audio_data(self):
            return self


    class AudioPitch(renpy.audio.audio.AudioData):
        """Pitch-shift a WAV without changing duration. Builds immediately."""
        _cache = {}
        _cache_lock = threading.Lock()

        @classmethod
        def _build_wav_bytes(cls, file_bytes, semitones, window_size=2**13, h=2**11):
            try:
                import audiodsp as _nd
                if _nd.available():
                    rate, n_ch, pcm = _nd.decode_to_pcm(file_bytes, 1.0)
                    n_frames = len(pcm) // (n_ch * 2)
                    shifted_pcm, out_frames, out_rate = _nd.pitchshift_pcm(pcm, n_frames, n_ch, rate, float(semitones))
                    buf = io.BytesIO()
                    with wave.open(buf, "wb") as wf:
                        wf.setnchannels(n_ch)
                        wf.setsampwidth(2)
                        wf.setframerate(rate)  # Keep original rate
                        wf.writeframes(shifted_pcm)
                    buf.seek(0)
                    return buf.read()
            except Exception:
                pass

            # Pure-Python fallback (WAV only)
            pcm_bytes, rate, n_channels, _ = _read_wav_raw_from_bytes(file_bytes)
            data, n_ch = _wav_data_from_bytes(pcm_bytes, n_channels)
            factor = 2.0 ** (semitones / 12.0)

            def _pitch_shift_mono(arr):
                stretched = _stretch_mono(arr, 1.0 / factor, window_size, h)
                trimmed = stretched[window_size:]
                return _speedx_mono(trimmed, factor)

            altered = _process_channels(data, _pitch_shift_mono)
            return _wav_write(altered, rate, n_ch)

        def __new__(cls, path, semitones, window_size=2**13, h=2**11, save_path=None, overwrite=False):
            key = (path, float(semitones), window_size, h)
            with cls._cache_lock:
                if key in cls._cache:
                    return cls._cache[key]

            try:
                file_bytes = renpy.exports.file(path).read()
            except Exception:
                with open(path, "rb") as f:
                    file_bytes = f.read()

            wav_bytes = _build_with_fallback(path, file_bytes, cls, semitones=semitones, window_size=window_size, h=h)

            if save_path:
                _try_save_processed_wav(wav_bytes, save_path, overwrite)

            label = "AudioPitch({},{:+}st)".format(path, semitones)
            instance = renpy.audio.audio.AudioData.__new__(cls, wav_bytes, label)
            instance._key = key
            instance._path = path
            instance._semitones = float(semitones)
            instance._window_size = window_size
            instance._h = h
            with cls._cache_lock:
                cls._cache[key] = instance
            return instance

        def __init__(self, path, semitones, window_size=2**13, h=2**11, save_path=None, overwrite=False):
            pass

        def __repr__(self):
            return "AudioPitch({!r}, {:+} semitones)".format(self._path, self._semitones)

        @property
        def audio_data(self):
            return self


    class AudioFormantShift(renpy.audio.audio.AudioData):
        """Pitch shift preserving vocal formants (native only)."""
        _cache = {}
        _cache_lock = threading.Lock()

        @classmethod
        def _build_wav_bytes(cls, file_bytes, semitones):
            try:
                import audiodsp as _nd
                if _nd.available():
                    rate, n_ch, pcm = _nd.decode_to_pcm(file_bytes, 1.0)
                    n_frames = len(pcm) // (n_ch * 2)
                    pcm_out, out_frames, out_rate = _nd.formant_shift_pcm(pcm, n_frames, n_ch, rate, float(semitones))
                    buf = io.BytesIO()
                    with wave.open(buf, "wb") as wf:
                        wf.setnchannels(n_ch)
                        wf.setsampwidth(2)
                        wf.setframerate(out_rate)
                        wf.writeframes(pcm_out)
                    buf.seek(0)
                    return buf.read()
            except Exception:
                pass
            raise ValueError("AudioFormantShift requires the native audiodsp library. Pure-Python fallback unavailable.")

        def __new__(cls, path, semitones, save_path=None, overwrite=False):
            key = (path, float(semitones))
            with cls._cache_lock:
                if key in cls._cache:
                    return cls._cache[key]

            try:
                file_bytes = renpy.exports.file(path).read()
            except Exception:
                with open(path, "rb") as f:
                    file_bytes = f.read()

            wav_bytes = _build_with_fallback(path, file_bytes, cls, semitones=semitones)

            if save_path:
                _try_save_processed_wav(wav_bytes, save_path, overwrite)

            label = "AudioFormantShift({},{:+}st)".format(path, semitones)
            instance = renpy.audio.audio.AudioData.__new__(cls, wav_bytes, label)
            instance._key = key
            instance._path = path
            instance._semitones = float(semitones)
            with cls._cache_lock:
                cls._cache[key] = instance
            return instance

        def __init__(self, path, semitones, save_path=None, overwrite=False):
            pass

        def __repr__(self):
            return "AudioFormantShift({!r}, {:+} semitones)".format(self._path, self._semitones)

        @property
        def audio_data(self):
            return self


    class AudioLofi(renpy.audio.audio.AudioData):
        """
        Apply bitcrushing and/or sample-rate reduction for a lo-fi/chiptune effect.
        Requires the native audiodsp library - no pure-Python fallback.

        Parameters
        ----------
        path: str          -> audio file path (any format the native lib supports)
        bit_depth: int     -> target bit depth 2-16 (16 = no change, 4 = heavy crunch)
        rate_divisor: int  -> sample-rate decimation (1 = no change, 4 = quarter rate)

        Usage
        -----
            init python:
                sfx_lofi = AudioLofi('audio/sfx.ogg', bit_depth=6, rate_divisor=4)

            label chiptune_scene:
                play sound sfx_lofi
        """
        _cache = {}
        _cache_lock = threading.Lock()

        @classmethod
        def _build_wav_bytes(cls, file_bytes, bit_depth=8, rate_divisor=4):
            try:
                import audiodsp as _nd
                if _nd.available():
                    rate, n_ch, pcm = _nd.decode_to_pcm(file_bytes, 1.0)
                    n_frames = len(pcm) // (n_ch * 2)
                    pcm = _nd.apply_lofi(pcm, n_frames, n_ch, int(bit_depth), int(rate_divisor))
                    buf = io.BytesIO()
                    with wave.open(buf, "wb") as wf:
                        wf.setnchannels(n_ch)
                        wf.setsampwidth(2)
                        wf.setframerate(rate)
                        wf.writeframes(pcm)
                    buf.seek(0)
                    return buf.read()
            except Exception:
                pass

            # Pure-Python fallback (WAV only)
            pcm_bytes, rate, n_channels, _ = _read_wav_raw_from_bytes(file_bytes)
            data, n_ch = _wav_data_from_bytes(pcm_bytes, n_channels)
            altered = _process_channels(data, _lofi_mono, int(bit_depth), int(rate_divisor))
            return _wav_write(altered, rate, n_ch)

        def __new__(cls, path, bit_depth=8, rate_divisor=4, save_path=None, overwrite=False):
            key = (path, int(bit_depth), int(rate_divisor))
            with cls._cache_lock:
                if key in cls._cache:
                    return cls._cache[key]

            try:
                file_bytes = renpy.exports.file(path).read()
            except Exception:
                with open(path, "rb") as f:
                    file_bytes = f.read()

            wav_bytes = _build_with_fallback(path, file_bytes, cls, bit_depth=bit_depth, rate_divisor=rate_divisor)

            if save_path:
                _try_save_processed_wav(wav_bytes, save_path, overwrite)

            label = "AudioLofi({},bd={},rd={})".format(path, bit_depth, rate_divisor)
            instance = renpy.audio.audio.AudioData.__new__(cls, wav_bytes, label)
            instance._key = key
            instance._path = path
            instance._bit_depth = int(bit_depth)
            instance._rate_divisor = int(rate_divisor)
            with cls._cache_lock:
                cls._cache[key] = instance
            return instance

        def __init__(self, path, bit_depth=8, rate_divisor=4, save_path=None, overwrite=False):
            pass

        def __repr__(self):
            return "AudioLofi({!r}, bit_depth={}, rate_divisor={})".format(self._path, self._bit_depth, self._rate_divisor)

        @property
        def audio_data(self):
            return self


    class AudioTremolo(renpy.audio.audio.AudioData):
        """
        Apply a tremolo (amplitude modulation) effect to an audio file.
        Requires the native audiodsp library - no pure-Python fallback.

        Parameters
        ----------
        path: str        -> audio file path (any format the native lib supports)
        rate_hz: float   -> tremolo speed in Hz (e.g. 5.0 = 5 cycles per second)
        depth: float     -> modulation depth 0.0-1.0
                            0.0 = no effect, 1.0 = amplitude drops to zero at trough
        waveshape: int      -> waveform shape
                            0 = sine (smooth, default)
                            1 = triangle (slightly harder)
                            2 = square (abrupt on/off)

        Usage
        -----
            init python:
                sfx_trem = AudioTremolo('audio/drone.ogg', rate_hz=6.0, depth=0.7)
                rain_trem = AudioTremolo('audio/rain.wav', rate_hz=2.0, depth=0.3, waveshape=1)

            label eerie_scene:
                play sound sfx_trem loop
        """
        _cache = {}
        _cache_lock = threading.Lock()

        @classmethod
        def _build_wav_bytes(cls, file_bytes, rate_hz=5.0, depth=0.5, waveshape=0):
            try:
                import audiodsp as _nd
                if _nd.available():
                    rate, n_ch, pcm = _nd.decode_to_pcm(file_bytes, 1.0)
                    n_frames = len(pcm) // (n_ch * 2)
                    pcm = _nd.apply_tremolo(pcm, n_frames, n_ch, rate, float(rate_hz), float(depth), int(waveshape))
                    buf = io.BytesIO()
                    with wave.open(buf, "wb") as wf:
                        wf.setnchannels(n_ch)
                        wf.setsampwidth(2)
                        wf.setframerate(rate)
                        wf.writeframes(pcm)
                    buf.seek(0)
                    return buf.read()
            except Exception:
                pass

            pcm_bytes, rate, n_channels, _ = _read_wav_raw_from_bytes(file_bytes)
            data, n_ch = _wav_data_from_bytes(pcm_bytes, n_channels)
            altered = _process_channels(data, _tremolo_mono, rate, float(rate_hz), float(depth), int(waveshape))
            return _wav_write(altered, rate, n_ch)

        def __new__(cls, path, rate_hz=5.0, depth=0.5, waveshape=0, save_path=None, overwrite=False):
            key = (path, float(rate_hz), float(depth), int(waveshape))
            with cls._cache_lock:
                if key in cls._cache:
                    return cls._cache[key]

            try:
                file_bytes = renpy.exports.file(path).read()
            except Exception:
                with open(path, "rb") as f:
                    file_bytes = f.read()

            wav_bytes = _build_with_fallback(path, file_bytes, cls, rate_hz=rate_hz, depth=depth, waveshape=waveshape)

            if save_path:
                _try_save_processed_wav(wav_bytes, save_path, overwrite)

            label = "AudioTremolo({},rate={},depth={},waveshape={})".format(path, rate_hz, depth, waveshape)
            instance = renpy.audio.audio.AudioData.__new__(cls, wav_bytes, label)
            instance._key = key
            instance._path = path
            instance._rate_hz = float(rate_hz)
            instance._depth = float(depth)
            instance._waveshape = int(waveshape)
            with cls._cache_lock:
                cls._cache[key] = instance
            return instance

        def __init__(self, path, rate_hz=5.0, depth=0.5, waveshape=0, save_path=None, overwrite=False):
            pass

        def __repr__(self):
            return "AudioTremolo({!r}, rate_hz={}, depth={}, waveshape={})".format(self._path, self._rate_hz, self._depth, self._waveshape)

        @property
        def audio_data(self):
            return self


    class AudioFlanger(renpy.audio.audio.AudioData):
        _cache = {}
        _cache_lock = threading.Lock()

        @classmethod
        def _build_wav_bytes(cls, file_bytes, rate_hz=0.5, depth_ms=5.0, feedback=0.5, manual_ms=1.0, mix=0.5):
            """
            Process raw file bytes into WAV bytes.
            Native path accepts any format; pure-Python fallback requires WAV input.
            """
            try:
                import audiodsp as _nd
                if _nd.available():
                    rate, n_ch, pcm = _nd.decode_to_pcm(file_bytes, 1.0)
                    n_frames = len(pcm) // (n_ch * 2)
                    pcm = _nd.apply_flanger(
                        pcm, n_frames, n_ch, rate,
                        float(rate_hz), float(depth_ms),
                        float(feedback), float(manual_ms), float(mix))
                    buf = io.BytesIO()
                    with wave.open(buf, "wb") as wf:
                        wf.setnchannels(n_ch)
                        wf.setsampwidth(2)
                        wf.setframerate(rate)
                        wf.writeframes(pcm)
                    buf.seek(0)
                    return buf.read()
            except Exception:
                pass

            # Pure-Python fallback (WAV only)
            pcm_bytes, rate, n_channels, _ = _read_wav_raw_from_bytes(file_bytes)
            data, n_ch = _wav_data_from_bytes(pcm_bytes, n_channels)
            altered = _process_channels(data, _flanger_mono, rate, float(rate_hz), float(depth_ms), float(feedback), float(manual_ms), float(mix))
            return _wav_write(altered, rate, n_ch)

        def __new__(cls, path, rate_hz=0.5, depth_ms=5.0, feedback=0.5, manual_ms=1.0, mix=0.5, save_path=None, overwrite=False):
            key = (path, float(rate_hz), float(depth_ms),
                   float(feedback), float(manual_ms), float(mix))
            with cls._cache_lock:
                if key in cls._cache:
                    return cls._cache[key]

            try:
                file_bytes = renpy.exports.file(path).read()
            except Exception:
                with open(path, "rb") as f:
                    file_bytes = f.read()

            wav_bytes = _build_with_fallback(path, file_bytes, cls, rate_hz=rate_hz, depth_ms=depth_ms, feedback=feedback, manual_ms=manual_ms, mix=mix)

            if save_path:
                _try_save_processed_wav(wav_bytes, save_path, overwrite)

            label = "AudioFlanger({})".format(path)
            instance = renpy.audio.audio.AudioData.__new__(cls, wav_bytes, label)
            instance._key = key
            instance._path = path
            instance._rate_hz = float(rate_hz)
            instance._depth_ms = float(depth_ms)
            instance._feedback = float(feedback)
            instance._manual_ms = float(manual_ms)
            instance._mix = float(mix)
            with cls._cache_lock:
                cls._cache[key] = instance
            return instance

        def __init__(self, path, rate_hz=0.5, depth_ms=5.0, feedback=0.5, manual_ms=1.0, mix=0.5, save_path=None, overwrite=False):
            pass

        def __repr__(self):
            return ("AudioFlanger({!r}, rate_hz={}, depth_ms={}, "
                    "feedback={}, manual_ms={}, mix={})").format(self._path, self._rate_hz, self._depth_ms, self._feedback, self._manual_ms, self._mix)

        @property
        def audio_data(self):
            return self


    class AudioChorus(renpy.audio.audio.AudioData):
        """
        Apply a chorus effect to an audio file.
        Native path accepts any format; pure-Python fallback requires WAV.
        """
        _cache = {}
        _cache_lock = threading.Lock()

        @classmethod
        def _build_wav_bytes(cls, file_bytes, rate_hz=0.5, depth_ms=5.0, manual_ms=25.0, mix=0.5, voices=3):
            try:
                import audiodsp as _nd
                if _nd.available():
                    rate, n_ch, pcm = _nd.decode_to_pcm(file_bytes, 1.0)
                    n_frames = len(pcm) // (n_ch * 2)
                    pcm = _nd.apply_chorus(pcm, n_frames, n_ch, rate, float(rate_hz), float(depth_ms), float(manual_ms), float(mix), int(voices))
                    buf = io.BytesIO()
                    with wave.open(buf, "wb") as wf:
                        wf.setnchannels(n_ch)
                        wf.setsampwidth(2)
                        wf.setframerate(rate)
                        wf.writeframes(pcm)
                    buf.seek(0)
                    return buf.read()
            except Exception:
                pass

            pcm_bytes, rate, n_channels, _ = _read_wav_raw_from_bytes(file_bytes)
            data, n_ch = _wav_data_from_bytes(pcm_bytes, n_channels)
            altered = _process_channels(data, _chorus_mono, rate, float(rate_hz), float(depth_ms), float(manual_ms), float(mix), int(voices))
            return _wav_write(altered, rate, n_ch)

        def __new__(cls, path, rate_hz=0.5, depth_ms=5.0, manual_ms=25.0, mix=0.5, voices=3, save_path=None, overwrite=False):
            key = (path, float(rate_hz), float(depth_ms), float(manual_ms), float(mix), int(voices))
            with cls._cache_lock:
                if key in cls._cache:
                    return cls._cache[key]

            try:
                file_bytes = renpy.exports.file(path).read()
            except Exception:
                with open(path, "rb") as f:
                    file_bytes = f.read()

            wav_bytes = _build_with_fallback(path, file_bytes, cls, rate_hz=rate_hz, depth_ms=depth_ms, manual_ms=manual_ms, mix=mix, voices=voices)

            if save_path:
                _try_save_processed_wav(wav_bytes, save_path, overwrite)

            label = "AudioChorus({})".format(path)
            instance = renpy.audio.audio.AudioData.__new__(cls, wav_bytes, label)
            instance._key = key
            instance._path = path
            instance._rate_hz = float(rate_hz)
            instance._depth_ms = float(depth_ms)
            instance._manual_ms = float(manual_ms)
            instance._mix = float(mix)
            instance._voices = int(voices)
            with cls._cache_lock:
                cls._cache[key] = instance
            return instance

        def __init__(self, path, rate_hz=0.5, depth_ms=5.0, manual_ms=25.0, mix=0.5, voices=3, save_path=None, overwrite=False):
            pass

        def __repr__(self):
            return ("AudioChorus({!r}, rate_hz={}, depth_ms={}, "
                    "manual_ms={}, mix={}, voices={})").format(self._path, self._rate_hz, self._depth_ms, self._manual_ms, self._mix, self._voices)

        @property
        def audio_data(self):
            return self


    class AudioCompressor(renpy.audio.audio.AudioData):
        """
        Dynamic range compressor / expander.
        Native path accepts any format; pure-Python fallback requires WAV.

        ratio >= 1.0: compression (e.g. 4.0 = 4:1)
        ratio <  1.0: expansion / gating (e.g. 0.25 = 1:4 expand)
        """
        _cache = {}
        _cache_lock = threading.Lock()

        @classmethod
        def _build_wav_bytes(cls, file_bytes, threshold_db=-20.0, ratio=4.0, attack_ms=10.0, release_ms=100.0, makeup_gain_db=0.0, knee_width_db=0.0):
            try:
                import audiodsp as _nd
                if _nd.available():
                    rate, n_ch, pcm = _nd.decode_to_pcm(file_bytes, 1.0)
                    n_frames = len(pcm) // (n_ch * 2)
                    pcm = _nd.apply_compressor(
                        pcm, n_frames, n_ch, rate,
                        float(threshold_db), float(ratio),
                        float(attack_ms), float(release_ms),
                        float(makeup_gain_db), float(knee_width_db))
                    buf = io.BytesIO()
                    with wave.open(buf, "wb") as wf:
                        wf.setnchannels(n_ch)
                        wf.setsampwidth(2)
                        wf.setframerate(rate)
                        wf.writeframes(pcm)
                    buf.seek(0)
                    return buf.read()
            except Exception:
                pass

            pcm_bytes, rate, n_channels, _ = _read_wav_raw_from_bytes(file_bytes)
            data, n_ch = _wav_data_from_bytes(pcm_bytes, n_channels)
            altered = _process_channels(data, _compressor_mono, rate, float(threshold_db), float(ratio), float(attack_ms), float(release_ms), float(makeup_gain_db), float(knee_width_db))
            return _wav_write(altered, rate, n_ch)

        def __new__(cls, path, threshold_db=-20.0, ratio=4.0, attack_ms=10.0, release_ms=100.0, makeup_gain_db=0.0, knee_width_db=0.0, save_path=None, overwrite=False):
            key = (path, float(threshold_db), float(ratio), float(attack_ms), float(release_ms), float(makeup_gain_db), float(knee_width_db))
            with cls._cache_lock:
                if key in cls._cache:
                    return cls._cache[key]

            try:
                file_bytes = renpy.exports.file(path).read()
            except Exception:
                with open(path, "rb") as f:
                    file_bytes = f.read()

            wav_bytes = _build_with_fallback(path, file_bytes, cls, threshold_db=threshold_db, ratio=ratio, attack_ms=attack_ms, release_ms=release_ms, makeup_gain_db=makeup_gain_db, knee_width_db=knee_width_db)

            if save_path:
                _try_save_processed_wav(wav_bytes, save_path, overwrite)

            label = "AudioCompressor({})".format(path)
            instance = renpy.audio.audio.AudioData.__new__(cls, wav_bytes, label)
            instance._key = key
            instance._path = path
            instance._threshold_db = float(threshold_db)
            instance._ratio = float(ratio)
            instance._attack_ms = float(attack_ms)
            instance._release_ms = float(release_ms)
            instance._makeup_gain_db = float(makeup_gain_db)
            instance._knee_width_db = float(knee_width_db)
            with cls._cache_lock:
                cls._cache[key] = instance
            return instance

        def __init__(self, path, threshold_db=-20.0, ratio=4.0, attack_ms=10.0, release_ms=100.0, makeup_gain_db=0.0, knee_width_db=0.0, save_path=None, overwrite=False):
            pass

        def __repr__(self):
            return ("AudioCompressor({!r}, threshold_db={}, ratio={}, "
                    "attack_ms={}, release_ms={}, makeup_gain_db={}, knee_width_db={})").format(self._path, self._threshold_db, self._ratio, self._attack_ms, self._release_ms, self._makeup_gain_db, self._knee_width_db)

        @property
        def audio_data(self):
            return self


    class AudioOverdrive(renpy.audio.audio.AudioData):
        """
        Overdrive / saturation / distortion.
        Native path accepts any format; pure-Python fallback requires WAV.

        drive: input gain (1.0 = unity, 5.0 = heavy)
        character: 0.0 = soft/tanh (warm tube), 1.0 = hard clip (digital fuzz)
        mix: dry/wet mix 0.0-1.0
        """
        _cache = {}
        _cache_lock = threading.Lock()

        @classmethod
        def _build_wav_bytes(cls, file_bytes, drive=1.0, character=0.0, mix=0.5):
            try:
                import audiodsp as _nd
                if _nd.available():
                    rate, n_ch, pcm = _nd.decode_to_pcm(file_bytes, 1.0)
                    n_frames = len(pcm) // (n_ch * 2)
                    pcm = _nd.apply_overdrive(pcm, n_frames, n_ch, float(drive), float(character), float(mix))
                    buf = io.BytesIO()
                    with wave.open(buf, "wb") as wf:
                        wf.setnchannels(n_ch)
                        wf.setsampwidth(2)
                        wf.setframerate(rate)
                        wf.writeframes(pcm)
                    buf.seek(0)
                    return buf.read()
            except Exception:
                pass

            pcm_bytes, rate, n_channels, _ = _read_wav_raw_from_bytes(file_bytes)
            data, n_ch = _wav_data_from_bytes(pcm_bytes, n_channels)
            altered = _process_channels(data, _overdrive_mono, float(drive), float(character), float(mix))
            return _wav_write(altered, rate, n_ch)

        def __new__(cls, path, drive=1.0, character=0.0, mix=0.5, save_path=None, overwrite=False):
            key = (path, float(drive), float(character), float(mix))
            with cls._cache_lock:
                if key in cls._cache:
                    return cls._cache[key]

            try:
                file_bytes = renpy.exports.file(path).read()
            except Exception:
                with open(path, "rb") as f:
                    file_bytes = f.read()

            wav_bytes = _build_with_fallback(path, file_bytes, cls, drive=drive, character=character, mix=mix)

            if save_path:
                _try_save_processed_wav(wav_bytes, save_path, overwrite)

            label = "AudioOverdrive({})".format(path)
            instance = renpy.audio.audio.AudioData.__new__(cls, wav_bytes, label)
            instance._key = key
            instance._path = path
            instance._drive = float(drive)
            instance._character = float(character)
            instance._mix = float(mix)
            with cls._cache_lock:
                cls._cache[key] = instance
            return instance

        def __init__(self, path, drive=1.0, character=0.0, mix=0.5, save_path=None, overwrite=False):
            pass

        def __repr__(self):
            return ("AudioOverdrive({!r}, drive={}, character={}, mix={})").format(self._path, self._drive, self._character, self._mix)

        @property
        def audio_data(self):
            return self


    class AudioVibrato(renpy.audio.audio.AudioData):
        """
        Pitch vibrato via modulated delay line.
        Native path accepts any format; pure-Python fallback requires WAV.

        rate_hz: LFO speed in Hz (e.g. 5.0 = 5 cycles/sec)
        depth_ms: peak delay deviation in ms (typically 3–10)
        manual_ms: center delay in ms (typically 5–10; prevents zero-delay glitches)
        mix: dry/wet mix 0.0-1.0 (0.0 = dry only, 1.0 = wet only, 0.5 = equal blend)
        """
        _cache = {}
        _cache_lock = threading.Lock()

        @classmethod
        def _build_wav_bytes(cls, file_bytes, rate_hz=5.0, depth_ms=5.0, manual_ms=5.0, mix=0.5):
            try:
                import audiodsp as _nd
                if _nd.available():
                    rate, n_ch, pcm = _nd.decode_to_pcm(file_bytes, 1.0)
                    n_frames = len(pcm) // (n_ch * 2)
                    pcm = _nd.apply_vibrato(pcm, n_frames, n_ch, rate, float(rate_hz), float(depth_ms), float(manual_ms), float(mix))
                    buf = io.BytesIO()
                    with wave.open(buf, "wb") as wf:
                        wf.setnchannels(n_ch)
                        wf.setsampwidth(2)
                        wf.setframerate(rate)
                        wf.writeframes(pcm)
                    buf.seek(0)
                    return buf.read()
            except Exception:
                pass

            pcm_bytes, rate, n_channels, _ = _read_wav_raw_from_bytes(file_bytes)
            data, n_ch = _wav_data_from_bytes(pcm_bytes, n_channels)
            altered = _process_channels(data, _vibrato_mono, rate, float(rate_hz), float(depth_ms), float(manual_ms), float(mix))
            return _wav_write(altered, rate, n_ch)

        def __new__(cls, path, rate_hz=5.0, depth_ms=5.0, manual_ms=5.0, mix=0.5, save_path=None, overwrite=False):
            key = (path, float(rate_hz), float(depth_ms), float(manual_ms), float(mix))
            with cls._cache_lock:
                if key in cls._cache:
                    return cls._cache[key]

            try:
                file_bytes = renpy.exports.file(path).read()
            except Exception:
                with open(path, "rb") as f:
                    file_bytes = f.read()

            wav_bytes = _build_with_fallback(path, file_bytes, cls, rate_hz=rate_hz, depth_ms=depth_ms, manual_ms=manual_ms, mix=mix)

            if save_path:
                _try_save_processed_wav(wav_bytes, save_path, overwrite)

            label = "AudioVibrato({})".format(path)
            instance = renpy.audio.audio.AudioData.__new__(cls, wav_bytes, label)
            instance._key = key
            instance._path = path
            instance._rate_hz = float(rate_hz)
            instance._depth_ms = float(depth_ms)
            instance._manual_ms = float(manual_ms)
            with cls._cache_lock:
                cls._cache[key] = instance
            return instance

        def __init__(self, path, rate_hz=5.0, depth_ms=5.0, manual_ms=5.0, mix=0.5, save_path=None, overwrite=False):
            pass

        def __repr__(self):
            return ("AudioVibrato({!r}, rate_hz={}, depth_ms={}, manual_ms={}, mix={})").format(self._path, self._rate_hz, self._depth_ms, self._manual_ms, self._mix)

        @property
        def audio_data(self):
            return self

    class AudioDelay(renpy.audio.audio.AudioData):
        """
        Delay with feedback and stereo panning.
        Native path accepts any format; pure-Python fallback requires WAV.

        delay_ms: delay time in ms (20-40 = doubling, 40-120 = slapback,
                  300-600 = echo)
        feedback: 0.0-0.99, higher = more repeats
        wet:      wet/dry mix 0.0-1.0
        pan:      wet signal pan -1.0 (left) to 1.0 (right)
                  ignored for mono input
        """
        _cache = {}
        _cache_lock = threading.Lock()

        @classmethod
        def _build_wav_bytes(cls, file_bytes, delay_ms=100.0, feedback=0.3, wet=0.5, pan=0.0):
            try:
                import audiodsp as _nd
                if _nd.available():
                    rate, n_ch, pcm = _nd.decode_to_pcm(file_bytes, 1.0)
                    n_frames = len(pcm) // (n_ch * 2)
                    pcm = _nd.apply_delay(pcm, n_frames, n_ch, rate, float(delay_ms), float(feedback), float(wet), float(pan))
                    buf = io.BytesIO()
                    with wave.open(buf, "wb") as wf:
                        wf.setnchannels(n_ch)
                        wf.setsampwidth(2)
                        wf.setframerate(rate)
                        wf.writeframes(pcm)
                    buf.seek(0)
                    return buf.read()
            except Exception:
                pass

            pcm_bytes, rate, n_channels, _ = _read_wav_raw_from_bytes(file_bytes)
            data, n_ch = _wav_data_from_bytes(pcm_bytes, n_channels)

            wet = max(0.0, min(1.0, wet))
            pan = max(-1.0, min(1.0, pan))

            if n_ch == 1:
                wet_sig = _delay_wet_mono(data, rate, delay_ms, feedback)
                altered = [
                    int(data[i] * (1.0 - wet) + wet_sig[i] * wet)
                    for i in range(len(data))
                ]
            else:
                left = [frame[0] for frame in data]
                right = [frame[1] for frame in data]
                wet_l = _delay_wet_mono(left, rate, delay_ms, feedback)
                wet_r = _delay_wet_mono(right, rate, delay_ms, feedback)

                left_wet_gain = 0.5 - pan / 2.0
                right_wet_gain = 0.5 + pan / 2.0

                altered = []
                for i in range(len(data)):
                    out_l = int(left[i] * (1.0 - wet) + wet_l[i] * wet * left_wet_gain)
                    out_r = int(right[i] * (1.0 - wet) + wet_r[i] * wet * right_wet_gain)
                    altered.append((out_l, out_r))

            return _wav_write(altered, rate, n_ch)

        def __new__(cls, path, delay_ms=100.0, feedback=0.3, wet=0.5, pan=0.0, save_path=None, overwrite=False):
            key = (path, float(delay_ms), float(feedback), float(wet), float(pan))
            with cls._cache_lock:
                if key in cls._cache:
                    return cls._cache[key]

            try:
                file_bytes = renpy.exports.file(path).read()
            except Exception:
                with open(path, "rb") as f:
                    file_bytes = f.read()

            wav_bytes = _build_with_fallback(path, file_bytes, cls, delay_ms=delay_ms, feedback=feedback, wet=wet, pan=pan)

            if save_path:
                _try_save_processed_wav(wav_bytes, save_path, overwrite)

            label = "AudioDelay({})".format(path)
            instance = renpy.audio.audio.AudioData.__new__(cls, wav_bytes, label)
            instance._key = key
            instance._path = path
            instance._delay_ms = float(delay_ms)
            instance._feedback = float(feedback)
            instance._wet = float(wet)
            instance._pan = float(pan)
            with cls._cache_lock:
                cls._cache[key] = instance
            return instance

        def __init__(self, path, delay_ms=100.0, feedback=0.3, wet=0.5, pan=0.0, save_path=None, overwrite=False):
            pass

        def __repr__(self):
            return ("AudioDelay({!r}, delay_ms={}, feedback={}, "
                    "wet={}, pan={})").format(self._path, self._delay_ms, self._feedback, self._wet, self._pan)

        @property
        def audio_data(self):
            return self


    class AudioRingMod(renpy.audio.audio.AudioData):
        """
        Ring modulator - multiply signal by a carrier sine wave.
        Produces metallic/robotic sum and difference frequencies.
        Native path accepts any format; pure-Python fallback requires WAV.

        carrier_hz: frequency of the modulating sine wave
        mix: dry/wet mix 0.0-1.0 (1.0 = pure ring modulation)
        """
        _cache = {}
        _cache_lock = threading.Lock()

        @classmethod
        def _build_wav_bytes(cls, file_bytes, carrier_hz=440.0, mix=1.0):
            try:
                import audiodsp as _nd
                if _nd.available():
                    rate, n_ch, pcm = _nd.decode_to_pcm(file_bytes, 1.0)
                    n_frames = len(pcm) // (n_ch * 2)
                    pcm = _nd.apply_ringmod(pcm, n_frames, n_ch, rate, float(carrier_hz), float(mix))
                    buf = io.BytesIO()
                    with wave.open(buf, "wb") as wf:
                        wf.setnchannels(n_ch)
                        wf.setsampwidth(2)
                        wf.setframerate(rate)
                        wf.writeframes(pcm)
                    buf.seek(0)
                    return buf.read()
            except Exception:
                pass

            pcm_bytes, rate, n_channels, _ = _read_wav_raw_from_bytes(file_bytes)
            data, n_ch = _wav_data_from_bytes(pcm_bytes, n_channels)
            altered = _process_channels(data, _ringmod_mono, rate, float(carrier_hz), float(mix))
            return _wav_write(altered, rate, n_ch)

        def __new__(cls, path, carrier_hz=440.0, mix=1.0, save_path=None, overwrite=False):
            key = (path, float(carrier_hz), float(mix))
            with cls._cache_lock:
                if key in cls._cache:
                    return cls._cache[key]

            try:
                file_bytes = renpy.exports.file(path).read()
            except Exception:
                with open(path, "rb") as f:
                    file_bytes = f.read()

            wav_bytes = _build_with_fallback(path, file_bytes, cls, carrier_hz=carrier_hz, mix=mix)

            if save_path:
                _try_save_processed_wav(wav_bytes, save_path, overwrite)

            label = "AudioRingMod({})".format(path)
            instance = renpy.audio.audio.AudioData.__new__(cls, wav_bytes, label)
            instance._key = key
            instance._path = path
            instance._carrier_hz = float(carrier_hz)
            instance._mix = float(mix)
            with cls._cache_lock:
                cls._cache[key] = instance
            return instance

        def __init__(self, path, carrier_hz=440.0, mix=1.0, save_path=None, overwrite=False):
            pass

        def __repr__(self):
            return "AudioRingMod({!r}, carrier_hz={}, mix={})".format(self._path, self._carrier_hz, self._mix)

        @property
        def audio_data(self):
            return self


    class AudioDeesser(renpy.audio.audio.AudioData):
        """
        De-esser - sidechain compressor targeting sibilance (4-10 kHz).
        Reduces harsh S/SH sounds in dialogue.
        Native path accepts any format; pure-Python fallback requires WAV.

        threshold_db: sibilance detection threshold
        ratio: compression ratio when sibilance detected
        attack_ms: how fast gain reduces (1-5ms typical)
        release_ms: how fast gain recovers (5-20ms typical)
        freq_low_hz: bottom of detection band (default 4000)
        freq_high_hz: top of detection band (default 8000)
        reduction_db: maximum gain reduction allowed (default 12)
        pre_delay_ms: sidechain pre-delay (2-3ms typical for transparency)
        """
        _cache = {}
        _cache_lock = threading.Lock()

        @classmethod
        def _build_wav_bytes(cls, file_bytes, threshold_db=-30.0, ratio=4.0, attack_ms=1.0, release_ms=10.0, freq_low_hz=4000.0, freq_high_hz=8000.0, reduction_db=12.0, pre_delay_ms=2.5):
            try:
                import audiodsp as _nd
                if _nd.available():
                    rate, n_ch, pcm = _nd.decode_to_pcm(file_bytes, 1.0)
                    n_frames = len(pcm) // (n_ch * 2)
                    pcm = _nd.apply_deesser(pcm, n_frames, n_ch, rate, float(threshold_db), float(ratio), float(attack_ms), float(release_ms),
                                            float(freq_low_hz), float(freq_high_hz), float(reduction_db), float(pre_delay_ms))
                    buf = io.BytesIO()
                    with wave.open(buf, "wb") as wf:
                        wf.setnchannels(n_ch)
                        wf.setsampwidth(2)
                        wf.setframerate(rate)
                        wf.writeframes(pcm)
                    buf.seek(0)
                    return buf.read()
            except Exception:
                pass

            pcm_bytes, rate, n_channels, _ = _read_wav_raw_from_bytes(file_bytes)
            data, n_ch = _wav_data_from_bytes(pcm_bytes, n_channels)
            altered = _process_channels(data, _deesser_mono, rate, float(threshold_db), float(ratio), float(attack_ms), float(release_ms),
                                        float(freq_low_hz), float(freq_high_hz), float(reduction_db), float(pre_delay_ms))
            return _wav_write(altered, rate, n_ch)

        def __new__(cls, path, threshold_db=-30.0, ratio=4.0, attack_ms=1.0, release_ms=10.0, freq_low_hz=4000.0, freq_high_hz=8000.0, reduction_db=12.0, pre_delay_ms=2.5, save_path=None, overwrite=False):
            key = (path, float(threshold_db), float(ratio), float(attack_ms), float(release_ms), float(freq_low_hz), float(freq_high_hz), float(reduction_db), float(pre_delay_ms))
            with cls._cache_lock:
                if key in cls._cache:
                    return cls._cache[key]

            try:
                file_bytes = renpy.exports.file(path).read()
            except Exception:
                with open(path, "rb") as f:
                    file_bytes = f.read()

            wav_bytes = _build_with_fallback(path, file_bytes, cls, threshold_db=threshold_db, ratio=ratio, attack_ms=attack_ms, release_ms=release_ms,
                                            freq_low_hz=freq_low_hz, freq_high_hz=freq_high_hz, reduction_db=reduction_db, pre_delay_ms=pre_delay_ms)

            if save_path:
                _try_save_processed_wav(wav_bytes, save_path, overwrite)

            label = "AudioDeesser({})".format(path)
            instance = renpy.audio.audio.AudioData.__new__(cls, wav_bytes, label)
            instance._key = key
            instance._path = path
            instance._threshold_db = float(threshold_db)
            instance._ratio = float(ratio)
            instance._attack_ms = float(attack_ms)
            instance._release_ms = float(release_ms)
            instance._freq_low_hz = float(freq_low_hz)
            instance._freq_high_hz = float(freq_high_hz)
            instance._reduction_db = float(reduction_db)
            instance._pre_delay_ms = float(pre_delay_ms)
            with cls._cache_lock:
                cls._cache[key] = instance
            return instance

        def __init__(self, path, threshold_db=-30.0, ratio=4.0, attack_ms=1.0, release_ms=10.0, freq_low_hz=4000.0, freq_high_hz=8000.0, reduction_db=12.0, pre_delay_ms=2.5, save_path=None, overwrite=False):
            pass

        def __repr__(self):
            return ("AudioDeesser({!r}, threshold_db={}, ratio={}, "
                    "attack_ms={}, release_ms={}, freq_low={}, freq_high={}, "
                    "reduction_db={}, pre_delay_ms={})").format(self._path, self._threshold_db, self._ratio, self._attack_ms, self._release_ms,
                                                                self._freq_low_hz, self._freq_high_hz, self._reduction_db, self._pre_delay_ms)

        @property
        def audio_data(self):
            return self


    class AudioReverb(renpy.audio.audio.AudioData):
        """
        Algorithmic reverb (Schroeder/Moorer style).
        Native path accepts any format; pure-Python fallback requires WAV.
        """
        _cache = {}
        _cache_lock = threading.Lock()

        @classmethod
        def _build_wav_bytes(cls, file_bytes, decay_time_ms=2000.0, dampening_hz=800.0, wet=0.5):
            try:
                import audiodsp as _nd
                if _nd.available():
                    rate, n_ch, pcm = _nd.decode_to_pcm(file_bytes, 1.0)
                    n_frames = len(pcm) // (n_ch * 2)
                    pcm = _nd.apply_reverb(pcm, n_frames, n_ch, rate, float(decay_time_ms), float(dampening_hz), float(wet))
                    buf = io.BytesIO()
                    with wave.open(buf, "wb") as wf:
                        wf.setnchannels(n_ch)
                        wf.setsampwidth(2)
                        wf.setframerate(rate)
                        wf.writeframes(pcm)
                    buf.seek(0)
                    return buf.read()
            except Exception:
                pass

            pcm_bytes, rate, n_channels, _ = _read_wav_raw_from_bytes(file_bytes)
            data, n_ch = _wav_data_from_bytes(pcm_bytes, n_channels)
            altered = _process_channels(data, _reverb_mono, rate, float(decay_time_ms), float(dampening_hz), float(wet))
            return _wav_write(altered, rate, n_ch)

        def __new__(cls, path, decay_time_ms=2000.0, dampening_hz=800.0, wet=0.5, save_path=None, overwrite=False):
            key = (path, float(decay_time_ms), float(dampening_hz), float(wet))
            with cls._cache_lock:
                if key in cls._cache:
                    return cls._cache[key]

            try:
                file_bytes = renpy.exports.file(path).read()
            except Exception:
                with open(path, "rb") as f:
                    file_bytes = f.read()

            wav_bytes = _build_with_fallback(path, file_bytes, cls, decay_time_ms=decay_time_ms, dampening_hz=dampening_hz, wet=wet)

            if save_path:
                _try_save_processed_wav(wav_bytes, save_path, overwrite)

            label = "AudioReverb({})".format(path)
            instance = renpy.audio.audio.AudioData.__new__(cls, wav_bytes, label)
            instance._key = key
            instance._path = path
            instance._decay = float(decay_time_ms)
            instance._damp = float(dampening_hz)
            instance._wet = float(wet)
            with cls._cache_lock:
                cls._cache[key] = instance
            return instance

        def __init__(self, path, decay_time_ms=2000.0, dampening_hz=800.0, wet=0.5, save_path=None, overwrite=False):
            pass

        def __repr__(self):
            return ("AudioReverb({!r}, decay={}, damp={}, wet={})").format(self._path, self._decay, self._damp, self._wet)

        @property
        def audio_data(self):
            return self


    class AudioReverbSwell(renpy.audio.audio.AudioData):
        """
        Reverse reverb / swell reverb.
        Reverb tail that builds in intensity rather than decaying.
        Native path accepts any format; pure-Python fallback requires WAV.

        decay_time_ms: total length of the swell tail (1000-5000 typical)
        n_taps: number of delay taps (4-16, default 8)
        feedback: feedback per tap 0.0-0.95
        rise_shape: 0.0 = linear rise, 1.0 = exponential rise
        mix: wet/dry mix 0.0-1.0
        """
        _cache = {}
        _cache_lock = threading.Lock()

        @classmethod
        def _build_wav_bytes(cls, file_bytes, decay_time_ms=2000.0, n_taps=8, feedback=0.7, rise_shape=0.0, mix=0.5):
            try:
                import audiodsp as _nd
                if _nd.available():
                    rate, n_ch, pcm = _nd.decode_to_pcm(file_bytes, 1.0)
                    n_frames = len(pcm) // (n_ch * 2)
                    pcm = _nd.apply_reverb_swell(pcm, n_frames, n_ch, rate, float(decay_time_ms), int(n_taps), float(feedback), float(rise_shape), float(mix))
                    buf = io.BytesIO()
                    with wave.open(buf, "wb") as wf:
                        wf.setnchannels(n_ch)
                        wf.setsampwidth(2)
                        wf.setframerate(rate)
                        wf.writeframes(pcm)
                    buf.seek(0)
                    return buf.read()
            except Exception:
                pass

            pcm_bytes, rate, n_channels, _ = _read_wav_raw_from_bytes(file_bytes)
            data, n_ch = _wav_data_from_bytes(pcm_bytes, n_channels)

            if n_ch == 1:
                altered = _reverb_swell_mono(data, rate, float(decay_time_ms), int(n_taps), float(feedback), float(rise_shape), float(mix))
            else:
                # Process each channel independently
                channels = [[frame[ch] for frame in data] for ch in range(n_ch)]
                processed = [
                    _reverb_swell_mono(ch, rate, float(decay_time_ms), int(n_taps), float(feedback), float(rise_shape), float(mix))
                    for ch in channels
                ]
                min_len = min(len(c) for c in processed)
                altered = [
                    tuple(c[i] for c in processed)
                    for i in range(min_len)
                ]

            return _wav_write(altered, rate, n_ch)

        def __new__(cls, path, decay_time_ms=2000.0, n_taps=8, feedback=0.7, rise_shape=0.0, mix=0.5, save_path=None, overwrite=False):
            key = (path, float(decay_time_ms), int(n_taps), float(feedback), float(rise_shape), float(mix))
            with cls._cache_lock:
                if key in cls._cache:
                    return cls._cache[key]

            try:
                file_bytes = renpy.exports.file(path).read()
            except Exception:
                with open(path, "rb") as f:
                    file_bytes = f.read()

            wav_bytes = _build_with_fallback(path, file_bytes, cls, decay_time_ms=decay_time_ms, n_taps=n_taps, feedback=feedback, rise_shape=rise_shape, mix=mix)

            if save_path:
                _try_save_processed_wav(wav_bytes, save_path, overwrite)

            label = "AudioReverbSwell({})".format(path)
            instance = renpy.audio.audio.AudioData.__new__(cls, wav_bytes, label)
            instance._key = key
            instance._path = path
            instance._decay_time_ms = float(decay_time_ms)
            instance._n_taps = int(n_taps)
            instance._feedback = float(feedback)
            instance._rise_shape = float(rise_shape)
            instance._mix = float(mix)
            with cls._cache_lock:
                cls._cache[key] = instance
            return instance

        def __init__(self, path, decay_time_ms=2000.0, n_taps=8, feedback=0.7, rise_shape=0.0, mix=0.5, save_path=None, overwrite=False):
            pass

        def __repr__(self):
            return ("AudioReverbSwell({!r}, decay_time_ms={}, n_taps={}, "
                    "feedback={}, rise_shape={}, mix={})").format(self._path, self._decay_time_ms, self._n_taps, self._feedback, self._rise_shape, self._mix)

        @property
        def audio_data(self):
            return self


    class AudioPhaser(renpy.audio.audio.AudioData):
        """
        Phaser - modulated allpass filter chain.
        Sweeps notches through the spectrum for a swirling, spacey effect.
        Native path accepts any format; pure-Python fallback requires WAV.

        rate_hz: LFO sweep speed in Hz (0.1-2.0 typical)
        depth: sweep depth 0.0-1.0 (affects frequency range)
        stages: number of allpass stages 2-24 (even, default 8)
        resonance: feedback amount 0.0-0.99 (higher = more pronounced peaks)
        mix: wet/dry mix 0.0-1.0
        """
        _cache = {}
        _cache_lock = threading.Lock()

        @classmethod
        def _build_wav_bytes(cls, file_bytes, rate_hz=0.5, depth=1.0, stages=8, resonance=0.5, mix=0.5):
            try:
                import audiodsp as _nd
                if _nd.available():
                    rate, n_ch, pcm = _nd.decode_to_pcm(file_bytes, 1.0)
                    n_frames = len(pcm) // (n_ch * 2)
                    pcm = _nd.apply_phaser(pcm, n_frames, n_ch, rate, float(rate_hz), float(depth), int(stages), float(resonance), float(mix))
                    buf = io.BytesIO()
                    with wave.open(buf, "wb") as wf:
                        wf.setnchannels(n_ch)
                        wf.setsampwidth(2)
                        wf.setframerate(rate)
                        wf.writeframes(pcm)
                    buf.seek(0)
                    return buf.read()
            except Exception:
                pass

            pcm_bytes, rate, n_channels, _ = _read_wav_raw_from_bytes(file_bytes)
            data, n_ch = _wav_data_from_bytes(pcm_bytes, n_channels)
            altered = _process_channels(data, _phaser_mono, rate, float(rate_hz), float(depth), int(stages), float(resonance), float(mix))
            return _wav_write(altered, rate, n_ch)

        def __new__(cls, path, rate_hz=0.5, depth=1.0, stages=8, resonance=0.5, mix=0.5, save_path=None, overwrite=False):
            key = (path, float(rate_hz), float(depth), int(stages), float(resonance), float(mix))
            with cls._cache_lock:
                if key in cls._cache:
                    return cls._cache[key]

            try:
                file_bytes = renpy.exports.file(path).read()
            except Exception:
                with open(path, "rb") as f:
                    file_bytes = f.read()

            wav_bytes = _build_with_fallback(path, file_bytes, cls, rate_hz=rate_hz, depth=depth, stages=stages, resonance=resonance, mix=mix)

            if save_path:
                _try_save_processed_wav(wav_bytes, save_path, overwrite)

            label = "AudioPhaser({})".format(path)
            instance = renpy.audio.audio.AudioData.__new__(cls, wav_bytes, label)
            instance._key = key
            instance._path = path
            instance._rate_hz = float(rate_hz)
            instance._depth = float(depth)
            instance._stages = int(stages)
            instance._resonance = float(resonance)
            instance._mix = float(mix)
            with cls._cache_lock:
                cls._cache[key] = instance
            return instance

        def __init__(self, path, rate_hz=0.5, depth=1.0, stages=8, resonance=0.5, mix=0.5, save_path=None, overwrite=False):
            pass

        def __repr__(self):
            return ("AudioPhaser({!r}, rate_hz={}, depth={}, stages={}, "
                    "resonance={}, mix={})").format(self._path, self._rate_hz, self._depth, self._stages, self._resonance, self._mix)

        @property
        def audio_data(self):
            return self


    class AudioReverse(renpy.audio.audio.AudioData):
        """Reverse playback. Builds immediately."""
        _cache = {}
        _cache_lock = threading.Lock()

        @classmethod
        def _build_wav_bytes(cls, file_bytes):
            try:
                import audiodsp as _nd
                if _nd.available():
                    rate, n_ch, pcm = _nd.decode_to_pcm(file_bytes, 1.0)
                    n_frames = len(pcm) // (n_ch * 2)
                    pcm = _nd.apply_reverse(pcm, n_frames, n_ch)
                    buf = io.BytesIO()
                    with wave.open(buf, "wb") as wf:
                        wf.setnchannels(n_ch)
                        wf.setsampwidth(2)
                        wf.setframerate(rate)
                        wf.writeframes(pcm)
                    buf.seek(0)
                    return buf.read()
            except Exception:
                pass

            pcm_bytes, rate, n_channels, _ = _read_wav_raw_from_bytes(file_bytes)
            data, n_ch = _wav_data_from_bytes(pcm_bytes, n_channels)
            altered = _process_channels(data, _reverse_mono)
            return _wav_write(altered, rate, n_ch)

        def __new__(cls, path, save_path=None, overwrite=False):
            key = (path,)
            with cls._cache_lock:
                if key in cls._cache:
                    return cls._cache[key]

            try:
                file_bytes = renpy.exports.file(path).read()
            except Exception:
                with open(path, "rb") as f:
                    file_bytes = f.read()

            wav_bytes = _build_with_fallback(path, file_bytes, cls)

            if save_path:
                _try_save_processed_wav(wav_bytes, save_path, overwrite)

            label = "AudioReverse({})".format(path)
            instance = renpy.audio.audio.AudioData.__new__(cls, wav_bytes, label)
            instance._key = key
            instance._path = path
            with cls._cache_lock:
                cls._cache[key] = instance
            return instance

        def __init__(self, path, save_path=None, overwrite=False):
            pass

        def __repr__(self):
            return "AudioReverse({!r})".format(self._path)

        @property
        def audio_data(self):
            return self


    class AudioDither(renpy.audio.audio.AudioData):
        """Apply TPDF dither to mask quantization artifacts."""
        _cache = {}
        _cache_lock = threading.Lock()

        @classmethod
        def _build_wav_bytes(cls, file_bytes, noise_floor_db=-90.0):
            try:
                import audiodsp as _nd
                if _nd.available():
                    rate, n_ch, pcm = _nd.decode_to_pcm(file_bytes, 1.0)
                    n_frames = len(pcm) // (n_ch * 2)
                    pcm = _nd.apply_dither(pcm, n_frames, n_ch, float(noise_floor_db))
                    buf = io.BytesIO()
                    with wave.open(buf, "wb") as wf:
                        wf.setnchannels(n_ch)
                        wf.setsampwidth(2)
                        wf.setframerate(rate)
                        wf.writeframes(pcm)
                    buf.seek(0)
                    return buf.read()
            except Exception:
                pass

            pcm_bytes, rate, n_channels, _ = _read_wav_raw_from_bytes(file_bytes)
            data, n_ch = _wav_data_from_bytes(pcm_bytes, n_channels)
            altered = _process_channels(data, _dither_mono, float(noise_floor_db))
            return _wav_write(altered, rate, n_ch)

        def __new__(cls, path, noise_floor_db=-90.0, save_path=None, overwrite=False):
            key = (path, float(noise_floor_db))
            with cls._cache_lock:
                if key in cls._cache:
                    return cls._cache[key]

            try:
                file_bytes = renpy.exports.file(path).read()
            except Exception:
                with open(path, "rb") as f:
                    file_bytes = f.read()

            wav_bytes = _build_with_fallback(path, file_bytes, cls, noise_floor_db=noise_floor_db)

            if save_path:
                _try_save_processed_wav(wav_bytes, save_path, overwrite)

            label = "AudioDither({},{})".format(path, noise_floor_db)
            instance = renpy.audio.audio.AudioData.__new__(cls, wav_bytes, label)
            instance._key = key; instance._path = path
            instance._noise_floor_db = float(noise_floor_db)
            with cls._cache_lock:
                cls._cache[key] = instance
            return instance

        def __init__(self, path, noise_floor_db=-90.0, save_path=None, overwrite=False):
            pass

        def __repr__(self):
            return "AudioDither({!r}, noise_floor_db={})".format(self._path, self._noise_floor_db)

        @property
        def audio_data(self):
            return self


    class AudioStereoImager(renpy.audio.audio.AudioData):
        """Mid/Side stereo width processor."""
        _cache = {}
        _cache_lock = threading.Lock()

        @classmethod
        def _build_wav_bytes(cls, file_bytes, mid_gain_db=0.0, side_gain_db=0.0, mix=1.0):
            try:
                import audiodsp as _nd
                if _nd.available():
                    rate, n_ch, pcm = _nd.decode_to_pcm(file_bytes, 1.0)
                    n_frames = len(pcm) // (n_ch * 2)
                    pcm = _nd.apply_stereo_imager(pcm, n_frames, n_ch, float(mid_gain_db), float(side_gain_db), float(mix))
                    buf = io.BytesIO()
                    with wave.open(buf, "wb") as wf:
                        wf.setnchannels(n_ch)
                        wf.setsampwidth(2)
                        wf.setframerate(rate)
                        wf.writeframes(pcm)
                    buf.seek(0)
                    return buf.read()
            except Exception:
                pass

            pcm_bytes, rate, n_channels, _ = _read_wav_raw_from_bytes(file_bytes)
            if n_channels == 2:
                data, _ = _wav_data_from_bytes(pcm_bytes, 2)
                altered = _stereo_imager_stereo(data, float(mid_gain_db), float(side_gain_db), float(mix))
            else:
                altered = _wav_data_from_bytes(pcm_bytes, n_channels)[0] # Mono passthrough
            return _wav_write(altered, rate, n_channels)

        def __new__(cls, path, mid_gain_db=0.0, side_gain_db=0.0, mix=1.0, save_path=None, overwrite=False):
            key = (path, float(mid_gain_db), float(side_gain_db), float(mix))
            with cls._cache_lock:
                if key in cls._cache:
                    return cls._cache[key]

            try:
                file_bytes = renpy.exports.file(path).read()
            except Exception:
                with open(path, "rb") as f:
                    file_bytes = f.read()

            wav_bytes = _build_with_fallback(path, file_bytes, cls, mid_gain_db=mid_gain_db, side_gain_db=side_gain_db, mix=mix)

            if save_path:
                _try_save_processed_wav(wav_bytes, save_path, overwrite)

            label = "AudioStereoImager({})".format(path)
            instance = renpy.audio.audio.AudioData.__new__(cls, wav_bytes, label)
            instance._key = key
            instance._path = path
            instance._mid_gain_db = float(mid_gain_db)
            instance._side_gain_db = float(side_gain_db)
            instance._mix = float(mix)
            with cls._cache_lock:
                cls._cache[key] = instance
            return instance

        def __init__(self, path, mid_gain_db=0.0, side_gain_db=0.0, mix=1.0, save_path=None, overwrite=False):
            pass

        def __repr__(self):
            return "AudioStereoImager({!r}, mid={}, side={}, mix={})".format(self._path, self._mid_gain_db, self._side_gain_db, self._mix)

        @property
        def audio_data(self):
            return self


    class AudioAutowah(renpy.audio.audio.AudioData):
        """Envelope-driven auto-wah effect."""
        _cache = {}
        _cache_lock = threading.Lock()

        @classmethod
        def _build_wav_bytes(cls, file_bytes, attack_ms=10.0, release_ms=100.0, min_freq=200.0, max_freq=4000.0, resonance=5.0, mix=0.5):
            try:
                import audiodsp as _nd
                if _nd.available():
                    rate, n_ch, pcm = _nd.decode_to_pcm(file_bytes, 1.0)
                    n_frames = len(pcm) // (n_ch * 2)
                    pcm = _nd.apply_autowah(pcm, n_frames, n_ch, rate, float(attack_ms), float(release_ms), float(min_freq), float(max_freq), float(resonance), float(mix))
                    buf = io.BytesIO()
                    with wave.open(buf, "wb") as wf:
                        wf.setnchannels(n_ch)
                        wf.setsampwidth(2)
                        wf.setframerate(rate)
                        wf.writeframes(pcm)
                    buf.seek(0)
                    return buf.read()
            except Exception:
                pass

            pcm_bytes, rate, n_channels, _ = _read_wav_raw_from_bytes(file_bytes)
            data, n_ch = _wav_data_from_bytes(pcm_bytes, n_channels)
            altered = _process_channels(data, _autowah_mono, rate, float(attack_ms), float(release_ms), float(min_freq), float(max_freq), float(resonance), float(mix))
            return _wav_write(altered, rate, n_ch)

        def __new__(cls, path, attack_ms=10.0, release_ms=100.0, min_freq=200.0, max_freq=4000.0, resonance=5.0, mix=0.5, save_path=None, overwrite=False):
            key = (path, float(attack_ms), float(release_ms), float(min_freq), float(max_freq), float(resonance), float(mix))
            with cls._cache_lock:
                if key in cls._cache:
                    return cls._cache[key]

            try:
                file_bytes = renpy.exports.file(path).read()
            except Exception:
                with open(path, "rb") as f:
                    file_bytes = f.read()

            wav_bytes = _build_with_fallback(path, file_bytes, cls, attack_ms=attack_ms, release_ms=release_ms, min_freq=min_freq, max_freq=max_freq, resonance=resonance, mix=mix)

            if save_path:
                _try_save_processed_wav(wav_bytes, save_path, overwrite)

            label = "AudioAutowah({})".format(path)
            instance = renpy.audio.audio.AudioData.__new__(cls, wav_bytes, label)
            instance._key = key
            instance._path = path
            instance._attack_ms = float(attack_ms)
            instance._release_ms = float(release_ms)
            instance._min_freq = float(min_freq)
            instance._max_freq = float(max_freq)
            instance._resonance = float(resonance)
            instance._mix = float(mix)
            with cls._cache_lock:
                cls._cache[key] = instance
            return instance

        def __init__(self, path, attack_ms=10.0, release_ms=100.0, min_freq=200.0, max_freq=4000.0, resonance=5.0, mix=0.5, save_path=None, overwrite=False):
            pass

        def __repr__(self):
            return "AudioAutowah({!r}, attack={}, release={}, min={}, max={}, res={}, mix={})".format(self._path, self._attack_ms, self._release_ms, self._min_freq, self._max_freq, self._resonance, self._mix)

        @property
        def audio_data(self):
            return self


    class AudioAutoPan(renpy.audio.audio.AudioData):
        """
        Auto-pan - LFO-driven stereo panning.
        Native path accepts any format; pure-Python fallback requires WAV.

        rate_hz: LFO speed in Hz
        depth: pan width 0.0-1.0 (1.0 = hard left/right)
        wave: 0 = sine (smooth), 1 = triangle, 2 = square (abrupt)
        """
        _cache = {}
        _cache_lock = threading.Lock()

        @classmethod
        def _build_wav_bytes(cls, file_bytes, rate_hz=1.0, depth=1.0, wave=0):
            try:
                import audiodsp as _nd
                if _nd.available():
                    rate, n_ch, pcm = _nd.decode_to_pcm(file_bytes, 1.0)
                    n_frames = len(pcm) // (n_ch * 2)
                    pcm = _nd.apply_autopan(pcm, n_frames, n_ch, rate, float(rate_hz), float(depth), int(wave))
                    buf = io.BytesIO()
                    with wave.open(buf, "wb") as wf:
                        wf.setnchannels(n_ch)
                        wf.setsampwidth(2)
                        wf.setframerate(rate)
                        wf.writeframes(pcm)
                    buf.seek(0)
                    return buf.read()
            except Exception:
                pass

            pcm_bytes, rate, n_channels, _ = _read_wav_raw_from_bytes(file_bytes)
            data, n_ch = _wav_data_from_bytes(pcm_bytes, n_channels)

            if n_ch == 1:
                altered = _autopan_mono(data, rate, float(rate_hz), float(depth), int(wave))
            else:
                # Stereo: process each channel with offset phase for width
                left = [frame[0] for frame in data]
                right = [frame[1] for frame in data]
                altered_l = _autopan_mono(left, rate, float(rate_hz), float(depth), int(wave))
                altered_r = _autopan_mono(right, rate, float(rate_hz), float(depth), int(wave))
                # Extract the panned channel from each
                altered = []
                for i in range(len(data)):
                    # Use L channel from L-processed, R from R-processed
                    # but with 180° phase offset for stereo width
                    l_out = altered_l[i][0] if isinstance(altered_l[i], tuple) else altered_l[i]
                    r_out = altered_r[i][1] if isinstance(altered_r[i], tuple) else altered_r[i]
                    altered.append((l_out, r_out))

            return _wav_write(altered, rate, max(n_ch, 2))

        def __new__(cls, path, rate_hz=1.0, depth=1.0, wave=0, save_path=None, overwrite=False):
            key = (path, float(rate_hz), float(depth), int(wave))
            with cls._cache_lock:
                if key in cls._cache:
                    return cls._cache[key]

            try:
                file_bytes = renpy.exports.file(path).read()
            except Exception:
                with open(path, "rb") as f:
                    file_bytes = f.read()

            wav_bytes = _build_with_fallback(path, file_bytes, cls, rate_hz=rate_hz, depth=depth, wave=wave)

            if save_path:
                _try_save_processed_wav(wav_bytes, save_path, overwrite)

            label = "AudioAutoPan({})".format(path)
            instance = renpy.audio.audio.AudioData.__new__(cls, wav_bytes, label)
            instance._key = key
            instance._path = path
            instance._rate_hz = float(rate_hz)
            instance._depth = float(depth)
            instance._wave = int(wave)
            with cls._cache_lock:
                cls._cache[key] = instance
            return instance

        def __init__(self, path, rate_hz=1.0, depth=1.0, wave=0, save_path=None, overwrite=False):
            pass

        def __repr__(self):
            return ("AudioAutoPan({!r}, rate_hz={}, depth={}, wave={})").format(self._path, self._rate_hz, self._depth, self._wave)

        @property
        def audio_data(self):
            return self


    class AudioGate(renpy.audio.audio.AudioData):
        """
        Noise gate - silences audio below a threshold.
        Useful for cleaning up dialogue room tone and breath noise.

        threshold_db: level below which gate closes
        hysteresis_db: gap between open/close thresholds (prevents chatter)
        attack_ms: how fast gate opens
        hold_ms: minimum time gate stays open after signal drops
        release_ms: how fast gate closes after hold expires
        """
        _cache = {}
        _cache_lock = threading.Lock()

        @classmethod
        def _build_wav_bytes(cls, file_bytes, threshold_db=-40.0, hysteresis_db=6.0, attack_ms=1.0, hold_ms=100.0, release_ms=50.0):
            try:
                import audiodsp as _nd
                if _nd.available():
                    rate, n_ch, pcm = _nd.decode_to_pcm(file_bytes, 1.0)
                    n_frames = len(pcm) // (n_ch * 2)
                    pcm = _nd.apply_gate(pcm, n_frames, n_ch, rate, float(threshold_db), float(hysteresis_db), float(attack_ms), float(hold_ms), float(release_ms))
                    buf = io.BytesIO()
                    with wave.open(buf, "wb") as wf:
                        wf.setnchannels(n_ch)
                        wf.setsampwidth(2)
                        wf.setframerate(rate)
                        wf.writeframes(pcm)
                    buf.seek(0)
                    return buf.read()
            except Exception:
                pass

            pcm_bytes, rate, n_channels, _ = _read_wav_raw_from_bytes(file_bytes)
            data, n_ch = _wav_data_from_bytes(pcm_bytes, n_channels)
            altered = _process_channels(data, _gate_mono, rate, float(threshold_db), float(hysteresis_db), float(attack_ms), float(hold_ms), float(release_ms))
            return _wav_write(altered, rate, n_ch)

        def __new__(cls, path, threshold_db=-40.0, hysteresis_db=6.0, attack_ms=1.0, hold_ms=100.0, release_ms=50.0, save_path=None, overwrite=False):
            key = (path, float(threshold_db), float(hysteresis_db), float(attack_ms), float(hold_ms), float(release_ms))
            with cls._cache_lock:
                if key in cls._cache:
                    return cls._cache[key]

            try:
                file_bytes = renpy.exports.file(path).read()
            except Exception:
                with open(path, "rb") as f:
                    file_bytes = f.read()

            wav_bytes = _build_with_fallback(path, file_bytes, cls, threshold_db=threshold_db, hysteresis_db=hysteresis_db, attack_ms=attack_ms, hold_ms=hold_ms, release_ms=release_ms)

            if save_path:
                _try_save_processed_wav(wav_bytes, save_path, overwrite)

            label = "AudioGate({})".format(path)
            instance = renpy.audio.audio.AudioData.__new__(cls, wav_bytes, label)
            instance._key = key
            instance._path = path
            instance._threshold_db = float(threshold_db)
            instance._hysteresis_db = float(hysteresis_db)
            instance._attack_ms = float(attack_ms)
            instance._hold_ms = float(hold_ms)
            instance._release_ms = float(release_ms)
            with cls._cache_lock:
                cls._cache[key] = instance
            return instance

        def __init__(self, path, threshold_db=-40.0, hysteresis_db=6.0, attack_ms=1.0, hold_ms=100.0, release_ms=50.0, save_path=None, overwrite=False):
            pass

        def __repr__(self):
            return ("AudioGate({!r}, threshold_db={}, hysteresis_db={}, "
                    "attack_ms={}, hold_ms={}, release_ms={})").format(self._path, self._threshold_db, self._hysteresis_db, self._attack_ms, self._hold_ms, self._release_ms)

        @property
        def audio_data(self):
            return self


    class AudioLimiter(renpy.audio.audio.AudioData):
        """
        True peak / brickwall limiter. Prevents clipping after saturation/compression chains.
        threshold_db: ceiling in dBFS (-0.3 to -3.0 typical)
        attack_ms: how fast gain reduces (0.1-5ms typical)
        release_ms: how fast gain recovers (20-100ms typical)
        """
        _cache = {}
        _cache_lock = threading.Lock()

        @classmethod
        def _build_wav_bytes(cls, file_bytes, threshold_db=-1.0, attack_ms=1.0, release_ms=50.0):
            try:
                import audiodsp as _nd
                if _nd.available():
                    rate, n_ch, pcm = _nd.decode_to_pcm(file_bytes, 1.0)
                    n_frames = len(pcm) // (n_ch * 2)
                    pcm = _nd.apply_limiter(pcm, n_frames, n_ch, rate, float(threshold_db), float(attack_ms), float(release_ms))
                    buf = io.BytesIO()
                    with wave.open(buf, "wb") as wf:
                        wf.setnchannels(n_ch)
                        wf.setsampwidth(2)
                        wf.setframerate(rate)
                        wf.writeframes(pcm)
                    buf.seek(0)
                    return buf.read()
            except Exception:
                pass

            pcm_bytes, rate, n_channels, _ = _read_wav_raw_from_bytes(file_bytes)
            data, n_ch = _wav_data_from_bytes(pcm_bytes, n_channels)
            altered = _process_channels(data, _limiter_mono, rate, float(threshold_db), float(attack_ms), float(release_ms))
            return _wav_write(altered, rate, n_ch)

        def __new__(cls, path, threshold_db=-1.0, attack_ms=1.0, release_ms=50.0, save_path=None, overwrite=False):
            key = (path, float(threshold_db), float(attack_ms), float(release_ms))
            with cls._cache_lock:
                if key in cls._cache:
                    return cls._cache[key]

            try:
                file_bytes = renpy.exports.file(path).read()
            except Exception:
                with open(path, "rb") as f: file_bytes = f.read()

            wav_bytes = _build_with_fallback(path, file_bytes, cls, threshold_db=threshold_db, attack_ms=attack_ms, release_ms=release_ms)

            if save_path:
                _try_save_processed_wav(wav_bytes, save_path, overwrite)

            label = "AudioLimiter({})".format(path)
            instance = renpy.audio.audio.AudioData.__new__(cls, wav_bytes, label)
            instance._key = key
            instance._path = path
            instance._threshold_db = float(threshold_db)
            instance._attack_ms = float(attack_ms)
            instance._release_ms = float(release_ms)
            with cls._cache_lock:
                cls._cache[key] = instance
            return instance

        def __init__(self, path, threshold_db=-1.0, attack_ms=1.0, release_ms=50.0, save_path=None, overwrite=False):
            pass

        def __repr__(self):
            return "AudioLimiter({!r}, threshold_db={}, attack_ms={}, release_ms={})".format(self._path, self._threshold_db, self._attack_ms, self._release_ms)

        @property
        def audio_data(self):
            return self


    class AudioEQ(renpy.audio.audio.AudioData):
        """
        10-band graphic EQ (AES 1/3-octave standard).
        gains_db: list/tuple of 10 floats (dB) for bands: 31, 62, 125, 250, 500, 1k, 2k, 4k, 8k, 16k Hz
        q: bandwidth Q factor (0.1 = wide, 1.0+ = narrow). Default 0.707 (Butterworth-ish)
        """
        _cache = {}
        _cache_lock = threading.Lock()

        @classmethod
        def _build_wav_bytes(cls, file_bytes, gains_db=None, q=0.707):
            if gains_db is None: gains_db = [0.0]*10
            try:
                import audiodsp as _nd
                if _nd.available():
                    rate, n_ch, pcm = _nd.decode_to_pcm(file_bytes, 1.0)
                    n_frames = len(pcm) // (n_ch * 2)
                    pcm = _nd.apply_eq(pcm, n_frames, n_ch, rate, gains_db, float(q))
                    buf = io.BytesIO()
                    with wave.open(buf, "wb") as wf:
                        wf.setnchannels(n_ch)
                        wf.setsampwidth(2)
                        wf.setframerate(rate)
                        wf.writeframes(pcm)
                    buf.seek(0)
                    return buf.read()
            except Exception:
                pass

            pcm_bytes, rate, n_channels, _ = _read_wav_raw_from_bytes(file_bytes)
            data, n_ch = _wav_data_from_bytes(pcm_bytes, n_channels)
            altered = _process_channels(data, _eq_mono, rate, gains_db, float(q))
            return _wav_write(altered, rate, n_ch)

        def __new__(cls, path, gains_db=None, q=0.707, save_path=None, overwrite=False):
            if gains_db is None: gains_db = [0.0]*10
            key = (path, tuple(gains_db), float(q))
            with cls._cache_lock:
                if key in cls._cache:
                    return cls._cache[key]

            try:
                file_bytes = renpy.exports.file(path).read()
            except Exception:
                with open(path, "rb") as f: file_bytes = f.read()

            wav_bytes = _build_with_fallback(path, file_bytes, cls, gains_db=gains_db, q=q)

            if save_path:
                _try_save_processed_wav(wav_bytes, save_path, overwrite)

            label = "AudioEQ({})".format(path)
            instance = renpy.audio.audio.AudioData.__new__(cls, wav_bytes, label)
            instance._key = key
            instance._path = path
            instance._gains_db = tuple(gains_db)
            instance._q = float(q)
            with cls._cache_lock:
                cls._cache[key] = instance
            return instance

        def __init__(self, path, gains_db=None, q=0.707, save_path=None, overwrite=False):
            pass

        def __repr__(self):
            return "AudioEQ({!r}, gains={}, q={})".format(self._path, self._gains_db, self._q)

        @property
        def audio_data(self):
            return self


    # ------------------------------------------------------------------
    # EAGER factory classes
    # ------------------------------------------------------------------

    def _make_hashable(v):
        if isinstance(v, list):
            return tuple(v)
        if isinstance(v, dict):
            return tuple(sorted((k, _make_hashable(val)) for k, val in v.items()))
        return v

    def audio_alter(path, effect="speed", save_path=None, overwrite=False, **kwargs):
        """
        Dynamic factory for eager DSP effects.
        Supports save_path/overwrite for dev pre-generation.
        """
        _effects = {
            "speed": AudioSpeed,
            "stretch": AudioStretch,
            "pitch": AudioPitch,
            "formant_shift": AudioFormantShift,
            "lofi": AudioLofi,
            "tremolo": AudioTremolo,
            "flanger": AudioFlanger,
            "chorus": AudioChorus,
            "compressor": AudioCompressor,
            "overdrive": AudioOverdrive,
            "vibrato": AudioVibrato,
            "delay": AudioDelay,
            "ringmod": AudioRingMod,
            "deesser": AudioDeesser,
            "reverb": AudioReverb,
            "reverb_swell": AudioReverbSwell,
            "phaser": AudioPhaser,
            "reverse": AudioReverse,
            "dither": AudioDither,
            "stereo_imager": AudioStereoImager,
            "autowah": AudioAutowah,
            "autopan": AudioAutoPan,
            "gate": AudioGate,
            "limiter": AudioLimiter,
            "eq": AudioEQ,
        }
        cls = _effects.get(effect)
        if cls is None:
            raise ValueError("Unknown effect {!r}. Valid: {}".format(effect, ", ".join(sorted(_effects))))

        key = (path, effect, tuple(sorted((k, _make_hashable(v)) for k, v in kwargs.items())))
        with audio_alter._cache_lock:
            if key in audio_alter._cache:
                return audio_alter._cache[key]

        try:
            file_bytes = renpy.exports.file(path).read()
        except Exception:
            with open(path, "rb") as f:
                file_bytes = f.read()

        wav_bytes = _build_with_fallback(path, file_bytes, cls, **kwargs)

        if save_path:
            _try_save_processed_wav(wav_bytes, save_path, overwrite)

        label = "audio_alter({},{})".format(path, effect)
        result = renpy.audio.audio.AudioData(wav_bytes, label)
        with audio_alter._cache_lock:
            audio_alter._cache[key] = result
        return result

    audio_alter._cache = {}
    audio_alter._cache_lock = threading.Lock()

    def audio_chain(path, *effects, save_path=None, overwrite=False):
        """
        Apply multiple effects in sequence.

        Parameters
        ----------
        path : str
            Source audio file path.
        *effects : tuples of (EffectClass, kwargs_dict)
            Use the eager classes (AudioFlanger, AudioTremolo, etc.).
        save_path : str, optional
            If provided, saves the final processed WAV to disk (developer mode only).
        overwrite : bool, default False
            If True, overwrites existing file at save_path.
            
        Example
        -------
            sfx = audio_chain(
                'audio/sfx.ogg',
                (AudioLofi,    {'bit_depth': 6, 'rate_divisor': 3}),
                (AudioFlanger, {'rate_hz': 0.3, 'depth_ms': 6.0}),
                (AudioTremolo, {'rate_hz': 4.0, 'depth': 0.5}),
            )
        """
        if not effects:
            raise ValueError("audio_chain requires at least one effect")

        # Cache key intentionally excludes save_path/overwrite
        key = (path,) + tuple(
            (eff_cls.__name__, tuple(sorted((_make_hashable(k), _make_hashable(v))
                                            for k, v in kw.items())))
            for eff_cls, kw in effects
        )
        with audio_chain._cache_lock:
            if key in audio_chain._cache:
                return audio_chain._cache[key]

        try:
            current_bytes = renpy.exports.file(path).read()
        except Exception:
            with open(path, "rb") as f:
                current_bytes = f.read()

        # First effect may need format fallback
        first_cls, first_kw = effects[0]
        current_bytes = _build_with_fallback(path, current_bytes, first_cls, **first_kw)
        
        # Subsequent effects are guaranteed WAV-in / WAV-out
        for eff_cls, kw in effects[1:]:
            current_bytes = eff_cls._build_wav_bytes(current_bytes, **kw)

        # Disk save hook (runs exactly once per unique DSP key)
        if save_path:
            _try_save_processed_wav(current_bytes, save_path, overwrite)

        label = "audio_chain({},{})".format(path, "+".join(eff_cls.__name__ for eff_cls, _ in effects))
        result = renpy.audio.audio.AudioData(current_bytes, label)
        with audio_chain._cache_lock:
            audio_chain._cache[key] = result
        return result

    audio_chain._cache = {}
    audio_chain._cache_lock = threading.Lock()
