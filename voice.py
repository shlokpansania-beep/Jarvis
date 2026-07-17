"""
Voice in/out.

- listen(): record a few seconds from the mic and transcribe with faster-whisper.
- speak(): say text out loud with pyttsx3 (offline, uses Windows SAPI voices).

The Whisper model loads once on first use (a few seconds) and stays warm.
"""

import time
import numpy as np
import sounddevice as sd

SAMPLE_RATE = 16000


class Voice:
    def __init__(self, cfg):
        self.record_seconds = cfg.get("record_seconds", 5)
        self.language = cfg.get("language", "en")
        self.model_size = cfg.get("whisper_model", "base")
        self.speak_aloud = cfg.get("speak_aloud", True)
        self.tts_rate = cfg.get("tts_rate", 180)
        # record-until-silence tuning
        self.silence_threshold = cfg.get("silence_threshold", 0.02)
        self.max_seconds = cfg.get("max_seconds", 8)
        self.start_timeout = cfg.get("start_timeout", 2.5)
        self.silence_hang = cfg.get("silence_hang", 0.8)
        self._model = None

    # ---------- speech to text ----------
    def _get_model(self):
        if self._model is None:
            from faster_whisper import WhisperModel
            # int8 on CPU is fast and light; good enough for short commands
            self._model = WhisperModel(self.model_size, device="cpu",
                                       compute_type="int8")
        return self._model

    def _record_fixed(self, seconds):
        frames = int(seconds * SAMPLE_RATE)
        audio = sd.rec(frames, samplerate=SAMPLE_RATE, channels=1, dtype="float32")
        sd.wait()
        return audio.flatten()

    def _record_until_silence(self):
        """Record from the mic and stop as soon as the speaker goes quiet.
        Feels snappy: it doesn't wait a fixed number of seconds."""
        block = 1024
        chunks = []
        started = False
        silence_start = None
        t0 = time.time()
        with sd.InputStream(samplerate=SAMPLE_RATE, channels=1,
                            blocksize=block, dtype="float32") as stream:
            while True:
                data, _ = stream.read(block)
                chunks.append(data.copy())
                peak = float(np.abs(data).max())
                now = time.time()

                if not started:
                    if peak >= self.silence_threshold:
                        started = True
                    elif now - t0 > self.start_timeout:
                        return np.zeros(0, dtype="float32")  # nobody spoke
                else:
                    if peak < self.silence_threshold:
                        if silence_start is None:
                            silence_start = now
                        elif now - silence_start >= self.silence_hang:
                            break  # trailing silence -> they're done
                    else:
                        silence_start = None

                if now - t0 > self.max_seconds:
                    break
        return np.concatenate(chunks).flatten() if chunks else np.zeros(0, "float32")

    def listen(self, seconds=None):
        """Transcribe speech. With no args, records until you stop talking.
        Pass seconds for a fixed short window (used by wake-word listening)."""
        audio = self._record_fixed(seconds) if seconds else self._record_until_silence()
        if audio is None or len(audio) < int(0.2 * SAMPLE_RATE):
            return ""
        model = self._get_model()
        segments, _ = model.transcribe(audio, language=self.language, beam_size=1)
        return " ".join(seg.text for seg in segments).strip()

    # ---------- text to speech ----------
    def speak(self, text):
        # Always show the text.
        print(f"JARVIS: {text}")
        if not self.speak_aloud:
            return
        # Say it out loud. A fresh engine per call avoids the common Windows
        # bug where pyttsx3 only speaks the first time.
        try:
            import pyttsx3
            engine = pyttsx3.init()
            engine.setProperty("rate", self.tts_rate)
            engine.say(text)
            engine.runAndWait()
            engine.stop()
        except Exception as e:
            print(f"(voice unavailable: {e} -- run: pip install pyttsx3)")