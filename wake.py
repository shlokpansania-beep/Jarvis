"""
Wake-word detection, reusing the Whisper model you already have.

It records short windows on a loop and checks if you said the wake word.
It now PRINTS what it heard each time, so you can see whether the mic is
picking you up and how Whisper is spelling your wake word.

Tip: watch the "heard:" lines. If it hears nothing, it's a mic problem.
If it hears the wrong spelling (e.g. 'travis'), add that word to
"wake_words" in config.json.
"""


def wait_for_wake(voice, wake_words, window_seconds=1.5):
    """Block until one of the wake words is heard."""
    words = [w.lower() for w in wake_words]
    print("(listening for wake word -- say it clearly)")
    while True:
        text = voice.listen(seconds=window_seconds).lower().strip()
        if text:
            print(f"  heard: {text!r}")
        if text and any(w in text for w in words):
            return