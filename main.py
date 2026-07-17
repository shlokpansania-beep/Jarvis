"""
Basic JARVIS -- wake it by voice, then talk to it or give it commands.

Wake-word mode (default):
    say "Jarvis"  ->  "Yes boss?"  ->  you talk  ->  it opens apps OR chats back
    keeps listening for follow-ups until you say "stop" / "bye"

Clap mode:
    set "mode": "clap" in config.json to go back to double-clap-opens-workspace.

Usage:
  python main.py              run the assistant
  python main.py --calibrate  print mic levels to tune the clap thresholds
"""

import sys
import json
import os
import re
import random
from datetime import datetime

from clap_detector import ClapDetector
from voice import Voice
from commands import Runner, match_command
from wake import wait_for_wake
from brain import Brain

CONFIG_PATH = os.path.join(os.path.dirname(__file__), "config.json")


def load_config():
    with open(CONFIG_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


def datetime_answer(text):
    """Answer date/time questions from the system clock (not the AI). Else None."""
    low = text.lower()
    date_q = ("date" in low or "what day" in low or "which day" in low
              or "what's today" in low or "whats today" in low)
    time_q = "time" in low and any(w in low for w in
                                   ["what", "tell", "current", "the time"])
    if not (date_q or time_q):
        return None
    now = datetime.now()
    clock = now.strftime("%I:%M %p").lstrip("0")
    day = now.strftime("%A, %B %d, %Y")
    if time_q and not date_q:
        return f"It's {clock}, Boss."
    if time_q:
        return f"Today is {day}, and it's {clock}, Boss."
    return f"Today is {day}, Boss."


def said_stop(text, stop_words):
    t = text.lower()
    return any(w in t for w in stop_words)


# words that mean "open this". "one"/"up in" are common Whisper mishears of "open".
OPEN_WORDS = ["open", "launch", "start", "run", "one", "up in"]

# "play X" -> search Spotify for X. These generic words just mean "open Spotify".
PLAY_WORDS = ["play", "put on"]
GENERIC_MUSIC = ["music", "song", "songs", "spotify", "a song", "some music",
                 "some songs", "some music please"]


def open_target(text):
    """If the text is an 'open X' request, return X. Otherwise None."""
    low = text.lower().strip()
    for w in OPEN_WORDS:
        if low.startswith(w + " "):
            return text.strip()[len(w):].strip().rstrip(".!?, ")
    return None


def play_target(text):
    """If the text is 'play <song>', return the song query. Otherwise None.
    Returns None for generic 'play music' (that just opens Spotify)."""
    low = text.lower().strip()
    for w in PLAY_WORDS:
        if low.startswith(w + " "):
            rest = text.strip()[len(w):].strip().rstrip(".!?, ")
            if not rest or rest.lower() in GENERIC_MUSIC:
                return None
            return rest
    return None


def youtube_target(text):
    """If the text is a 'play X on YouTube' request, return X. Otherwise None."""
    low = text.lower()
    if "youtube" not in low:
        return None
    if not any(w in low for w in ["play", "watch", "put on", "song"]):
        return None  # 'open youtube' with no play intent -> let open handle it
    q = text
    for p in [r"open\s+youtube\s+and\s+play", r"open\s+youtube\s+and",
              r"open\s+youtube", r"on\s+youtube", r"in\s+youtube",
              r"from\s+youtube", r"youtube", r"\bplay\b", r"\bwatch\b",
              r"put\s+on", r"\bsong\b"]:
        q = re.sub(p, " ", q, flags=re.IGNORECASE)
    q = re.sub(r"\s+", " ", q).strip(" .,!?")
    return q or None


# "search X" / "google X" -> Google search in the browser
SEARCH_WORDS = ["search for", "search", "google", "look up"]


def search_target(text):
    """If the text is a search request, return the query. Otherwise None."""
    low = text.lower().strip()
    for w in SEARCH_WORDS:
        if low.startswith(w + " "):
            q = text.strip()[len(w):].strip()
            # drop trailing filler like "in chrome" / "on google" / "for me"
            q = re.sub(r"\s*(in chrome|on chrome|in google|on google|"
                       r"on the web|for me)\s*$", "", q, flags=re.IGNORECASE)
            return q.strip(" .,!?") or None
    return None


IMAGE_WORDS = ["images", "image", "photos", "photo", "pictures", "picture", "pics"]
IMAGE_VERBS = ["search", "google", "show", "find", "give", "want", "get",
               "look", " of "]


def image_target(text):
    """If the text asks for images of something, return the subject. Else None."""
    low = " " + text.lower() + " "
    if not any(w in low.split() for w in IMAGE_WORDS):
        return None
    if not any(v in low for v in IMAGE_VERBS):
        return None
    q = text
    for p in [r"\bsearch for\b", r"\bsearch\b", r"\bgoogle\b", r"\bshow me\b",
              r"\bshow\b", r"\bfind\b", r"\bgive me\b", r"\bget me\b",
              r"\bi want\b", r"\bwant\b", r"\bof\b", r"\bthe\b", r"\bsome\b",
              r"\bimages\b", r"\bimage\b", r"\bphotos\b", r"\bphoto\b",
              r"\bpictures\b", r"\bpicture\b", r"\bpics\b", r"\bin chrome\b",
              r"\bon chrome\b", r"\bin google\b", r"\bplease\b", r"\bfor me\b"]:
        q = re.sub(p, " ", q, flags=re.IGNORECASE)
    q = re.sub(r"\s+", " ", q).strip(" .,!?")
    return q or None


def chrome_open_target(text):
    """If the text is 'open X in/on chrome', return X. Otherwise None."""
    m = re.match(r"\s*open\s+(.+?)\s+(?:in|on)\s+chrome\s*[.!?]*$",
                 text, re.IGNORECASE)
    return m.group(1).strip() if m else None


def run_clap_mode(config, detector, voice, runner):
    """Double-clap opens your workspace, no talking."""
    double_clap_action = config.get("double_clap_action")
    print("Double-clap to open your workspace. Ctrl+C to quit.\n")
    voice.speak("Ready.")
    while True:
        detector.wait_for_double_clap()
        voice.speak("Opening your workspace.")
        runner.run(double_clap_action)


def run_wake_mode(config, voice, runner, brain):
    """Say the wake word, then talk or give commands."""
    act = config["activation"]
    assistant = config["assistant"]
    commands = config["commands"]
    stop_words = config.get("stop_words", [])
    command_acks = config.get("command_replies", ["On it, Boss."])
    wake_words = act.get("wake_words", ["jarvis"])
    window = act.get("wake_window_seconds", 2)
    greeting = assistant.get("greeting", "Yes boss?")
    require_wake = act.get("require_wake_word", True)
    sleep_after = act.get("sleep_after_silence", 5)

    print("Loading speech model...")
    voice._get_model()  # warm up so the first reply isn't slow
    if require_wake:
        print(f"Say '{wake_words[0]}' to wake me. Ctrl+C to quit.\n")
    else:
        print("Always listening -- no wake word needed. Ctrl+C to quit.\n")
    voice.speak("Ready.")

    while True:
        if require_wake:
            wait_for_wake(voice, wake_words, window)
            voice.speak(greeting)
        brain.reset()
        silence = 0

        # conversation loop
        while True:
            text = voice.listen()

            if not text:
                silence += 1
                if require_wake and silence >= sleep_after:
                    voice.speak("Going quiet, Boss. Say Jarvis when you need me.")
                    break
                continue  # keep listening
            silence = 0
            print(f"You: {text!r}")

            if said_stop(text, stop_words):
                if require_wake:
                    voice.speak("Okay, Boss. Call me when you need me.")
                    break
                else:
                    voice.speak("Okay, Boss.")
                    brain.reset()
                    continue

            cmd = match_command(text, commands)
            if cmd is not None:
                reply = cmd.get("reply") or random.choice(command_acks)
                voice.speak(reply)
                runner.run(cmd["action"])
                continue

            # date / time questions -> answer from the system clock, not the AI
            dt = datetime_answer(text)
            if dt:
                voice.speak(dt)
                continue

            # "images of X" / "show me pictures of X" -> Google Images in Chrome
            img = image_target(text)
            if img:
                voice.speak(f"Here are images of {img}, Boss.")
                runner.image_search(img, browser="chrome")
                continue

            # "play X on YouTube" -> open the top result (it autoplays)
            yt = youtube_target(text)
            if yt:
                voice.speak(f"Playing {yt} on YouTube, Boss.")
                runner.play_youtube(yt, browser="chrome")
                continue

            # "play <song>" -> pull it up in Spotify
            song = play_target(text)
            if song:
                voice.speak(f"Pulling up {song} on Spotify, Boss.")
                runner.play_spotify(song)
                continue

            # "search X" / "google X" -> Google search in Chrome
            query = search_target(text)
            if query:
                voice.speak(f"Searching for {query}, Boss.")
                runner.search_web(query, browser="chrome")
                continue

            # "open X in chrome" -> open X as a website/tab in Chrome
            site = chrome_open_target(text)
            if site:
                voice.speak(f"Opening {site} in Chrome, Boss.")
                runner.open_site_or_search(site, browser="chrome")
                continue

            # an "open X" request (handles mishears like "one"/"launch"/"start")
            name = open_target(text)
            if name:
                if runner.try_open(name):
                    voice.speak(f"Opening {name}, Boss.")
                else:
                    voice.speak(f"I couldn't find {name}, Boss. "
                                "Add it to my commands and I'll learn it.")
                continue

            reply = brain.chat(text)
            voice.speak(reply)


def main():
    config = load_config()
    detector = ClapDetector(config["activation"])

    if "--calibrate" in sys.argv:
        detector.calibrate()
        return

    voice = Voice(config["voice"])
    runner = Runner(config)
    brain = Brain(config.get("llm", {}), config.get("assistant", {}))
    mode = config["activation"].get("mode", "wake_word")

    print("Basic JARVIS is running.")
    try:
        if mode == "clap":
            run_clap_mode(config, detector, voice, runner)
        else:
            run_wake_mode(config, voice, runner, brain)
    except KeyboardInterrupt:
        print()  # newline after the ^C
        farewell = config.get("assistant", {}).get(
            "farewell", "Goodbye, Boss. Shutting down.")
        voice.speak(farewell)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nShutting down. Bye.")