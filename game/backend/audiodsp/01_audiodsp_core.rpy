##############################################################################
# 01_audiodsp_core.rpy
# Contains: Pure-Python DSP functions
# (used as fallback if the audiodsp lib is unsupported or not available)
##############################################################################

init -1400 python:

    # ------------------------------------------------------------------
    # DSP core (mono int16 lists)
    # ------------------------------------------------------------------

    def _speedx_mono(arr, factor):
        if factor <= 0:
            raise ValueError("factor must be positive")
        indices = []
        i = 0.0
        while i < len(arr):
            idx = int(round(i))
            if idx < len(arr):
                indices.append(idx)
            i += factor
        return [arr[idx] for idx in indices]


    def _stretch_mono(arr, f, window_size=2**13, h=2**11):
        if window_size & (window_size - 1):
            raise ValueError(
                "window_size must be a power of 2 for the pure-Python FFT "
                "(got {}).".format(window_size)
            )

        arr = [float(x) for x in arr]
        phase = [0.0] * window_size
        hanning_window = [
            0.5 * (1.0 - math.cos(2.0 * math.pi * i / (window_size - 1)))
            for i in range(window_size)
        ]

        out_len = int(len(arr) / f) + window_size
        result = [0.0] * out_len

        i = 0.0
        while i < len(arr) - (window_size + h):
            i_int = int(i)

            a1 = arr[i_int : i_int + window_size]
            a2 = arr[i_int + h : i_int + window_size + h]

            s1 = _fft([complex(hanning_window[j] * a1[j]) for j in range(window_size)])
            s2 = _fft([complex(hanning_window[j] * a2[j]) for j in range(window_size)])

            for k in range(window_size):
                denom = s1[k] if abs(s1[k]) >= 1e-8 else 1e-8
                ratio = s2[k] / denom
                phase[k] = (
                    phase[k] + math.atan2(ratio.imag, ratio.real)
                ) % (2.0 * math.pi)

            spectrum = [
                abs(s2[k]) * complex(math.cos(phase[k]), math.sin(phase[k]))
                for k in range(window_size)
            ]
            a2_rephased = _ifft(spectrum)

            i2 = int(i / f)
            for k in range(window_size):
                pos = i2 + k
                if pos < out_len:
                    result[pos] += hanning_window[k] * a2_rephased[k].real

            i += h * f

        # Safe clipping only
        return [int(max(-32768, min(32767, x))) for x in result]


    def _lofi_mono(arr, bit_depth=8, rate_divisor=4):
        """
        Bitcrush and/or downsample a mono int16 list in pure Python.
        bit_depth: 2-16, lower = crunchier
        rate_divisor: 1 = no change, 4 = quarter sample rate (sample & hold)
        """
        bit_depth = max(1, min(16, bit_depth))
        rate_divisor = max(1, rate_divisor)
        shift = 16 - bit_depth
        held = arr[0] if arr else 0
        result = []

        for i, s in enumerate(arr):
            if rate_divisor == 1 or (i % rate_divisor) == 0:
                held = s
            # bit crush: zero the low bits
            crushed = (held >> shift) << shift if shift > 0 else held
            # clamp (shouldn't be needed but keeps it safe)
            result.append(max(-32768, min(32767, crushed)))

        return result


    def _tremolo_mono(arr, sample_rate, rate_hz=5.0, depth=0.5, waveshape=0):
        """
        Apply tremolo (amplitude modulation) to a mono int16 list in pure Python.
        rate_hz: oscillation speed in Hz
        depth: 0.0 = no effect, 1.0 = drops to silence at trough
        waveshape: 0 = sine, 1 = triangle, 2 = square
        """
        rate_hz = max(0.001, rate_hz)
        depth = max(0.0, min(1.0, depth))
        two_pi = 2.0 * math.pi
        phase_inc = rate_hz / sample_rate
        phase = 0.0
        result = []

        for s in arr:
            p = phase % 1.0   # normalise to 0..1

            if waveshape == 2:    # square
                mod = 1.0 if p < 0.5 else 0.0
            elif waveshape == 1:  # triangle
                mod = p * 2.0 if p < 0.5 else 2.0 - p * 2.0
            else:                 # sine (default)
                mod = 0.5 + 0.5 * math.sin(two_pi * p)

            gain = 1.0 - depth * (1.0 - mod)
            sample = int(s * gain)
            result.append(max(-32768, min(32767, sample)))
            phase += phase_inc

        return result


    def _flanger_mono(arr, sample_rate, rate_hz=0.5, depth_ms=5.0, feedback=0.5, manual_ms=1.0, mix=0.5):
        """
        Pure-Python flanger for mono int16 list.
        rate_hz: LFO speed in Hz
        depth_ms: max delay modulation in ms (typically 0-15)
        feedback: feedback/resonance into delay line 0.0-0.95
        manual_ms: base/center delay in ms
        mix: wet/dry mix 0.0-1.0
        """
        rate_hz = max(0.001, rate_hz)
        depth_ms = max(0.0, depth_ms)
        feedback = max(0.0, min(0.99, feedback))
        manual_ms = max(0.0, manual_ms)
        mix = max(0.0, min(1.0, mix))

        max_delay_ms = manual_ms + depth_ms
        max_delay_samples = int((max_delay_ms / 1000.0) * sample_rate) + 2

        delay_line = [0.0] * max_delay_samples
        write_pos = 0
        phase = 0.0
        phase_inc = rate_hz / sample_rate
        two_pi = 2.0 * math.pi
        result = []

        for s in arr:
            input_s = float(s)

            delay_ms = manual_ms + depth_ms * math.sin(two_pi * phase)
            delay_ms = max(0.0, delay_ms)
            delay_samples = (delay_ms / 1000.0) * sample_rate
            delay_samples = min(delay_samples, max_delay_samples - 2)
            delay_samples = max(0.5, delay_samples)

            read_pos = write_pos - delay_samples
            while read_pos < 0:
                read_pos += max_delay_samples

            i0 = int(read_pos) % max_delay_samples
            i1 = (i0 + 1) % max_delay_samples
            frac = read_pos - int(read_pos)

            delayed = delay_line[i0] * (1.0 - frac) + delay_line[i1] * frac

            output = input_s * (1.0 - mix) + mix * delayed
            output = max(-32768.0, min(32767.0, output))
            result.append(int(output))

            delay_line[write_pos] = input_s + feedback * delayed
            write_pos = (write_pos + 1) % max_delay_samples
            phase += phase_inc
            phase %= 1.0

        return result


    def _chorus_mono(arr, sample_rate, rate_hz=0.5, depth_ms=5.0, manual_ms=25.0, mix=0.5, voices=3):
        """
        Pure-Python chorus for mono int16 list.
        rate_hz: LFO speed in Hz
        depth_ms: max delay modulation in ms (typically 5-15)
        manual_ms: base delay in ms (typically 20-30)
        mix: wet/dry mix 0.0-1.0
        voices: number of chorus voices 1-8
        """
        rate_hz = max(0.001, rate_hz)
        depth_ms = max(0.0, depth_ms)
        manual_ms = max(0.0, manual_ms)
        mix = max(0.0, min(1.0, mix))
        voices = max(1, min(8, voices))

        max_delay_ms = manual_ms + depth_ms
        max_delay_samples = int((max_delay_ms / 1000.0) * sample_rate) + 2

        delay_line = [0.0] * max_delay_samples
        write_pos = 0
        phase = 0.0
        phase_inc = rate_hz / sample_rate
        two_pi = 2.0 * math.pi
        result = []

        for s in arr:
            input_s = float(s)
            wet = 0.0

            for v in range(voices):
                voice_phase = phase + (v / voices)
                voice_phase %= 1.0

                delay_ms = manual_ms + depth_ms * math.sin(two_pi * voice_phase)
                delay_ms = max(0.0, delay_ms)
                delay_samples = (delay_ms / 1000.0) * sample_rate
                delay_samples = min(delay_samples, max_delay_samples - 2)
                delay_samples = max(0.5, delay_samples)

                read_pos = write_pos - delay_samples
                while read_pos < 0:
                    read_pos += max_delay_samples

                i0 = int(read_pos) % max_delay_samples
                i1 = (i0 + 1) % max_delay_samples
                frac = read_pos - int(read_pos)

                delayed = delay_line[i0] * (1.0 - frac) + delay_line[i1] * frac
                wet += delayed

            wet /= voices
            output = input_s * (1.0 - mix) + mix * wet
            output = max(-32768.0, min(32767.0, output))
            result.append(int(output))

            delay_line[write_pos] = input_s
            write_pos = (write_pos + 1) % max_delay_samples
            phase += phase_inc
            phase %= 1.0

        return result


    def _compressor_mono(arr, sample_rate, threshold_db=-20.0, ratio=4.0, attack_ms=10.0, release_ms=100.0, makeup_gain_db=0.0, knee_width_db=0.0):
        """
        Pure-Python compressor/expander for mono int16 list.
        ratio >= 1.0  -> compressor (reduces dynamic range above threshold)
        ratio <  1.0  -> expander / gate (increases dynamic range below threshold)

        Uses exponential soft-knee for transparent, broadcast-style compression.
        """
        ratio = max(0.01, ratio)
        attack_ms = max(0.01, attack_ms)
        release_ms = max(0.01, release_ms)

        threshold_lin = 32768.0 * (10.0 ** (threshold_db / 20.0))
        threshold_lin = max(1.0, threshold_lin)
        makeup_lin = 10.0 ** (makeup_gain_db / 20.0)

        attack_coeff = math.exp(-1.0 / ((attack_ms / 1000.0) * sample_rate))
        release_coeff = math.exp(-1.0 / ((release_ms / 1000.0) * sample_rate))

        gain_db = 0.0
        result = []

        for s in arr:
            sample = float(s)
            level = abs(sample)
            if level < 1.0:
                level = 1.0
            level_db = 20.0 * math.log10(level / 32768.0)

            slope = 1.0 - 1.0 / ratio
            knee = max(0.0, knee_width_db)

            if ratio >= 1.0:
                # Compressor
                if knee <= 0.0:
                    # Hard knee
                    desired_gain_db = ((threshold_db - level_db) * slope
                                       if level_db > threshold_db else 0.0)
                else:
                    # Exponential soft knee (broadcast/studio style)
                    if level_db > threshold_db + knee:
                        desired_gain_db = (threshold_db - level_db) * slope
                    elif level_db > threshold_db - knee:
                        # Smoothstep interpolation between hard knee points
                        x = (level_db - threshold_db) / knee
                        t = (x + 1.0) / 2.0  # 0 at -knee, 1 at +knee
                        t_smooth = t * t * (3.0 - 2.0 * t)  # smoothstep
                        desired_gain_db = (threshold_db - (threshold_db + knee * t_smooth * 2.0)) * slope
                    else:
                        desired_gain_db = 0.0
            else:
                # Expander
                if knee <= 0.0:
                    # Hard knee
                    desired_gain_db = ((threshold_db - level_db) * slope
                                       if level_db < threshold_db else 0.0)
                else:
                    # Exponential soft knee for expander
                    if level_db < threshold_db - knee:
                        desired_gain_db = (threshold_db - level_db) * slope
                    elif level_db < threshold_db + knee:
                        x = (threshold_db - level_db) / knee
                        t = (x + 1.0) / 2.0
                        t_smooth = t * t * (3.0 - 2.0 * t)
                        desired_gain_db = (threshold_db - (threshold_db - knee * t_smooth * 2.0)) * slope
                    else:
                        desired_gain_db = 0.0

            # Smooth with attack/release
            if desired_gain_db < gain_db:
                gain_db = attack_coeff * gain_db + (1.0 - attack_coeff) * desired_gain_db
            else:
                gain_db = release_coeff * gain_db + (1.0 - release_coeff) * desired_gain_db

            output = sample * (10.0 ** (gain_db / 20.0)) * makeup_lin
            result.append(int(max(-32768, min(32767, output))))

        return result


    def _overdrive_mono(arr, drive=1.0, character=0.0, mix=0.5):
        """
        Pure-Python overdrive/saturation for mono int16 list.
        drive:      input gain (1.0 = unity, higher = more distortion)
        character:  0.0 = soft clip (tanh, warm), 1.0 = hard clip (harsh)
        mix:        dry/wet mix 0.0-1.0
        """
        drive = max(0.0, drive)
        character = max(0.0, min(1.0, character))
        mix = max(0.0, min(1.0, mix))
        one_minus_char = 1.0 - character
        one_minus_mix = 1.0 - mix
        result = []

        for s in arr:
            x = s / 32768.0
            d = x * drive

            soft = math.tanh(d)

            hard = d
            if hard > 1.0:
                hard = 1.0
            elif hard < -1.0:
                hard = -1.0

            clipped = soft * one_minus_char + hard * character
            y = x * one_minus_mix + clipped * mix

            result.append(int(max(-32768, min(32767, y * 32768.0))))

        return result


    def _process_channels(data, fn, *args, **kwargs):
        if len(data) > 0 and isinstance(data[0], (list, tuple)):
            n_channels = len(data[0])
            channels = [
                [frame[ch] for frame in data]
                for ch in range(n_channels)
            ]
            processed = [fn(ch, *args, **kwargs) for ch in channels]
            min_len = min(len(c) for c in processed)
            return [
                tuple(c[i] for c in processed)
                for i in range(min_len)
            ]
        else:
            return fn(data, *args, **kwargs)


    def _vibrato_mono(arr, sample_rate, rate_hz=5.0, depth_ms=5.0, manual_ms=5.0, mix=0.5):
        """
        Pure-Python vibrato for mono int16 list.
        Pitch modulation via a modulated delay line.

        mix: dry/wet blend 0.0-1.0 (0.0 = dry only, 1.0 = wet only, 0.5 = equal blend)
        """
        rate_hz = max(0.001, rate_hz)
        depth_ms = max(0.0, depth_ms)
        manual_ms = max(0.0, manual_ms)
        mix = max(0.0, min(1.0, mix))
        one_minus_mix = 1.0 - mix

        max_delay_ms = manual_ms + depth_ms
        max_delay_samples = int((max_delay_ms / 1000.0) * sample_rate) + 2

        delay_line = [0.0] * max_delay_samples
        write_pos = 0
        phase = 0.0
        phase_inc = rate_hz / sample_rate
        two_pi = 2.0 * math.pi
        result = []

        for s in arr:
            input_s = float(s)

            delay_ms = manual_ms + depth_ms * math.sin(two_pi * phase)
            delay_ms = max(0.0, delay_ms)
            delay_samples = (delay_ms / 1000.0) * sample_rate
            delay_samples = min(delay_samples, max_delay_samples - 2)
            delay_samples = max(0.5, delay_samples)

            read_pos = write_pos - delay_samples
            while read_pos < 0:
                read_pos += max_delay_samples

            i0 = int(read_pos) % max_delay_samples
            i1 = (i0 + 1) % max_delay_samples
            frac = read_pos - int(read_pos)

            wet = delay_line[i0] * (1.0 - frac) + delay_line[i1] * frac
            output = input_s * one_minus_mix + wet * mix
            result.append(int(max(-32768, min(32767, output))))

            delay_line[write_pos] = input_s
            write_pos = (write_pos + 1) % max_delay_samples
            phase += phase_inc
            phase %= 1.0

        return result


    def _delay_wet_mono(arr, sample_rate, delay_ms=100.0, feedback=0.3):
        """
        Pure-Python feedback delay for mono int16 list.
        Returns the wet (delayed) signal only. The caller handles wet/dry mix.
        """
        delay_samples = int((delay_ms / 1000.0) * sample_rate)
        if delay_samples < 1:
            delay_samples = 1
        feedback = max(0.0, min(0.99, feedback))

        delay_line = [0.0] * delay_samples
        write_pos = 0
        result = []

        for s in arr:
            delayed = delay_line[write_pos]
            delay_line[write_pos] = s + delayed * feedback
            write_pos = (write_pos + 1) % delay_samples
            result.append(delayed)

        return result


    def _ringmod_mono(arr, sample_rate, carrier_hz=440.0, mix=1.0):
        """
        Pure-Python ring modulator for mono int16 list.
        Multiplies signal by a carrier sine wave.
        """
        carrier_hz = max(0.0, carrier_hz)
        mix = max(0.0, min(1.0, mix))
        phase_inc = carrier_hz / sample_rate
        phase = 0.0
        two_pi = 2.0 * math.pi
        result = []

        for s in arr:
            modulator = math.sin(two_pi * phase)
            output = s * ((1.0 - mix) + modulator * mix)
            result.append(int(max(-32768, min(32767, output))))
            phase += phase_inc
            phase %= 1.0

        return result


    def _deesser_mono(arr, sample_rate, threshold_db=-30.0, ratio=4.0, attack_ms=1.0, release_ms=10.0, freq_low_hz=4000.0, freq_high_hz=8000.0, reduction_db=12.0, pre_delay_ms=2.5):
        """
        Pure-Python de-esser for mono int16 list.
        Sidechain compressor: detects sibilance via single optimized bandpass.
        """
        ratio = max(0.01, ratio)
        attack_ms = max(0.01, attack_ms)
        release_ms = max(0.01, release_ms)
        freq_low_hz = max(200.0, freq_low_hz)
        freq_high_hz = min(sample_rate * 0.45, freq_high_hz)
        if freq_high_hz <= freq_low_hz:
            freq_high_hz = freq_low_hz + 2000.0
        reduction_db = max(0.0, min(40.0, reduction_db))
        pre_delay_ms = max(0.0, min(10.0, pre_delay_ms))

        attack_coeff = math.exp(-1.0 / ((attack_ms / 1000.0) * sample_rate))
        release_coeff = math.exp(-1.0 / ((release_ms / 1000.0) * sample_rate))

        # Filter design: single bandpass
        fc = math.sqrt(freq_low_hz * freq_high_hz)
        bw = freq_high_hz - freq_low_hz
        q = fc / bw if bw > 1.0 else 1.0
        q = max(0.1, min(10.0, q))
        f = 2.0 * math.sin(math.pi * fc / sample_rate)

        # Pre-delay buffer
        pre_delay_samples = max(1, min(512, int(pre_delay_ms * sample_rate / 1000.0)))
        pre_delay_buffer = [0.0] * pre_delay_samples
        pre_delay_pos = 0

        s1 = s2 = 0.0
        gain_reduction_db = 0.0
        result = []

        for s in arr:
            sample = float(s)

            # Write to pre-delay buffer and get delayed sample
            delayed_sample = pre_delay_buffer[pre_delay_pos]
            pre_delay_buffer[pre_delay_pos] = sample
            pre_delay_pos = (pre_delay_pos + 1) % pre_delay_samples

            # Single SVF Bandpass stage
            low = s1 + f * s2
            high = delayed_sample - low - q * s2
            band = f * high + s2
            s1 = low + f * band
            s2 = band
            bp_out = band

            # Envelope of bandpass output
            env = abs(bp_out)
            if env < 1e-6: env = 1e-6
            env_db = 20.0 * math.log10(env / 32768.0)

            # Desired gain reduction
            desired_gr = 0.0
            if env_db > threshold_db:
                excess = env_db - threshold_db
                desired_gr = -excess * (1.0 - 1.0 / ratio)
                if desired_gr < -reduction_db: desired_gr = -reduction_db

            # Smooth with attack/release
            if desired_gr < gain_reduction_db:
                gain_reduction_db = attack_coeff * gain_reduction_db + (1.0 - attack_coeff) * desired_gr
            else:
                gain_reduction_db = release_coeff * gain_reduction_db + (1.0 - release_coeff) * desired_gr

            # Apply to full signal
            gr_lin = 10.0 ** (gain_reduction_db / 20.0)
            output = sample * gr_lin
            result.append(int(max(-32768, min(32767, output))))

        return result


    def _reverb_mono(arr, sample_rate, decay_time_ms=2000.0, dampening_hz=800.0, wet=0.5):
        """
        Pure-Python Schroeder/Moorer reverb for mono int16 list.
        """
        decay_time_ms = max(50.0, decay_time_ms)
        dampening_hz = max(100.0, dampening_hz)
        wet = max(0.0, min(1.0, wet))
        dry = 1.0 - wet

        decay_scale = decay_time_ms / 1000.0
        #feedback = 0.5 ** decay_scale
        feedback = 0.996 ** (decay_scale * sample_rate * 0.001)
        alpha = 1.0 / (1.0 + (sample_rate / (2.0 * dampening_hz)))

        comb_delays_s = [0.020, 0.030, 0.040, 0.050]
        ap_delays_s = [0.005, 0.010]

        comb_buf = [[0.0] * (int(d * decay_scale * sample_rate) + 16) for d in comb_delays_s]
        ap_buf = [[0.0] * (int(d * decay_scale * sample_rate) + 16) for d in ap_delays_s]
        comb_lp = [0.0] * 4
        comb_wp = [0] * 4
        ap_wp = [0] * 2

        result = []
        for s in arr:
            input_s = float(s)
            wet_sum = 0.0

            # Comb filters (parallel)
            for c in range(4):
                d = len(comb_buf[c])
                wp = comb_wp[c]
                rp = wp % d
                delayed = comb_buf[c][rp]

                # First-order damping
                comb_lp[c] = comb_lp[c] + alpha * (delayed - comb_lp[c])
                damped = comb_lp[c]

                # Feedback and write to oldest slot
                comb_buf[c][rp] = input_s + feedback * damped
                comb_wp[c] = (rp + 1) % d
                wet_sum += damped

            # All-pass filters (series)
            ap_input = wet_sum
            for a in range(2):
                d = len(ap_buf[a])
                wp = ap_wp[a]
                rp = wp
                y_prev = ap_buf[a][rp]
                y_cur = y_prev + 0.5 * (ap_input - y_prev)
                ap_buf[a][rp] = y_cur
                ap_wp[a] = (rp + 1) % d
                ap_input = y_cur

            out = input_s * dry + ap_input * wet
            result.append(int(max(-32768, min(32767, out))))
        return result


    def _reverb_swell_mono(arr, sample_rate, decay_time_ms=2000.0, n_taps=8, feedback=0.7, rise_shape=0.0, mix=0.5):
        """
        Pure-Python reverse reverb / swell reverb for mono int16 list.
        Multi-tap delay with exponential spacing, reversed and enveloped.
        """
        decay_time_ms = max(10.0, decay_time_ms)
        n_taps = max(2, min(16, n_taps))
        feedback = max(0.0, min(0.95, feedback))
        rise_shape = max(0.0, min(1.0, rise_shape))
        mix = max(0.0, min(1.0, mix))

        total_decay_samples = int((decay_time_ms / 1000.0) * sample_rate)
        n_frames = len(arr)

        # Tap delays: exponentially spaced
        tap_delays = []
        tap_gains = []
        for t in range(n_taps):
            frac = (t + 1) / n_taps
            delay = int(total_decay_samples * frac * frac)
            if delay < 1:
                delay = 1
            tap_delays.append(delay)
            tap_gains.append((1.0 - frac) ** 0.5)

        # Delay lines
        delay_lines = [[0.0] * (d + 1) for d in tap_delays]
        write_pos = [0] * n_taps

        # Pass 1: generate forward reverb tail
        tail = [0.0] * total_decay_samples

        for i in range(n_frames):
            sample = float(arr[i])
            wet_sum = 0.0
            for t in range(n_taps):
                wp = write_pos[t]
                rp = (wp + len(delay_lines[t]) - tap_delays[t]) % len(delay_lines[t])
                delayed = delay_lines[t][rp]
                delay_lines[t][wp] = sample + delayed * feedback
                write_pos[t] = (wp + 1) % len(delay_lines[t])
                wet_sum += delayed * tap_gains[t]

            if i < total_decay_samples:
                tail[i] = wet_sum

        # Flush remaining decay
        for i in range(n_frames, total_decay_samples):
            wet_sum = 0.0
            for t in range(n_taps):
                wp = write_pos[t]
                rp = (wp + len(delay_lines[t]) - tap_delays[t]) % len(delay_lines[t])
                delayed = delay_lines[t][rp]
                delay_lines[t][wp] = delayed * feedback
                write_pos[t] = (wp + 1) % len(delay_lines[t])
                wet_sum += delayed * tap_gains[t]
            tail[i] = wet_sum

        # Pass 2: reverse and apply rising envelope
        tail.reverse()
        for i in range(total_decay_samples):
            frac = i / (total_decay_samples - 1) if total_decay_samples > 1 else 1.0
            if rise_shape > 0.5:
                envelope = frac * frac
            else:
                envelope = frac
            tail[i] *= envelope

        # Pass 3: mix with dry (tail starts before dry)
        pre_swell = total_decay_samples // 4
        result = [0] * n_frames  # Only allocate original length

        for i in range(n_frames + total_decay_samples):
            dry_idx = i - pre_swell
            dry = float(arr[dry_idx]) if 0 <= dry_idx < n_frames else 0.0

            wet = tail[i] if i < total_decay_samples else 0.0

            output = dry * (1.0 - mix) + wet * mix

            # Write back only if within original frame range (truncate)
            if pre_swell <= i < pre_swell + n_frames:
                result[i - pre_swell] = int(max(-32768, min(32767, output)))

        return result


    def _phaser_mono(arr, sample_rate, rate_hz=0.5, depth=1.0, stages=8, resonance=0.5, mix=0.5):
        """
        Pure-Python phaser for mono int16 list.
        Chain of modulated allpass filters with feedback.
        """
        rate_hz = max(0.001, rate_hz)
        depth = max(0.0, min(1.0, depth))
        stages = max(2, min(24, stages))
        if stages % 2 != 0:
            stages += 1
        resonance = max(0.0, min(0.99, resonance))
        mix = max(0.0, min(1.0, mix))

        min_freq = 200.0
        max_freq = min(16000.0 * depth, sample_rate * 0.45)
        if max_freq < min_freq + 100.0:
            max_freq = min_freq + 100.0

        phase_inc = rate_hz / sample_rate
        phase = 0.0
        two_pi = 2.0 * math.pi

        # Allpass states: one per stage
        ap_states = [0.0] * stages
        feedback_state = 0.0
        result = []

        for s in arr:
            input_s = s / 32768.0

            # LFO
            lfo = 0.5 + 0.5 * math.sin(two_pi * phase)
            fc = min_freq + lfo * (max_freq - min_freq)

            # Allpass coefficient
            tan_term = math.tan(math.pi * fc / sample_rate)
            g = (tan_term - 1.0) / (tan_term + 1.0)

            # Feedback
            input_s += feedback_state * resonance

            # Cascade allpass stages
            ap_out = input_s
            for i in range(stages):
                # y = -g * x + state; state = x + g * y
                x = ap_out
                ap_out = -g * x + ap_states[i]
                ap_states[i] = x + g * ap_out

            # Notch: dry - wet (classic phaser output)
            output = input_s * (1.0 - mix) + (input_s - ap_out) * mix

            # Clamp feedback
            output = max(-1.0, min(1.0, output))
            feedback_state = output

            result.append(int(max(-32768, min(32767, output * 32768.0))))

            phase += phase_inc
            phase %= 1.0

        return result


    def _reverse_mono(arr):
        """Pure-Python reverse for mono int16 list."""
        return arr[::-1]


    def _dither_mono(arr, noise_floor_db=-90.0):
        """TPDF Dithering fallback."""
        if noise_floor_db > -12.0:
            noise_floor_db = -12.0
        if noise_floor_db < -96.0:
            noise_floor_db = -96.0

        scale = 10.0 ** (noise_floor_db / 20.0)
        rng = 0x12345678
        MASK = 0xFFFFFFFF  # Ensure 32-bit wrapping
        result = []

        for s in arr:
            # XorShift32
            rng ^= (rng << 13) & MASK
            rng ^= (rng >> 17) & MASK
            rng ^= (rng << 5) & MASK
            r1 = (rng & 0x7FFFFFFF) / 0x7FFFFFFF

            rng ^= (rng << 13) & MASK
            rng ^= (rng >> 17) & MASK
            rng ^= (rng << 5) & MASK
            r2 = (rng & 0x7FFFFFFF) / 0x7FFFFFFF

            # TPDF dither: sum of two uniforms, scaled to [-1, 1]
            noise = (r1 + r2 - 1.0) * scale * 32768.0
            out = s + noise
            result.append(int(max(-32768, min(32767, out))))

        return result


    def _stereo_imager_stereo(data, mid_gain_db=0.0, side_gain_db=0.0, mix=1.0):
        """M/S stereo imager fallback (requires stereo data)."""
        if mid_gain_db < -60.0: mid_gain_db = -60.0
        if mid_gain_db > 12.0: mid_gain_db = 12.0
        if side_gain_db < -60.0: side_gain_db = -60.0
        if side_gain_db > 12.0: side_gain_db = 12.0
        if mix < 0.0: mix = 0.0
        if mix > 1.0: mix = 1.0

        mid_lin = 10.0 ** (mid_gain_db / 20.0)
        side_lin = 10.0 ** (side_gain_db / 20.0)
        dry = 1.0 - mix
        wet = mix
        result = []

        for l, r in data:
            m = (l + r) * 0.5
            s = (l - r) * 0.5
            m *= mid_lin
            s *= side_lin
            l_new = m + s
            r_new = m - s
            out_l = l * dry + l_new * wet
            out_r = r * dry + r_new * wet
            result.append((int(max(-32768, min(32767, out_l))),
                           int(max(-32768, min(32767, out_r)))))

        return result


    def _autowah_mono(arr, sample_rate, attack_ms=10.0, release_ms=100.0, min_freq=200.0, max_freq=4000.0, resonance=5.0, mix=0.5):
        """Envelope-driven auto-wah fallback (SVF bandpass)."""
        env = 0.0
        s1 = 0.0
        s2 = 0.0

        attack_ms = max(1.0, attack_ms)
        release_ms = max(1.0, release_ms)
        min_freq = max(20.0, min_freq)
        max_freq = min(sample_rate * 0.45, max_freq)
        if max_freq <= min_freq:
            max_freq = min_freq + 500.0
        resonance = max(0.1, min(10.0, resonance))
        mix = max(0.0, min(1.0, mix))        

        attack_coeff = math.exp(-1.0 / ((attack_ms / 1000.0) * sample_rate))
        release_coeff = math.exp(-1.0 / ((release_ms / 1000.0) * sample_rate))
        dry = 1.0 - mix
        wet = mix
        freq_range = max_freq - min_freq
        damping = 1.0 / resonance  # Convert Resonance (Q) to Damping for SVF
        result = []

        for s in arr:
            sample_norm = s / 32768.0
            abs_s = abs(s) / 32768.0
            if abs_s > env:
                env = attack_coeff * env + (1.0 - attack_coeff) * abs_s
            else:
                env = release_coeff * env + (1.0 - release_coeff) * abs_s
            env = min(env, 1.0)
            fc = min_freq + env * freq_range
            f = 2.0 * math.sin(math.pi * fc / sample_rate)
            f = min(max(f, 0.0), 2.0)
            low = s1 + f * s2
            high = sample_norm - low - damping * s2
            band = f * high + s2
            s1 = low + f * band
            s2 = band
            out = sample_norm * dry + band * wet
            out = max(-1.0, min(1.0, out))
            scaled = out * 32768.0
            val = int(scaled)
            if val > 32767:
                val = 32767
            if val < -32768:
                val = -32768
            result.append(val)

        return result


    def _autopan_mono(arr, sample_rate, rate_hz=1.0, depth=1.0, wave=0):
        """
        Pure-Python auto-pan. For mono input, converts to pseudo-stereo
        by panning the single channel left/right using equal-power curve.
        """
        rate_hz = max(0.001, rate_hz)
        depth = max(0.0, min(1.0, depth))
        phase_inc = rate_hz / sample_rate
        phase = 0.0
        two_pi = 2.0 * math.pi
        result = []

        for s in arr:
            p = phase % 1.0

            if wave == 2:
                pan = 1.0 if p < 0.5 else -1.0
            elif wave == 1:
                pan = p * 4.0 - 1.0 if p < 0.5 else 3.0 - p * 4.0
            else:
                pan = math.sin(two_pi * p)

            pan *= depth

            # Equal-power panning
            # Maps pan [-1, 1] -> angle [0, π/2]
            angle = math.pi * 0.25 * (1.0 - pan)
            l_gain = math.sin(angle) * math.sqrt(2.0)
            r_gain = math.cos(angle) * math.sqrt(2.0)

            out_l = int(max(-32768, min(32767, s * l_gain)))
            out_r = int(max(-32768, min(32767, s * r_gain)))
            result.append((out_l, out_r))

            phase += phase_inc

        return result


    def _gate_mono(arr, sample_rate, threshold_db=-40.0, hysteresis_db=6.0, attack_ms=1.0, hold_ms=100.0, release_ms=50.0):
        """
        Pure-Python noise gate for mono int16 list.
        """
        threshold_db = float(threshold_db)
        hysteresis_db = max(0.0, hysteresis_db)
        attack_ms = max(0.01, attack_ms)
        hold_ms = max(0.0, hold_ms)
        release_ms = max(0.01, release_ms)

        open_thresh = threshold_db + hysteresis_db
        close_thresh = threshold_db

        attack_coeff = math.exp(-1.0 / ((attack_ms / 1000.0) * sample_rate))
        release_coeff = math.exp(-1.0 / ((release_ms / 1000.0) * sample_rate))

        gain = 0.0
        hold_remaining = 0.0
        result = []

        for s in arr:
            sample = float(s)
            level = abs(sample)
            if level < 1.0:
                level = 1.0
            level_db = 20.0 * math.log10(level / 32768.0)

            if level_db > open_thresh:
                desired_gain = 1.0
                hold_remaining = (hold_ms / 1000.0) * sample_rate
            elif level_db > close_thresh and gain > 0.01:
                desired_gain = 1.0
            else:
                if hold_remaining > 0.0:
                    desired_gain = 1.0
                    hold_remaining -= 1.0
                else:
                    desired_gain = 0.0

            if desired_gain > gain:
                gain = attack_coeff * gain + (1.0 - attack_coeff) * desired_gain
            else:
                gain = release_coeff * gain + (1.0 - release_coeff) * desired_gain

            result.append(int(max(-32768, min(32767, sample * gain))))

        return result


    def _limiter_mono(arr, sample_rate, threshold_db=-1.0, attack_ms=1.0, release_ms=50.0):
        """
        Pure-Python brickwall limiter with fast attack/release for mono int16 list.
        """
        attack_coeff = math.exp(-1.0 / ((attack_ms / 1000.0) * sample_rate))
        release_coeff = math.exp(-1.0 / ((release_ms / 1000.0) * sample_rate))
        gain_db = 0.0
        result = []

        for s in arr:
            level_db = 20.0 * math.log10(max(abs(s) / 32768.0, 1e-10))
            desired = max(0.0, threshold_db - level_db)
            if desired < gain_db:
                gain_db = attack_coeff * gain_db + (1.0 - attack_coeff) * desired
            else:
                gain_db = release_coeff * gain_db + (1.0 - release_coeff) * desired
            out = s * (10.0 ** (gain_db / 20.0))
            result.append(int(max(-32768, min(32767, out))))

        return result


    def _eq_mono(arr, sample_rate, gains_db, q=0.707):
        """
        Pure-Python 10-band graphic EQ for mono int16 list.
        """
        if len(gains_db) != 10:
            raise ValueError(f"EQ requires exactly 10 gain values, got {len(gains_db)}")

        bands = [31.25, 62.5, 125.0, 250.0, 500.0, 1000.0, 2000.0, 4000.0, 8000.0, 16000.0]
        coeffs = []
        for fc, g in zip(bands, gains_db):
            omega = 2.0 * math.pi * fc / sample_rate
            sin_w, cos_w = math.sin(omega), math.cos(omega)
            alpha = sin_w / (2.0 * q)
            A = 10.0 ** (g / 40.0)
            b0 = 1.0 + alpha * A
            b1 = -2.0 * cos_w
            b2 = 1.0 - alpha * A
            a0 = 1.0 + alpha / A
            # Store normalized coeffs. a1/a2 are pre-flipped per cookbook convention
            coeffs.append((b0/a0, b1/a0, b2/a0, -2.0*cos_w/a0, (1.0 - alpha/A)/a0))

        z = [0.0] * 20  # 10 bands * 2 state vars
        result = []
        for s in arr:
            y = s / 32768.0
            for i in range(10):
                b0, b1, b2, a1, a2 = coeffs[i]
                xn = y
                yn  = b0 * xn + z[i*2]
                z[i*2]   = b1 * xn - a1 * yn + z[i*2+1]
                z[i*2+1] = b2 * xn - a2 * yn
                y = yn
            result.append(int(max(-32768, min(32767, y * 32768.0))))
        return result
