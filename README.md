# Basic JARVIS

Clap to wake it, then speak a command. It can open apps, open links, or launch a
whole "workspace" of apps at once. Everything is defined in `config.json`.

```
double-clap  ->  "Yes?"  ->  you speak  ->  it does the thing
```

## Setup (Windows)

1. Install Python 3.10 or newer.
2. In this folder, install the requirements:

   ```
   pip install -r requirements.txt
   ```

   If `pyttsx3` (the voice) complains, also run: `pip install pywin32 comtypes`.

3. Open `config.json` and fix the paths under `"apps"` to match your machine
   (e.g. your real Chrome path). Anything on your PATH like `code` works as-is.

## Tune the clap detector (do this once)

Mic sensitivity varies, so calibrate:

```
python main.py --calibrate
```

Clap a few times and watch the `peak` numbers. Then in `config.json` set:

- `clap_threshold` a little **below** your clap peaks (e.g. claps peak ~0.5 -> use 0.35)
- `quiet_threshold` a little **above** your background level (e.g. ~0.02 -> use 0.08)

## Run it

```
python main.py
```

Double-clap. When it says "Yes?", speak one of your commands, for example:
"open chrome", "open code", "start my day".

## Customize

- **Add a command:** add an entry to `"commands"` in `config.json` with the
  phrases you'll say and the action to run.
- **Change what a double-clap alone does:** edit `"double_clap_action"`. Right
  now, if you clap but don't say a known command, it opens your `daily` workspace.
- **Build a workspace:** add apps/URLs under `"workspaces"` and point a command
  or the double-clap action at it.

## Files

| File               | What it does                                            |
|--------------------|---------------------------------------------------------|
| `main.py`          | The loop: wait for clap -> listen -> match -> run        |
| `clap_detector.py` | Detects the double-clap from the mic                    |
| `voice.py`         | Speech-to-text (Whisper) and text-to-speech             |
| `commands.py`      | Matches your words to an action and launches it         |
| `config.json`      | Your apps, workspaces, and commands (edit this)         |

## Ideas to grow it (hand these to Claude Code or Antigravity)

- Silence detection so it stops recording when you stop talking (instead of a
  fixed 4 seconds).
- A global hotkey as a backup trigger (the `keyboard` library).
- System actions: volume, brightness, lock screen.
- Window management: move/snap the launched apps into a layout.
- Swap Whisper for a wake-word engine if you want "Hey Jarvis" instead of claps.
