##############################################################################
# 01_audiodsp_helpers.rpy
# Contains: Optional helper functions - you can use them if you want.
# If these functions are not needed, don't include this file
##############################################################################

init python:

    # Custom channel registration (for functions below)
    renpy.music.register_channel("music_dsp_alt", mixer="music", tight=True, loop=True)
    renpy.music.register_channel("sfx1", mixer="sfx", tight=True, loop=False)
    renpy.music.register_channel("sfx2", mixer="sfx", tight=True, loop=False)
    renpy.music.register_channel("sfx3", mixer="sfx", tight=True, loop=False)


    def make_reverb_preset(preset="hall", size="medium", wet=0.5):
        """
        Preset helper for AudioReverb / LazyAudioReverb.
        Returns (decay_time_ms, dampening_hz, wet) for common reverb types.

        preset: str -> 'room', 'chamber', 'hall', 'cathedral', 'ambience', 'plate', 'spring'
        size: str -> 'small', 'medium', 'big'
        wet: float -> 0.0 (dry) to 1.0 (100% wet)
        """
        # Base values per type: (decay_time_ms, dampening_hz)
        # dampening_hz controls the LPF on comb feedback. Higher = brighter/tighter.
        # Lower = darker/airier (matches natural high-freq absorption in large spaces).
        bases = {
            "ambience":  {"small": (300, 1800), "medium": (500, 1500), "big": (800, 1200)},
            "room":      {"small": (400, 1400), "medium": (800, 1100), "big": (1200, 900)},
            "chamber":   {"small": (1000, 1100), "medium": (2000, 900), "big": (3000, 700)},
            "hall":      {"small": (1500, 1000), "medium": (3000, 700), "big": (5000, 500)},
            "cathedral": {"small": (3000, 700), "medium": (6000, 500), "big": (10000, 300)},
            "plate":     {"small": (800, 2000), "medium": (1500, 1600), "big": (2500, 1200)},
            "spring":    {"small": (600, 900), "medium": (1000, 700), "big": (1500, 500)},
        }

        preset_key = preset.lower().strip()
        size_key = size.lower().strip()

        if preset_key not in bases:
            raise ValueError(f"Unknown preset '{preset}'. Choose: {', '.join(bases)}")
        if size_key not in bases[preset_key]:
            raise ValueError(f"Unknown size '{size}' for {preset}. Choose: {', '.join(bases[preset_key])}")

        return bases[preset_key][size_key] + (wet,)


    def resolve_audio(track):
        """Safely extract playable AudioData or string from Lazy/Eager objects."""
        if hasattr(track, 'get') and callable(getattr(track, 'get')):
            return track.get()
        return track


    def play_sfx(sfx1=None, sfx2=None, sfx3=None, delay1=0.0, delay2=0.0, delay3=0.0):
        """Play up to 3 SFX simultaneously/in rapid succession across dedicated channels."""
        def _play_on_channel(sfx, delay, channel):
            if sfx is None:
                return

            resolved = resolve_audio(sfx)

            if delay > 0.0:
                # Queue silence and sound for precise delays
                renpy.music.play([f"<silence {delay}>", resolved], channel=channel)
            else:
                # Direct playback
                renpy.music.play(resolved, channel=channel)

        _play_on_channel(sfx1, delay1, "sfx1")
        _play_on_channel(sfx2, delay2, "sfx2")
        _play_on_channel(sfx3, delay3, "sfx3")


    def play_bgm(track, track_loop=None, fadein=0.0, channel="music"):
        """
        Play a BGM track, optionally followed by a seamless looping section.

        Parameters
        ----------
        track : str, AudioData, or LazyAudio*
            The intro/main track to play first.
        track_loop : str, AudioData, or LazyAudio*, optional
            The track to queue for looping after 'track' finishes.
            Must use identical DSP settings if 'track' is processed.
        fadein : float, optional
            Fade-in time in seconds (default: 0.0).
        channel : str, optional
            Audio channel to use (default: 'music').
        """
        audio_start = resolve_audio(track)
        audio_loop = resolve_audio(track_loop) if track_loop else None

        # Check if channel is paused
        if renpy.music.is_playing(channel=channel) and renpy.music.get_pause(channel=channel):
            renpy.log(f"play_bgm requested on paused channel '{channel}'. "
                      f"Track will override paused audio. Use a different channel or unpause first.")

        if audio_loop is not None:
            # Play intro once, then queue loop seamlessly
            renpy.music.play(audio_start, channel=channel, fadein=fadein, tight=True)
            renpy.music.queue(audio_loop, channel=channel, loop=True, tight=True)
        else:
            # Standard full-track looping
            renpy.music.play(audio_start, channel=channel, loop=True, fadein=fadein, tight=True)


    def pause_bgm(channel="music", fadeout=True, delay=0.5):
        """
        Temporarily stops the BGM
        (if you want to play a different BGM while it's paused, use a different channel)
        """
        if renpy.music.is_playing(channel=channel) and not renpy.music.get_pause(channel=channel):
            if fadeout:
                renpy.music.set_volume(0.0, delay=delay, channel=channel)
                renpy.pause(delay)
            renpy.music.set_pause(True, channel=channel)


    def restore_bgm(channel="music", fadein=True, delay=0.5):
        """
        Restore the paused BGM
        """
        if renpy.music.is_playing(channel=channel) and renpy.music.get_pause(channel=channel):
            if fadein:
                try:
                    # Fallback to "music" mixer if channel lookup fails or isn't exposed
                    mixer_name = getattr(renpy.music.get_channel(channel), "mixer", "music")
                    music_vol = preferences.get_mixer(mixer_name)
                except Exception:
                    music_vol = 1.0  # Safe fallback

                renpy.music.set_volume(0.0, delay=0, channel=channel)
                renpy.music.set_pause(False, channel=channel)
                renpy.music.set_volume(music_vol, delay=delay, channel=channel)
            else:
                renpy.music.set_pause(False, channel=channel)


    def stop_channel(channel=None, fadeout=None):
        """
        Use to stop playing audio on custom channels
        """
        if channel is not None:
            renpy.music.stop(channel, fadeout=fadeout)


    def play_at_speed(audio_new, factor, loop=True, fadein_time=0.2, fadeout_time=0.2, main_channel="music", alt_channel="music_dsp_alt"):
        """
        Cross-fade to a speed-shifted track while syncing playback position.

        Ren'Py's <from>/<loop> tags only work with string file paths. 
        If 'audio_new' is a DSP object (AudioSpeed, etc.), position sync is 
        mathematically impossible, because tags bypass AudioData.
        This function will fall back to raw playback (from 0.0s) for DSP objects.

        If you need seamless DSP crossfades with position sync, you have two practical options:
        1. Pre-split your DSP tracks: Export the speed-shifted version as a separate file and pass it as a string.
        2. Accept the jump: Use the function above with DSP objects.

        Parameters
        ----------
        * audio_new: str, AudioData, or AudioSpeed instance
            The speed-shifted audio to play (e.g. an AudioSpeed object).
        * factor: float
            The speed factor that audio_new was built with.
            Used to convert the current playback position between the two files.
            > 1.0 = faster,  < 1.0 = slower.
        * loop: bool           -> Whether the new audio loops. Default True.
        * fadein_time: float   -> Fade-in duration in seconds.
        * fadeout_time: float  -> Fade-out duration in seconds.
        * main_channel: str    -> The channel currently playing the audio.
        * alt_channel: str     -> The channel that will play audio_new.

        Example usage (make sure to register the secondary music channel)
        -----------------------------------------------------------------
        init python:
            bgm_normal = 'audio/bgm.ogg'
            bgm_fast = AudioSpeed('audio/bgm.ogg', 1.25)
        label tense_scene:
            # Speed up (bgm_fast becomes the new track)
            $ play_at_speed(bgm_fast, 1.25)
            # ... later, slow back down to normal ...
            $ play_at_speed(bgm_normal, 1.0 / 1.25, main_channel='music_dsp_alt', alt_channel='music')

        """
        src_pos = renpy.music.get_pos(main_channel) or 0.0
        new_pos = src_pos * factor

        # Check if we're dealing with a DSP/AudioData object
        is_dsp = isinstance(audio_new, renpy.audio.audio.AudioData)

        if is_dsp:
            # DSP objects cannot use <from>/<loop> tags without losing the effect.
            # Fall back to direct playback (position sync will be lost).
            renpy.music.play(audio_new, channel=alt_channel, fadein=fadein_time, loop=loop)
        else:
            # String path: safe to use partial playback tags
            track_path = audio_new if isinstance(audio_new, str) else str(audio_new)
            tag_prefix = "<from {} loop {}>".format(new_pos, new_pos) if loop else "<from {}>".format(new_pos)
            new_string = f"{tag_prefix}{track_path}"
            renpy.music.play(new_string, channel=alt_channel, fadein=fadein_time, loop=loop)

        # Fade out the original channel
        renpy.music.stop(channel=main_channel, fadeout=fadeout_time)
