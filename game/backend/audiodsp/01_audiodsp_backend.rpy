##############################################################################
# 01_audiodsp_backend.rpy
# Contains: Internal helpers, FFT, WAV I/O
##############################################################################

init -1500 python:

    import io
    import wave
    import math
    import cmath
    import array
    import sys
    import threading

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _read_wav_raw(path):
        """Read WAV file, return decoded PCM bytes (not the file blob)."""
        try:
            file_bytes = renpy.exports.file(path).read()
        except Exception:
            with open(path, "rb") as f:
                file_bytes = f.read()

        # Single pass: read header and frames together
        buf = io.BytesIO(file_bytes)
        with wave.open(buf, "rb") as wf:
            rate = wf.getframerate()
            n_channels = wf.getnchannels()
            sampwidth = wf.getsampwidth()
            pcm_bytes = wf.readframes(wf.getnframes())

        if sampwidth != 2:
            raise ValueError(
                "audio_dsp only supports 16-bit WAV files "
                "(got {}-bit).".format(sampwidth * 8)
            )
        return pcm_bytes, rate, n_channels, sampwidth


    def _read_wav_raw_from_bytes(file_bytes):
        """Parse an in-memory WAV blob. Returns (pcm_bytes, rate, n_channels, sampwidth)."""
        buf = io.BytesIO(file_bytes)
        with wave.open(buf, "rb") as wf:
            rate = wf.getframerate()
            n_channels = wf.getnchannels()
            sampwidth = wf.getsampwidth()
            pcm_bytes = wf.readframes(wf.getnframes())
        if sampwidth != 2:
            raise ValueError(
                "audio_dsp only supports 16-bit WAV files "
                "(got {}-bit).".format(sampwidth * 8)
            )
        return pcm_bytes, rate, n_channels, sampwidth


    def _wav_data_from_bytes(pcm_bytes, n_channels):
        """Unpack raw PCM bytes into a list of int16 samples. No WAV header expected."""
        samples = array.array('h', pcm_bytes)
        if sys.byteorder == 'big':
            samples.byteswap()
        if n_channels == 1:
            return samples.tolist(), n_channels
        else:
            data = [
                tuple(samples[i : i + n_channels])
                for i in range(0, len(samples), n_channels)
            ]
            return data, n_channels


    def _wav_write(data, rate, n_channels):
        """Encode sample list back to in-memory WAV bytes."""
        buf = io.BytesIO()
        with wave.open(buf, "wb") as wf:
            wf.setnchannels(n_channels)
            wf.setsampwidth(2)
            wf.setframerate(rate)

            if n_channels == 1:
                packed = array.array('h', data)
            else:
                flat = array.array('h')
                for frame in data:
                    flat.extend(frame)
                packed = flat

            if sys.byteorder == 'big':
                packed.byteswap()

            wf.writeframes(packed.tobytes())

        buf.seek(0)
        return buf.read()


    def _native_speed(file_bytes, factor):
        """
        Try the native audiodsp path.
        Returns wav_bytes on success, or None if unavailable/failed.
        Accepts any format the DLL supports (WAV, MP3, FLAC, OGG).
        """
        try:
            import audiodsp as _nd
            if not _nd.available():
                return None
            rate, n_ch, pcm = _nd.decode_to_pcm(file_bytes, factor)
            # Re-encode to WAV so AudioData / pygame mixer can consume it
            buf = io.BytesIO()
            with wave.open(buf, "wb") as wf:
                wf.setnchannels(n_ch)
                wf.setsampwidth(2)  # int16 = 2 bytes
                wf.setframerate(rate)
                wf.writeframes(pcm)
            buf.seek(0)
            return buf.read()
        except Exception:
            return None


    def _build_with_fallback(path, file_bytes, cls, **kwargs):
        """
        Try cls._build_wav_bytes(file_bytes, **kwargs).
        If file_bytes is not a valid 16-bit WAV and the native library
        cannot process it, automatically look for a same-name .wav fallback.
        Returns the final WAV bytes.
        """
        try:
            import audiodsp as _nd
            native = _nd.available()
        except Exception:
            native = False

        # If already a valid 16-bit WAV, pure-Python builders will work
        buf = io.BytesIO(file_bytes)
        try:
            with wave.open(buf, "rb") as wf:
                is_wav = wf.getsampwidth() == 2
        except Exception:
            is_wav = False

        if is_wav:
            return cls._build_wav_bytes(file_bytes, **kwargs)

        # Not a WAV - try native first (if available)
        if native:
            try:
                return cls._build_wav_bytes(file_bytes, **kwargs)
            except Exception:
                # Native failed (or class has no native path, e.g. AudioStretch)
                pass

        # Last resort: sidecar .wav fallback
        import os.path
        base_name, _ = os.path.splitext(path)
        wav_path = base_name + ".wav"
        if not renpy.loadable(wav_path):
            raise ValueError(
                "{}: input is not a 16-bit WAV file (got: '{}', "
                "and fallback '{}' does not exist).".format(cls.__name__, path, wav_path)
            )
        try:
            fb_bytes = renpy.exports.file(wav_path).read()
        except Exception:
            with open(wav_path, "rb") as f:
                fb_bytes = f.read()
        return cls._build_wav_bytes(fb_bytes, **kwargs)


    def _try_save_processed_wav(wav_bytes, save_path, overwrite=False):
        """Safely write processed WAV bytes to disk for pre-generation."""
        if not save_path or not wav_bytes:
            return False

        # Only active during development (and not on Web)
        if renpy.variant("web") or not renpy.config.developer:
            return False

        import os
        try:
            # Resolve relative paths to Ren'Py's safe directory
            if not os.path.isabs(save_path):
                base = getattr(renpy.config, 'savedir', '.')
                save_path = os.path.join(base, save_path)

            if not overwrite and os.path.exists(save_path):
                renpy.log(f"[audiodsp] Skipped save (already exists): {save_path}")
                return True

            os.makedirs(os.path.dirname(save_path) or '.', exist_ok=True)
            with open(save_path, 'wb') as f:
                f.write(wav_bytes)
            renpy.log(f"[audiodsp] Saved processed audio to: {save_path}")
            return True
        except Exception as e:
            try:
                renpy.log(f"[audiodsp] Save failed for {save_path}: {e}")
            except:
                pass
            return False


    # ------------------------------------------------------------------
    # Pure-Python FFT (power-of-2 only)
    # ------------------------------------------------------------------

    def _bit_reverse(x, n):
        bits = int(math.log2(n))
        result = 0
        for _ in range(bits):
            result = (result << 1) | (x & 1)
            x >>= 1
        return result


    def _fft(signal):
        n = len(signal)
        if n & (n - 1):
            raise ValueError("FFT length must be a power of 2 (got {})".format(n))

        bits = n.bit_length() - 1
        result = [signal[_bit_reverse(i, n)] for i in range(n)]
        length = 2
        while length <= n:
            half = length // 2
            # Precompute twiddles for this stage
            twiddles = [cmath.rect(1.0, -2.0 * math.pi * j / length) for j in range(half)]
            for i in range(0, n, length):
                for j in range(half):
                    u = result[i + j]
                    v = twiddles[j] * result[i + j + half]
                    result[i + j] = u + v
                    result[i + j + half] = u - v
            length *= 2
        return result


    def _ifft(signal):
        n = len(signal)
        conj = [x.conjugate() for x in signal]
        result = _fft(conj)
        return [x.conjugate() / n for x in result]
