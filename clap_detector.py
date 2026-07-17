"""
Double-clap detector.

A clap is a short, sharp spike in loudness: near-silence, then a sudden peak.
We watch the mic in small blocks, flag a "clap" on the rising edge into a loud
block, and call it a DOUBLE clap when two claps land within a time window.

Thresholds are device-dependent -- run `python main.py --calibrate` to see your
levels and tune clap_threshold / quiet_threshold in config.json.
"""

import time
import numpy as np
import sounddevice as sd

SAMPLE_RATE = 16000
BLOCK = 512  # ~32 ms per block


class ClapDetector:
    def __init__(self, cfg):
        self.clap_threshold = cfg.get("clap_threshold", 0.35)
        self.quiet_threshold = cfg.get("quiet_threshold", 0.08)
        self.min_gap = cfg.get("min_gap", 0.12)   # ignore < this (one clap echo)
        self.max_gap = cfg.get("max_gap", 0.7)    # two claps must be within this
        self.cooldown = cfg.get("cooldown", 1.5)  # pause after a trigger
        self.refractory = 0.10                     # min time between counted claps

    def wait_for_double_clap(self):
        """Block until a double clap is heard, then return."""
        prev_quiet = True
        last_clap = 0.0
        first_clap = 0.0
        with sd.InputStream(samplerate=SAMPLE_RATE, channels=1,
                            blocksize=BLOCK, dtype="float32") as stream:
            while True:
                data, _ = stream.read(BLOCK)
                peak = float(np.abs(data).max())
                now = time.time()

                is_loud = peak >= self.clap_threshold
                # rising edge: we were quiet, now we spiked
                if is_loud and prev_quiet and (now - last_clap) > self.refractory:
                    gap = now - last_clap
                    if last_clap and self.min_gap <= gap <= self.max_gap:
                        # second clap in the window -> double clap
                        last_clap = 0.0
                        time.sleep(self.cooldown)  # avoid immediate retrigger
                        return
                    # otherwise this is the first clap of a potential pair
                    first_clap = now
                    last_clap = now

                # expire a lone first clap so it doesn't pair with a later noise
                if last_clap and (now - last_clap) > self.max_gap:
                    last_clap = 0.0

                prev_quiet = peak < self.quiet_threshold

    def calibrate(self, seconds=15):
        """Print live peak levels so you can pick good thresholds."""
        print(f"Listening for {seconds}s. Clap a few times and watch the peaks.")
        print("Set clap_threshold a bit BELOW your clap peaks, and")
        print("quiet_threshold a bit ABOVE your background level.\n")
        end = time.time() + seconds
        with sd.InputStream(samplerate=SAMPLE_RATE, channels=1,
                            blocksize=BLOCK, dtype="float32") as stream:
            while time.time() < end:
                data, _ = stream.read(BLOCK)
                peak = float(np.abs(data).max())
                bar = "#" * int(peak * 60)
                print(f"peak {peak:0.3f} |{bar}")
