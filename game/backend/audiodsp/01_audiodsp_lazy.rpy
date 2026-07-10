##############################################################################
# 01_audiodsp_lazy.rpy
# Contains: The Lazy audio classes
# - Read file header immediately, defer DSP until .get() is called
# - .load_threaded() starts background processing
# - Must use .get() to obtain an AudioData object for playback (or helper function)
# - Best for background processing heavy audio
##############################################################################

init -1200 python:

    # ------------------------------------------------------------------
    # LAZY base class
    # ------------------------------------------------------------------

    class _LazyAudioBase(object):
        """
        Base for deferred audio processing.
        Does not subclass AudioData - so users must call .get() to play.
        """
        def __init__(self, path, save_path=None, overwrite=False):
            # Idempotent guard: prevents re-initialization on cached instances
            if hasattr(self, '_path'):
                return

            self._path = path

            try:
                self._file_bytes = renpy.exports.file(path).read()
            except Exception:
                with open(path, "rb") as f:
                    self._file_bytes = f.read()

            self._processed_data = None
            self._processed_bytes = None
            self._thread_error = None
            self._thread = None
            self._lock = threading.Lock()

            # Save parameters handled centrally to prevent cache collisions
            self._save_path = save_path
            self._overwrite = overwrite

        def _process_logic(self):
            raise NotImplementedError

        def _process_in_thread(self):
            try:
                wav_bytes = self._process_logic()
                with self._lock:
                    self._processed_bytes = wav_bytes
                    self._thread_error = None
            except Exception as e:
                with self._lock:
                    self._thread_error = e

        def load_threaded(self):
            """Start background processing. Safe to call multiple times."""
            if self._processed_data is not None:
                return
            if self._thread is None:
                self._thread = threading.Thread(target=self._process_in_thread)
                self._thread.daemon = True
                self._thread.start()

        def get(self):
            """
            Return an AudioData object.
            - Instant if already built.
            - Waits for thread if one is running.
            - Falls back to synchronous build if thread failed or was never started.
            """
            if self._processed_data is not None:
                return self._processed_data

            # Synchronize with any background thread
            if self._thread is not None:
                if self._thread.is_alive():
                    self._thread.join()
                self._thread = None

                with self._lock:
                    if self._thread_error is not None:
                    # Note: _file_bytes is intentionally preserved on thread errors to allow
                    # synchronous retry via the fallback path below.
                        raise self._thread_error
                    if self._processed_bytes is not None:
                        label = "{}({})".format(self.__class__.__name__, self._path)
                        self._processed_data = renpy.audio.audio.AudioData(
                            self._processed_bytes, label
                        )
                        for attr in ('_file_bytes', '_processed_bytes'):
                            if hasattr(self, attr):
                                delattr(self, attr)
                        return self._processed_data
                # Thread finished without output (shouldn't happen). Fall through.

            # Synchronous fallback
            wav_bytes = self._process_logic()
            label = "{}({})".format(self.__class__.__name__, self._path)
            self._processed_data = renpy.audio.audio.AudioData(wav_bytes, label)
            for attr in ('_file_bytes', '_processed_bytes'):
                if hasattr(self, attr):
                    delattr(self, attr)
            return self._processed_data


    # ------------------------------------------------------------------
    # LAZY public classes
    # ------------------------------------------------------------------

    class LazyAudioSpeed(_LazyAudioBase):
        _cache = {}
        _cache_lock = threading.Lock()

        def __new__(cls, path, factor, save_path=None, overwrite=False):
            key = (path, float(factor))
            with cls._cache_lock:
                if key in cls._cache:
                    return cls._cache[key]
                inst = super(LazyAudioSpeed, cls).__new__(cls)
                cls._cache[key] = inst
            return inst

        def __init__(self, path, factor, save_path=None, overwrite=False):
            super(LazyAudioSpeed, self).__init__(path, save_path=save_path, overwrite=overwrite)
            if hasattr(self, '_factor'): return
            self._factor = float(factor)
            self._save_path = save_path
            self._overwrite = overwrite

        def _process_logic(self):
            # Delegate to the fallback function
            wav_bytes = _build_with_fallback(self._path, self._file_bytes, AudioSpeed, factor=self._factor)
            if self._save_path:
                _try_save_processed_wav(wav_bytes, self._save_path, self._overwrite)
            return wav_bytes

        def __repr__(self):
            return "LazyAudioSpeed({!r}, {})".format(self._path, self._factor)


    class LazyAudioStretch(_LazyAudioBase):
        _cache = {}
        _cache_lock = threading.Lock()

        def __new__(cls, path, factor, window_size=2**13, h=2**11, save_path=None, overwrite=False):
            key = (path, float(factor), window_size, h)
            with cls._cache_lock:
                if key in cls._cache:
                    return cls._cache[key]
                inst = super(LazyAudioStretch, cls).__new__(cls)
                cls._cache[key] = inst
            return inst

        def __init__(self, path, factor, window_size=2**13, h=2**11, save_path=None, overwrite=False):
            super(LazyAudioStretch, self).__init__(path, save_path=save_path, overwrite=overwrite)
            if hasattr(self, '_factor'): return
            if hasattr(self, '_window_size'): return
            if hasattr(self, '_h'): return
            self._factor = float(factor)
            self._window_size = window_size
            self._h = h
            self._save_path = save_path
            self._overwrite = overwrite

        def _process_logic(self):
            wav_bytes = _build_with_fallback(self._path, self._file_bytes, AudioStretch, factor=self._factor, window_size=self._window_size, h=self._h)
            if self._save_path:
                _try_save_processed_wav(wav_bytes, self._save_path, self._overwrite)
            return wav_bytes

        def __repr__(self):
            return "LazyAudioStretch({!r}, {})".format(self._path, self._factor)


    class LazyAudioFormantShift(_LazyAudioBase):
        _cache = {}
        _cache_lock = threading.Lock()

        def __new__(cls, path, semitones, save_path=None, overwrite=False):
            key = (path, float(semitones))
            with cls._cache_lock:
                if key in cls._cache:
                    return cls._cache[key]
                inst = super(LazyAudioFormantShift, cls).__new__(cls)
                cls._cache[key] = inst
            return inst

        def __init__(self, path, semitones, save_path=None, overwrite=False):
            super(LazyAudioFormantShift, self).__init__(path, save_path=save_path, overwrite=overwrite)
            if hasattr(self, '_semitones'): return
            self._semitones = float(semitones)
            self._save_path = save_path
            self._overwrite = overwrite

        def _process_logic(self):
            wav_bytes = _build_with_fallback(self._path, self._file_bytes, AudioFormantShift, semitones=self._semitones)
            if self._save_path:
                _try_save_processed_wav(wav_bytes, self._save_path, self._overwrite)
            return wav_bytes

        def __repr__(self):
            return "LazyAudioFormantShift({!r}, {:+} semitones)".format(self._path, self._semitones)


    class LazyAudioPitch(_LazyAudioBase):
        _cache = {}
        _cache_lock = threading.Lock()

        def __new__(cls, path, semitones, window_size=2**13, h=2**11, save_path=None, overwrite=False):
            key = (path, float(semitones), window_size, h)
            with cls._cache_lock:
                if key in cls._cache:
                    return cls._cache[key]
                inst = super(LazyAudioPitch, cls).__new__(cls)
                cls._cache[key] = inst
            return inst

        def __init__(self, path, semitones, window_size=2**13, h=2**11, save_path=None, overwrite=False):
            super(LazyAudioPitch, self).__init__(path, save_path=save_path, overwrite=overwrite)
            if hasattr(self, '_semitones'): return
            if hasattr(self, '_window_size'): return
            if hasattr(self, '_h'): return
            self._semitones = float(semitones)
            self._window_size = window_size
            self._h = h
            self._save_path = save_path
            self._overwrite = overwrite

        def _process_logic(self):
            wav_bytes = _build_with_fallback(self._path, self._file_bytes, AudioPitch, semitones=self._semitones, window_size=self._window_size, h=self._h)
            if self._save_path:
                _try_save_processed_wav(wav_bytes, self._save_path, self._overwrite)
            return wav_bytes

        def __repr__(self):
            return "LazyAudioPitch({!r}, {:+} semitones)".format(self._path, self._semitones)


    class LazyAudioLofi(_LazyAudioBase):
        _cache = {}
        _cache_lock = threading.Lock()

        def __new__(cls, path, bit_depth=8, rate_divisor=4, save_path=None, overwrite=False):
            key = (path, int(bit_depth), int(rate_divisor))
            with cls._cache_lock:
                if key in cls._cache:
                    return cls._cache[key]
                inst = super(LazyAudioLofi, cls).__new__(cls)
                cls._cache[key] = inst
            return inst

        def __init__(self, path, bit_depth=8, rate_divisor=4, save_path=None, overwrite=False):
            super(LazyAudioLofi, self).__init__(path, save_path=save_path, overwrite=overwrite)
            if hasattr(self, '_bit_depth'): return
            if hasattr(self, '_rate_divisor'): return
            self._bit_depth = int(bit_depth)
            self._rate_divisor = int(rate_divisor)
            self._save_path = save_path
            self._overwrite = overwrite

        def _process_logic(self):
            wav_bytes = _build_with_fallback(self._path, self._file_bytes, AudioLofi, bit_depth=self._bit_depth, rate_divisor=self._rate_divisor)
            if self._save_path:
                _try_save_processed_wav(wav_bytes, self._save_path, self._overwrite)
            return wav_bytes

        def __repr__(self):
            return "LazyAudioLofi({!r}, bit_depth={}, rate_divisor={})".format(self._path, self._bit_depth, self._rate_divisor)


    class LazyAudioTremolo(_LazyAudioBase):
        _cache = {}
        _cache_lock = threading.Lock()

        def __new__(cls, path, rate_hz=5.0, depth=0.5, waveshape=0, save_path=None, overwrite=False):
            key = (path, float(rate_hz), float(depth), int(waveshape))
            with cls._cache_lock:
                if key in cls._cache:
                    return cls._cache[key]
                inst = super(LazyAudioTremolo, cls).__new__(cls)
                cls._cache[key] = inst
            return inst

        def __init__(self, path, rate_hz=5.0, depth=0.5, waveshape=0, save_path=None, overwrite=False):
            super(LazyAudioTremolo, self).__init__(path, save_path=save_path, overwrite=overwrite)
            if hasattr(self, '_rate_hz'): return
            if hasattr(self, '_depth'): return
            if hasattr(self, '_waveshape'): return
            self._rate_hz = float(rate_hz)
            self._depth = float(depth)
            self._waveshape = int(waveshape)
            self._save_path = save_path
            self._overwrite = overwrite

        def _process_logic(self):
            wav_bytes = _build_with_fallback(self._path, self._file_bytes, AudioTremolo, rate_hz=self._rate_hz, depth=self._depth, waveshape=self._waveshape)
            if self._save_path:
                _try_save_processed_wav(wav_bytes, self._save_path, self._overwrite)
            return wav_bytes

        def __repr__(self):
            return "LazyAudioTremolo({!r}, rate_hz={}, depth={}, waveshape={})".format(self._path, self._rate_hz, self._depth, self._waveshape)


    class LazyAudioFlanger(_LazyAudioBase):
        _cache = {}
        _cache_lock = threading.Lock()

        def __new__(cls, path, rate_hz=0.5, depth_ms=5.0, feedback=0.5, manual_ms=1.0, mix=0.5, save_path=None, overwrite=False):
            key = (path, float(rate_hz), float(depth_ms), float(feedback), float(manual_ms), float(mix))
            with cls._cache_lock:
                if key in cls._cache:
                    return cls._cache[key]
                inst = super(LazyAudioFlanger, cls).__new__(cls)
                cls._cache[key] = inst
            return inst

        def __init__(self, path, rate_hz=0.5, depth_ms=5.0, feedback=0.5, manual_ms=1.0, mix=0.5, save_path=None, overwrite=False):
            super(LazyAudioFlanger, self).__init__(path, save_path=save_path, overwrite=overwrite)
            if hasattr(self, '_rate_hz'): return
            if hasattr(self, '_depth_ms'): return
            if hasattr(self, '_feedback'): return
            if hasattr(self, '_manual_ms'): return
            if hasattr(self, '_mix'): return
            self._rate_hz = float(rate_hz)
            self._depth_ms = float(depth_ms)
            self._feedback = float(feedback)
            self._manual_ms = float(manual_ms)
            self._mix = float(mix)
            self._save_path = save_path
            self._overwrite = overwrite

        def _process_logic(self):
            wav_bytes = _build_with_fallback(self._path, self._file_bytes, AudioFlanger, rate_hz=self._rate_hz, depth_ms=self._depth_ms, feedback=self._feedback, manual_ms=self._manual_ms, mix=self._mix)
            if self._save_path:
                _try_save_processed_wav(wav_bytes, self._save_path, self._overwrite)
            return wav_bytes

        def __repr__(self):
            return ("LazyAudioFlanger({!r}, rate_hz={}, depth_ms={}, "
                    "feedback={}, manual_ms={}, mix={})").format(self._path, self._rate_hz, self._depth_ms, self._feedback, self._manual_ms, self._mix)


    class LazyAudioChorus(_LazyAudioBase):
        _cache = {}
        _cache_lock = threading.Lock()

        def __new__(cls, path, rate_hz=0.5, depth_ms=5.0, manual_ms=25.0, mix=0.5, voices=3, save_path=None, overwrite=False):
            key = (path, float(rate_hz), float(depth_ms), float(manual_ms), float(mix), int(voices))
            with cls._cache_lock:
                if key in cls._cache:
                    return cls._cache[key]
                inst = super(LazyAudioChorus, cls).__new__(cls)
                cls._cache[key] = inst
            return inst

        def __init__(self, path, rate_hz=0.5, depth_ms=5.0, manual_ms=25.0, mix=0.5, voices=3, save_path=None, overwrite=False):
            super(LazyAudioChorus, self).__init__(path, save_path=save_path, overwrite=overwrite)
            if hasattr(self, '_rate_hz'): return
            if hasattr(self, '_depth_ms'): return
            if hasattr(self, '_manual_ms'): return
            if hasattr(self, '_mix'): return
            if hasattr(self, '_voices'): return
            self._rate_hz = float(rate_hz)
            self._depth_ms = float(depth_ms)
            self._manual_ms = float(manual_ms)
            self._mix = float(mix)
            self._voices = int(voices)
            self._save_path = save_path
            self._overwrite = overwrite

        def _process_logic(self):
            wav_bytes = _build_with_fallback(self._path, self._file_bytes, AudioChorus, rate_hz=self._rate_hz, depth_ms=self._depth_ms, manual_ms=self._manual_ms, mix=self._mix, voices=self._voices)
            if self._save_path:
                _try_save_processed_wav(wav_bytes, self._save_path, self._overwrite)
            return wav_bytes

        def __repr__(self):
            return ("LazyAudioChorus({!r}, rate_hz={}, depth_ms={}, "
                    "manual_ms={}, mix={}, voices={})").format(self._path, self._rate_hz, self._depth_ms, self._manual_ms, self._mix, self._voices)


    class LazyAudioCompressor(_LazyAudioBase):
        _cache = {}
        _cache_lock = threading.Lock()

        def __new__(cls, path, threshold_db=-20.0, ratio=4.0, attack_ms=10.0, release_ms=100.0, makeup_gain_db=0.0, knee_width_db=0.0, save_path=None, overwrite=False):
            key = (path, float(threshold_db), float(ratio), float(attack_ms), float(release_ms), float(makeup_gain_db), float(knee_width_db))
            with cls._cache_lock:
                if key in cls._cache:
                    return cls._cache[key]
                inst = super(LazyAudioCompressor, cls).__new__(cls)
                cls._cache[key] = inst
            return inst

        def __init__(self, path, threshold_db=-20.0, ratio=4.0, attack_ms=10.0, release_ms=100.0, makeup_gain_db=0.0, knee_width_db=0.0, save_path=None, overwrite=False):
            super(LazyAudioCompressor, self).__init__(path, save_path=save_path, overwrite=overwrite)
            if hasattr(self, '_threshold_db'): return
            if hasattr(self, '_ratio'): return
            if hasattr(self, '_attack_ms'): return
            if hasattr(self, '_release_ms'): return
            if hasattr(self, '_makeup_gain_db'): return
            if hasattr(self, '_knee_width_db'): return
            self._threshold_db = float(threshold_db)
            self._ratio = float(ratio)
            self._attack_ms = float(attack_ms)
            self._release_ms = float(release_ms)
            self._makeup_gain_db = float(makeup_gain_db)
            self._knee_width_db = float(knee_width_db)
            self._save_path = save_path
            self._overwrite = overwrite

        def _process_logic(self):
            wav_bytes = _build_with_fallback(self._path, self._file_bytes, AudioCompressor,
                threshold_db=self._threshold_db, ratio=self._ratio,
                attack_ms=self._attack_ms, release_ms=self._release_ms,
                makeup_gain_db=self._makeup_gain_db, knee_width_db=self._knee_width_db)
            if self._save_path:
                _try_save_processed_wav(wav_bytes, self._save_path, self._overwrite)
            return wav_bytes

        def __repr__(self):
            return ("LazyAudioCompressor({!r}, threshold_db={}, ratio={}, "
                    "attack_ms={}, release_ms={}, makeup_gain_db={}, knee_width_db={})").format(self._path, self._threshold_db, self._ratio, self._attack_ms, self._release_ms, self._makeup_gain_db, self._knee_width_db)


    class LazyAudioOverdrive(_LazyAudioBase):
        _cache = {}
        _cache_lock = threading.Lock()

        def __new__(cls, path, drive=1.0, character=0.0, mix=0.5, save_path=None, overwrite=False):
            key = (path, float(drive), float(character), float(mix))
            with cls._cache_lock:
                if key in cls._cache:
                    return cls._cache[key]
                inst = super(LazyAudioOverdrive, cls).__new__(cls)
                cls._cache[key] = inst
            return inst

        def __init__(self, path, drive=1.0, character=0.0, mix=0.5, save_path=None, overwrite=False):
            super(LazyAudioOverdrive, self).__init__(path, save_path=save_path, overwrite=overwrite)
            if hasattr(self, '_drive'): return
            if hasattr(self, '_character'): return
            if hasattr(self, '_mix'): return
            self._drive = float(drive)
            self._character = float(character)
            self._mix = float(mix)
            self._save_path = save_path
            self._overwrite = overwrite

        def _process_logic(self):
            wav_bytes = _build_with_fallback(self._path, self._file_bytes, AudioOverdrive, drive=self._drive, character=self._character, mix=self._mix)
            if self._save_path:
                _try_save_processed_wav(wav_bytes, self._save_path, self._overwrite)
            return wav_bytes

        def __repr__(self):
            return ("LazyAudioOverdrive({!r}, drive={}, character={}, mix={})").format(self._path, self._drive, self._character, self._mix)


    class LazyAudioVibrato(_LazyAudioBase):
        _cache = {}
        _cache_lock = threading.Lock()

        def __new__(cls, path, rate_hz=5.0, depth_ms=5.0, manual_ms=5.0, mix=0.5, save_path=None, overwrite=False):
            key = (path, float(rate_hz), float(depth_ms), float(manual_ms), float(mix))
            with cls._cache_lock:
                if key in cls._cache:
                    return cls._cache[key]
                inst = super(LazyAudioVibrato, cls).__new__(cls)
                cls._cache[key] = inst
            return inst

        def __init__(self, path, rate_hz=5.0, depth_ms=5.0, manual_ms=5.0, mix=0.5, save_path=None, overwrite=False):
            super(LazyAudioVibrato, self).__init__(path, save_path=save_path, overwrite=overwrite)
            if hasattr(self, '_rate_hz'): return
            if hasattr(self, '_depth_ms'): return
            if hasattr(self, '_manual_ms'): return
            if hasattr(self, '_mix'): return
            self._rate_hz = float(rate_hz)
            self._depth_ms = float(depth_ms)
            self._manual_ms = float(manual_ms)
            self._mix = float(mix)
            self._save_path = save_path
            self._overwrite = overwrite

        def _process_logic(self):
            wav_bytes = _build_with_fallback(self._path, self._file_bytes, AudioVibrato, rate_hz=self._rate_hz, depth_ms=self._depth_ms, manual_ms=self._manual_ms, mix=self._mix)
            if self._save_path:
                _try_save_processed_wav(wav_bytes, self._save_path, self._overwrite)
            return wav_bytes

        def __repr__(self):
            return ("LazyAudioVibrato({!r}, rate_hz={}, depth_ms={}, manual_ms={}, mix={})").format(self._path, self._rate_hz, self._depth_ms, self._manual_ms, self._mix)


    class LazyAudioDelay(_LazyAudioBase):
        _cache = {}
        _cache_lock = threading.Lock()

        def __new__(cls, path, delay_ms=100.0, feedback=0.3, wet=0.5, pan=0.0, save_path=None, overwrite=False):
            key = (path, float(delay_ms), float(feedback), float(wet), float(pan))
            with cls._cache_lock:
                if key in cls._cache:
                    return cls._cache[key]
                inst = super(LazyAudioDelay, cls).__new__(cls)
                cls._cache[key] = inst
            return inst

        def __init__(self, path, delay_ms=100.0, feedback=0.3, wet=0.5, pan=0.0, save_path=None, overwrite=False):
            super(LazyAudioDelay, self).__init__(path, save_path=save_path, overwrite=overwrite)
            if hasattr(self, '_delay_ms'): return
            if hasattr(self, '_feedback'): return
            if hasattr(self, '_wet'): return
            if hasattr(self, '_pan'): return
            self._delay_ms = float(delay_ms)
            self._feedback = float(feedback)
            self._wet = float(wet)
            self._pan = float(pan)
            self._save_path = save_path
            self._overwrite = overwrite

        def _process_logic(self):
            wav_bytes = _build_with_fallback(self._path, self._file_bytes, AudioDelay, delay_ms=self._delay_ms, feedback=self._feedback, wet=self._wet, pan=self._pan)
            if self._save_path:
                _try_save_processed_wav(wav_bytes, self._save_path, self._overwrite)
            return wav_bytes

        def __repr__(self):
            return ("LazyAudioDelay({!r}, delay_ms={}, feedback={}, "
                    "wet={}, pan={})").format(self._path, self._delay_ms, self._feedback, self._wet, self._pan)


    class LazyAudioRingMod(_LazyAudioBase):
        _cache = {}
        _cache_lock = threading.Lock()

        def __new__(cls, path, carrier_hz=440.0, mix=1.0, save_path=None, overwrite=False):
            key = (path, float(carrier_hz), float(mix))
            with cls._cache_lock:
                if key in cls._cache:
                    return cls._cache[key]
                inst = super(LazyAudioRingMod, cls).__new__(cls)
                cls._cache[key] = inst
            return inst

        def __init__(self, path, carrier_hz=440.0, mix=1.0, save_path=None, overwrite=False):
            super(LazyAudioRingMod, self).__init__(path, save_path=save_path, overwrite=overwrite)
            if hasattr(self, '_carrier_hz'): return
            if hasattr(self, '_mix'): return
            self._carrier_hz = float(carrier_hz)
            self._mix = float(mix)
            self._save_path = save_path
            self._overwrite = overwrite

        def _process_logic(self):
            wav_bytes = _build_with_fallback(self._path, self._file_bytes, AudioRingMod, carrier_hz=self._carrier_hz, mix=self._mix)
            if self._save_path:
                _try_save_processed_wav(wav_bytes, self._save_path, self._overwrite)
            return wav_bytes

        def __repr__(self):
            return "LazyAudioRingMod({!r}, carrier_hz={}, mix={})".format(self._path, self._carrier_hz, self._mix)


    class LazyAudioDeesser(_LazyAudioBase):
        _cache = {}
        _cache_lock = threading.Lock()

        def __new__(cls, path, threshold_db=-30.0, ratio=4.0, attack_ms=1.0, release_ms=10.0, freq_low_hz=4000.0, freq_high_hz=8000.0, reduction_db=12.0, pre_delay_ms=2.5, save_path=None, overwrite=False):
            key = (path, float(threshold_db), float(ratio), float(attack_ms), float(release_ms), float(freq_low_hz), float(freq_high_hz), float(reduction_db), float(pre_delay_ms))
            with cls._cache_lock:
                if key in cls._cache:
                    return cls._cache[key]
                inst = super(LazyAudioDeesser, cls).__new__(cls)
                cls._cache[key] = inst
            return inst

        def __init__(self, path, threshold_db=-30.0, ratio=4.0, attack_ms=1.0, release_ms=10.0, freq_low_hz=4000.0, freq_high_hz=8000.0, reduction_db=12.0, pre_delay_ms=2.5, save_path=None, overwrite=False):
            super(LazyAudioDeesser, self).__init__(path, save_path=save_path, overwrite=overwrite)
            if hasattr(self, '_threshold_db'): return
            if hasattr(self, '_ratio'): return
            if hasattr(self, '_attack_ms'): return
            if hasattr(self, '_release_ms'): return
            if hasattr(self, '_freq_low_hz'): return
            if hasattr(self, '_freq_high_hz'): return
            if hasattr(self, '_reduction_db'): return
            if hasattr(self, '_pre_delay_ms'): return
            self._threshold_db = float(threshold_db)
            self._ratio = float(ratio)
            self._attack_ms = float(attack_ms)
            self._release_ms = float(release_ms)
            self._freq_low_hz = float(freq_low_hz)
            self._freq_high_hz = float(freq_high_hz)
            self._reduction_db = float(reduction_db)
            self._pre_delay_ms = float(pre_delay_ms)
            self._save_path = save_path
            self._overwrite = overwrite

        def _process_logic(self):
            wav_bytes = _build_with_fallback(self._path, self._file_bytes, AudioDeesser, threshold_db=self._threshold_db, ratio=self._ratio, attack_ms=self._attack_ms, release_ms=self._release_ms,
                freq_low_hz=self._freq_low_hz, freq_high_hz=self._freq_high_hz, reduction_db=self._reduction_db, pre_delay_ms=self._pre_delay_ms)
            if self._save_path:
                _try_save_processed_wav(wav_bytes, self._save_path, self._overwrite)
            return wav_bytes

        def __repr__(self):
            return ("LazyAudioDeesser({!r}, threshold_db={}, ratio={}, "
                    "attack_ms={}, release_ms={}, freq_low={}, freq_high={}, "
                    "reduction_db={}, pre_delay_ms={})").format(self._path, self._threshold_db, self._ratio, self._attack_ms, self._release_ms,
                    self._freq_low_hz, self._freq_high_hz, self._reduction_db, self._pre_delay_ms)


    class LazyAudioReverb(_LazyAudioBase):
        _cache = {}
        _cache_lock = threading.Lock()

        def __new__(cls, path, decay_time_ms=2000.0, dampening_hz=800.0, wet=0.5, save_path=None, overwrite=False):
            key = (path, float(decay_time_ms), float(dampening_hz), float(wet))
            with cls._cache_lock:
                if key in cls._cache:
                    return cls._cache[key]
                inst = super(LazyAudioReverb, cls).__new__(cls)
                cls._cache[key] = inst
            return inst

        def __init__(self, path, decay_time_ms=2000.0, dampening_hz=800.0, wet=0.5, save_path=None, overwrite=False):
            super(LazyAudioReverb, self).__init__(path, save_path=save_path, overwrite=overwrite)
            if hasattr(self, '_decay'): return
            if hasattr(self, '_damp'): return
            if hasattr(self, '_wet'): return
            self._decay = float(decay_time_ms)
            self._damp = float(dampening_hz)
            self._wet = float(wet)
            self._save_path = save_path
            self._overwrite = overwrite

        def _process_logic(self):
            wav_bytes = _build_with_fallback(self._path, self._file_bytes, AudioReverb, decay_time_ms=self._decay, dampening_hz=self._damp, wet=self._wet)
            if self._save_path:
                _try_save_processed_wav(wav_bytes, self._save_path, self._overwrite)
            return wav_bytes

        def __repr__(self):
            return ("LazyAudioReverb({!r}, decay={}, damp={}, wet={})").format(self._path, self._decay, self._damp, self._wet)


    class LazyAudioReverbSwell(_LazyAudioBase):
        _cache = {}
        _cache_lock = threading.Lock()

        def __new__(cls, path, decay_time_ms=2000.0, n_taps=8, feedback=0.7, rise_shape=0.0, mix=0.5, save_path=None, overwrite=False):
            key = (path, float(decay_time_ms), int(n_taps), float(feedback), float(rise_shape), float(mix))
            with cls._cache_lock:
                if key in cls._cache:
                    return cls._cache[key]
                inst = super(LazyAudioReverbSwell, cls).__new__(cls)
                cls._cache[key] = inst
            return inst

        def __init__(self, path, decay_time_ms=2000.0, n_taps=8, feedback=0.7, rise_shape=0.0, mix=0.5, save_path=None, overwrite=False):
            super(LazyAudioReverbSwell, self).__init__(path, save_path=save_path, overwrite=overwrite)
            if hasattr(self, '_decay_time_ms'): return
            if hasattr(self, '_n_taps'): return
            if hasattr(self, '_feedback'): return
            if hasattr(self, '_rise_shape'): return
            if hasattr(self, '_mix'): return
            self._decay_time_ms = float(decay_time_ms)
            self._n_taps = int(n_taps)
            self._feedback = float(feedback)
            self._rise_shape = float(rise_shape)
            self._mix = float(mix)
            self._save_path = save_path
            self._overwrite = overwrite

        def _process_logic(self):
            wav_bytes = _build_with_fallback(self._path, self._file_bytes, AudioReverbSwell,
                    decay_time_ms=self._decay_time_ms, n_taps=self._n_taps, feedback=self._feedback, rise_shape=self._rise_shape, mix=self._mix)
            if self._save_path:
                _try_save_processed_wav(wav_bytes, self._save_path, self._overwrite)
            return wav_bytes

        def __repr__(self):
            return ("LazyAudioReverbSwell({!r}, decay_time_ms={}, n_taps={}, "
                    "feedback={}, rise_shape={}, mix={})").format(self._path, self._decay_time_ms, self._n_taps, self._feedback, self._rise_shape, self._mix)


    class LazyAudioPhaser(_LazyAudioBase):
        _cache = {}
        _cache_lock = threading.Lock()

        def __new__(cls, path, rate_hz=0.5, depth=1.0, stages=8, resonance=0.5, mix=0.5, save_path=None, overwrite=False):
            key = (path, float(rate_hz), float(depth), int(stages), float(resonance), float(mix))
            with cls._cache_lock:
                if key in cls._cache:
                    return cls._cache[key]
                inst = super(LazyAudioPhaser, cls).__new__(cls)
                cls._cache[key] = inst
            return inst

        def __init__(self, path, rate_hz=0.5, depth=1.0, stages=8, resonance=0.5, mix=0.5, save_path=None, overwrite=False):
            super(LazyAudioPhaser, self).__init__(path, save_path=save_path, overwrite=overwrite)
            if hasattr(self, '_rate_hz'): return
            if hasattr(self, '_depth'): return
            if hasattr(self, '_stages'): return
            if hasattr(self, '_resonance'): return
            if hasattr(self, '_mix'): return
            self._rate_hz = float(rate_hz)
            self._depth = float(depth)
            self._stages = int(stages)
            self._resonance = float(resonance)
            self._mix = float(mix)
            self._save_path = save_path
            self._overwrite = overwrite

        def _process_logic(self):
            wav_bytes = _build_with_fallback(self._path, self._file_bytes, AudioPhaser, rate_hz=self._rate_hz, depth=self._depth, stages=self._stages, resonance=self._resonance, mix=self._mix)
            if self._save_path:
                _try_save_processed_wav(wav_bytes, self._save_path, self._overwrite)
            return wav_bytes

        def __repr__(self):
            return ("LazyAudioPhaser({!r}, rate_hz={}, depth={}, stages={}, "
                    "resonance={}, mix={})").format(self._path, self._rate_hz, self._depth, self._stages, self._resonance, self._mix)


    class LazyAudioReverse(_LazyAudioBase):
        _cache = {}
        _cache_lock = threading.Lock()

        def __new__(cls, path, save_path=None, overwrite=False):
            key = (path,)
            with cls._cache_lock:
                if key in cls._cache:
                    return cls._cache[key]
                inst = super(LazyAudioReverse, cls).__new__(cls)
                cls._cache[key] = inst
            return inst

        def __init__(self, path, save_path=None, overwrite=False):
            super(LazyAudioReverse, self).__init__(path, save_path=save_path, overwrite=overwrite)
            self._save_path = save_path
            self._overwrite = overwrite

        def _process_logic(self):
            wav_bytes = _build_with_fallback(self._path, self._file_bytes, AudioReverse)
            if self._save_path:
                _try_save_processed_wav(wav_bytes, self._save_path, self._overwrite)
            return wav_bytes

        def __repr__(self):
            return "LazyAudioReverse({!r})".format(self._path)


    class LazyAudioDither(_LazyAudioBase):
        _cache = {}
        _cache_lock = threading.Lock()

        def __new__(cls, path, noise_floor_db=-90.0, save_path=None, overwrite=False):
            key = (path, float(noise_floor_db))
            with cls._cache_lock:
                if key in cls._cache:
                    return cls._cache[key]
                inst = super(LazyAudioDither, cls).__new__(cls)
                cls._cache[key] = inst
            return inst

        def __init__(self, path, noise_floor_db=-90.0, save_path=None, overwrite=False):
            super(LazyAudioDither, self).__init__(path, save_path=save_path, overwrite=overwrite)
            if hasattr(self, '_noise_floor_db'): return
            self._noise_floor_db = float(noise_floor_db)
            self._save_path = save_path
            self._overwrite = overwrite

        def _process_logic(self):
            wav_bytes = _build_with_fallback(self._path, self._file_bytes, AudioDither, noise_floor_db=self._noise_floor_db)
            if self._save_path:
                _try_save_processed_wav(wav_bytes, self._save_path, self._overwrite)
            return wav_bytes

        def __repr__(self):
            return "LazyAudioDither({!r}, noise_floor_db={})".format(self._path, self._noise_floor_db)


    class LazyAudioStereoImager(_LazyAudioBase):
        _cache = {}
        _cache_lock = threading.Lock()

        def __new__(cls, path, mid_gain_db=0.0, side_gain_db=0.0, mix=1.0, save_path=None, overwrite=False):
            key = (path, float(mid_gain_db), float(side_gain_db), float(mix))
            with cls._cache_lock:
                if key in cls._cache:
                    return cls._cache[key]
                inst = super(LazyAudioStereoImager, cls).__new__(cls)
                cls._cache[key] = inst
            return inst

        def __init__(self, path, mid_gain_db=0.0, side_gain_db=0.0, mix=1.0, save_path=None, overwrite=False):
            super(LazyAudioStereoImager, self).__init__(path, save_path=save_path, overwrite=overwrite)
            if hasattr(self, '_mid_gain_db'): return
            self._mid_gain_db = float(mid_gain_db)
            self._side_gain_db = float(side_gain_db)
            self._mix = float(mix)
            self._save_path = save_path
            self._overwrite = overwrite

        def _process_logic(self):
            wav_bytes = _build_with_fallback(self._path, self._file_bytes, AudioStereoImager, mid_gain_db=self._mid_gain_db, side_gain_db=self._side_gain_db, mix=self._mix)
            if self._save_path:
                _try_save_processed_wav(wav_bytes, self._save_path, self._overwrite)
            return wav_bytes

        def __repr__(self):
            return "LazyAudioStereoImager({!r}, mid={}, side={}, mix={})".format(self._path, self._mid_gain_db, self._side_gain_db, self._mix)


    class LazyAudioAutowah(_LazyAudioBase):
        _cache = {}
        _cache_lock = threading.Lock()

        def __new__(cls, path, attack_ms=10.0, release_ms=100.0, min_freq=200.0, max_freq=4000.0, resonance=5.0, mix=0.5, save_path=None, overwrite=False):
            key = (path, float(attack_ms), float(release_ms), float(min_freq), float(max_freq), float(resonance), float(mix))
            with cls._cache_lock:
                if key in cls._cache:
                    return cls._cache[key]
                inst = super(LazyAudioAutowah, cls).__new__(cls)
                cls._cache[key] = inst
            return inst

        def __init__(self, path, attack_ms=10.0, release_ms=100.0, min_freq=200.0, max_freq=4000.0, resonance=5.0, mix=0.5, save_path=None, overwrite=False):
            super(LazyAudioAutowah, self).__init__(path, save_path=save_path, overwrite=overwrite)
            if hasattr(self, '_attack_ms'): return
            self._attack_ms = float(attack_ms)
            self._release_ms = float(release_ms)
            self._min_freq = float(min_freq)
            self._max_freq = float(max_freq)
            self._resonance = float(resonance)
            self._mix = float(mix)
            self._save_path = save_path
            self._overwrite = overwrite

        def _process_logic(self):
            wav_bytes = _build_with_fallback(self._path, self._file_bytes, AudioAutowah, attack_ms=self._attack_ms, release_ms=self._release_ms, min_freq=self._min_freq, max_freq=self._max_freq, resonance=self._resonance, mix=self._mix)
            if self._save_path:
                _try_save_processed_wav(wav_bytes, self._save_path, self._overwrite)
            return wav_bytes

        def __repr__(self):
            return "LazyAudioAutowah({!r}, attack={}, release={}, min={}, max={}, res={}, mix={})".format(self._path, self._attack_ms, self._release_ms, self._min_freq, self._max_freq, self._resonance, self._mix)


    class LazyAudioAutoPan(_LazyAudioBase):
        _cache = {}
        _cache_lock = threading.Lock()

        def __new__(cls, path, rate_hz=1.0, depth=1.0, wave=0, save_path=None, overwrite=False):
            key = (path, float(rate_hz), float(depth), int(wave))
            with cls._cache_lock:
                if key in cls._cache:
                    return cls._cache[key]
                inst = super(LazyAudioAutoPan, cls).__new__(cls)
                cls._cache[key] = inst
            return inst

        def __init__(self, path, rate_hz=1.0, depth=1.0, wave=0, save_path=None, overwrite=False):
            super(LazyAudioAutoPan, self).__init__(path, save_path=save_path, overwrite=overwrite)
            if hasattr(self, '_rate_hz'): return
            if hasattr(self, '_depth'): return
            if hasattr(self, '_wave'): return
            self._rate_hz = float(rate_hz)
            self._depth = float(depth)
            self._wave = int(wave)
            self._save_path = save_path
            self._overwrite = overwrite

        def _process_logic(self):
            wav_bytes = _build_with_fallback(self._path, self._file_bytes, AudioAutoPan, rate_hz=self._rate_hz, depth=self._depth, wave=self._wave)
            if self._save_path:
                _try_save_processed_wav(wav_bytes, self._save_path, self._overwrite)
            return wav_bytes

        def __repr__(self):
            return ("LazyAudioAutoPan({!r}, rate_hz={}, depth={}, wave={})").format(self._path, self._rate_hz, self._depth, self._wave)


    class LazyAudioGate(_LazyAudioBase):
        _cache = {}
        _cache_lock = threading.Lock()

        def __new__(cls, path, threshold_db=-40.0, hysteresis_db=6.0, attack_ms=1.0, hold_ms=100.0, release_ms=50.0, save_path=None, overwrite=False):
            key = (path, float(threshold_db), float(hysteresis_db), float(attack_ms), float(hold_ms), float(release_ms))
            with cls._cache_lock:
                if key in cls._cache:
                    return cls._cache[key]
                inst = super(LazyAudioGate, cls).__new__(cls)
                cls._cache[key] = inst
            return inst

        def __init__(self, path, threshold_db=-40.0, hysteresis_db=6.0, attack_ms=1.0, hold_ms=100.0, release_ms=50.0, save_path=None, overwrite=False):
            super(LazyAudioGate, self).__init__(path, save_path=save_path, overwrite=overwrite)
            if hasattr(self, '_threshold_db'): return
            if hasattr(self, '_hysteresis_db'): return
            if hasattr(self, '_attack_ms'): return
            if hasattr(self, '_hold_ms'): return
            if hasattr(self, '_release_ms'): return
            self._threshold_db = float(threshold_db)
            self._hysteresis_db = float(hysteresis_db)
            self._attack_ms = float(attack_ms)
            self._hold_ms = float(hold_ms)
            self._release_ms = float(release_ms)
            self._save_path = save_path
            self._overwrite = overwrite

        def _process_logic(self):
            wav_bytes = _build_with_fallback(self._path, self._file_bytes, AudioGate, threshold_db=self._threshold_db, hysteresis_db=self._hysteresis_db,
                attack_ms=self._attack_ms, hold_ms=self._hold_ms, release_ms=self._release_ms)
            if self._save_path:
                _try_save_processed_wav(wav_bytes, self._save_path, self._overwrite)
            return wav_bytes

        def __repr__(self):
            return ("LazyAudioGate({!r}, threshold_db={}, hysteresis_db={}, "
                    "attack_ms={}, hold_ms={}, release_ms={})").format(self._path, self._threshold_db, self._hysteresis_db, self._attack_ms, self._hold_ms, self._release_ms)


    class LazyAudioLimiter(_LazyAudioBase):
        _cache = {}
        _cache_lock = threading.Lock()

        def __new__(cls, path, threshold_db=-1.0, attack_ms=1.0, release_ms=50.0, save_path=None, overwrite=False):
            key = (path, float(threshold_db), float(attack_ms), float(release_ms))
            with cls._cache_lock:
                if key in cls._cache:
                    return cls._cache[key]
                inst = super(LazyAudioLimiter, cls).__new__(cls)
                cls._cache[key] = inst
            return inst

        def __init__(self, path, threshold_db=-1.0, attack_ms=1.0, release_ms=50.0, save_path=None, overwrite=False):
            super(LazyAudioLimiter, self).__init__(path, save_path=save_path, overwrite=overwrite)
            if hasattr(self, '_threshold_db'): return
            if hasattr(self, '_attack_ms'): return
            if hasattr(self, '_release_ms'): return
            self._threshold_db = float(threshold_db)
            self._attack_ms = float(attack_ms)
            self._release_ms = float(release_ms)
            self._save_path = save_path
            self._overwrite = overwrite

        def _process_logic(self):
            wav_bytes = _build_with_fallback(self._path, self._file_bytes, AudioLimiter, threshold_db=self._threshold_db, attack_ms=self._attack_ms, release_ms=self._release_ms)
            if self._save_path:
                _try_save_processed_wav(wav_bytes, self._save_path, self._overwrite)
            return wav_bytes

        def __repr__(self):
            return "LazyAudioLimiter({!r}, threshold_db={}, attack_ms={}, release_ms={})".format(self._path, self._threshold_db, self._attack_ms, self._release_ms)


    class LazyAudioEQ(_LazyAudioBase):
        _cache = {}
        _cache_lock = threading.Lock()

        def __new__(cls, path, gains_db=None, q=0.707, save_path=None, overwrite=False):
            if gains_db is None: gains_db = [0.0]*10
            key = (path, tuple(gains_db), float(q))
            with cls._cache_lock:
                if key in cls._cache:
                    return cls._cache[key]
                inst = super(LazyAudioEQ, cls).__new__(cls)
                cls._cache[key] = inst
            return inst

        def __init__(self, path, gains_db=None, q=0.707, save_path=None, overwrite=False):
            super(LazyAudioEQ, self).__init__(path, save_path=save_path, overwrite=overwrite)
            if hasattr(self, '_gains_db'): return
            if hasattr(self, '_q'): return
            self._gains_db = tuple(gains_db if gains_db else [0.0]*10)
            self._q = float(q)
            self._save_path = save_path
            self._overwrite = overwrite

        def _process_logic(self):
            wav_bytes = _build_with_fallback(self._path, self._file_bytes, AudioEQ, gains_db=self._gains_db, q=self._q)
            if self._save_path:
                _try_save_processed_wav(wav_bytes, self._save_path, self._overwrite)
            return wav_bytes

        def __repr__(self):
            return "LazyAudioEQ({!r}, gains={}, q={})".format(self._path, self._gains_db, self._q)


    # ------------------------------------------------------------------
    # LAZY factory classes
    # ------------------------------------------------------------------

    class LazyAudioAlter(_LazyAudioBase):
        """Lazy factory for deferred DSP effect dispatch."""
        _cache = {}
        _cache_lock = threading.Lock()

        def __new__(cls, path, effect="speed", save_path=None, overwrite=False, **kwargs):
            key = (path, effect, tuple(sorted(kwargs.items())))
            with cls._cache_lock:
                if key in cls._cache:
                    return cls._cache[key]
                inst = super(LazyAudioAlter, cls).__new__(cls)
                cls._cache[key] = inst
            return inst

        def __init__(self, path, effect="speed", save_path=None, overwrite=False, **kwargs):
            super(LazyAudioAlter, self).__init__(path)
            self._effect = effect
            self._kwargs = kwargs
            self._save_path = save_path
            self._overwrite = overwrite

        def _process_logic(self):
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
            cls = _effects.get(self._effect)
            if cls is None:
                raise ValueError("Unknown effect {!r}".format(self._effect))

            wav_bytes = _build_with_fallback(self._path, self._file_bytes, cls, **self._kwargs)

            if self._save_path:
                _try_save_processed_wav(wav_bytes, self._save_path, self._overwrite)

            return wav_bytes

        def __repr__(self):
            return "LazyAudioAlter({!r}, effect={!r})".format(self._path, self._effect)


    class LazyAudioChain(_LazyAudioBase):
        """Process multiple DSP effects sequentially in a background thread."""
        _cache = {}
        _cache_lock = threading.Lock()

        def __new__(cls, path, pipeline, save_path=None, overwrite=False):
            # pipeline: list of (EffectClass, kwargs_dict)
            def _make_hashable(v):
                if isinstance(v, list):
                    return tuple(v)
                if isinstance(v, dict):
                    return tuple(sorted((k, _make_hashable(val)) for k, val in v.items()))
                return v

            key = (path, tuple((c.__name__, tuple(sorted((k, _make_hashable(v)) for k, v in kwargs.items()))) for c, kw in pipeline))
            with cls._cache_lock:
                if key in cls._cache:
                    return cls._cache[key]
                inst = super(LazyAudioChain, cls).__new__(cls)
                cls._cache[key] = inst
            return inst

        def __init__(self, path, pipeline, save_path=None, overwrite=False):
            super(LazyAudioChain, self).__init__(path)
            self._pipeline = pipeline
            self._save_path = save_path
            self._overwrite = overwrite

        def _process_logic(self):
            # NOTE: Pipeline must use EAGER classes (AudioFlanger, AudioLofi, etc.)
            # Lazy classes do not expose ._build_wav_bytes() required by the chain engine.
            current_bytes = self._file_bytes
            for i, (eff_cls, kwargs) in enumerate(self._pipeline):
                if i == 0:
                    # First step: may need format fallback
                    current_bytes = _build_with_fallback(self._path, current_bytes, eff_cls, **kwargs)
                else:
                    # Subsequent steps: guaranteed WAV-in/WAV-out
                    current_bytes = eff_cls._build_wav_bytes(current_bytes, **kwargs)

            if self._save_path:
                _try_save_processed_wav(current_bytes, self._save_path, self._overwrite)
            return current_bytes

        def __repr__(self):
            return f"LazyAudioChain({self._path!r}, steps={len(self._pipeline)})"

    # Aliases for consistency with the Eager functions
    lazy_audio_alter = LazyAudioAlter
    lazy_audio_chain = LazyAudioChain
