"""
The 'brain' -- lets JARVIS hold a conversation.

Supports two providers (set "provider" in config.json under "llm"):
  - "gemini"    -> Google Gemini. FREE tier, no credit card.
                   Get a key at https://aistudio.google.com/apikey
  - "anthropic" -> Claude. Needs a paid Anthropic API key.

Give it the key by pasting into config.json ("llm" -> "api_key"), or by
setting an environment variable (GEMINI_API_KEY or ANTHROPIC_API_KEY).

It remembers the current conversation. reset() starts a fresh one (called
after each new wake word).
"""

import os
import time


class Brain:
    def __init__(self, llm_cfg, assistant_cfg):
        self.provider = llm_cfg.get("provider", "gemini").lower()
        self.model = llm_cfg.get("model", "")
        self.fallback_model = llm_cfg.get("fallback_model", "")
        self.max_tokens = llm_cfg.get("max_tokens", 300)

        name = assistant_cfg.get("name", "Jarvis")
        user = assistant_cfg.get("user_name", "Boss")
        self.system = (
            f"You are {name}, {user}'s witty, loyal personal voice assistant. "
            f"Address them as 'Boss' or '{user}'. Your replies are spoken out loud, "
            "so keep them short and natural -- usually one to three sentences. "
            "Be warm, a little playful, and never use bullet points or markdown. "
            f"Always stay in character as {name}. If asked what or who you are, say "
            f"you're {name}, {user}'s assistant. Never mention Gemini, Google, Claude, "
            "Anthropic, language models, or any model names. "
            "You cannot open apps, control the computer, or take real actions yourself "
            "-- you can only talk. Never claim you opened something or did an action. "
            "If asked to open or do something you can't, say it isn't set up yet, Boss."
        )

        # Pick up the key: config first, then the right environment variable.
        env_key = ("GEMINI_API_KEY" if self.provider == "gemini"
                   else "ANTHROPIC_API_KEY")
        self.api_key = llm_cfg.get("api_key", "") or os.environ.get(env_key, "")
        self.enabled = bool(self.api_key)

        self._client = None
        self._chat = None       # gemini chat session
        self._chat_model = None # which model the current chat uses
        self.history = []       # anthropic message list
        if self.enabled:
            self._init_client()

    def _init_client(self):
        if self.provider == "gemini":
            from google import genai
            self._client = genai.Client(api_key=self.api_key)
        else:
            import anthropic
            self._client = anthropic.Anthropic(api_key=self.api_key)

    def reset(self):
        self._chat = None
        self._chat_model = None
        self.history = []

    def chat(self, user_text):
        if not self.enabled:
            return ("I can't chat yet, Boss. Add an API key in the config so I can "
                    "think. Check the README.")
        try:
            if self.provider == "gemini":
                return self._chat_gemini(user_text)
            return self._chat_anthropic(user_text)
        except Exception as e:
            msg = str(e)
            print(f"(brain error: {e})")
            low = msg.lower()
            if "503" in msg or "unavailable" in low or "overload" in low:
                return "My brain's swamped right now, Boss. Give it a sec and ask again."
            if "429" in msg or "quota" in low or "resource_exhausted" in low:
                return "I've hit my free limit for the moment, Boss. Let's wait a minute."
            return "I couldn't reach my brain just now, Boss. Check the connection."

    def _chat_gemini(self, user_text):
        from google.genai import types
        models = [m for m in [self.model, self.fallback_model] if m]
        if not models:
            models = ["gemini-2.5-flash-lite"]

        last_err = None
        for model_id in models:
            # (re)create the chat session when the model changes
            if self._chat is None or self._chat_model != model_id:
                self._chat = self._client.chats.create(
                    model=model_id,
                    config=types.GenerateContentConfig(
                        system_instruction=self.system,
                        max_output_tokens=self.max_tokens,
                    ),
                )
                self._chat_model = model_id

            for attempt in range(3):
                try:
                    resp = self._chat.send_message(user_text)
                    return (resp.text or "").strip() or "Hmm, I drew a blank, Boss."
                except Exception as e:
                    last_err = e
                    s = str(e).lower()
                    daily = ("resource_exhausted" in s or "perday" in s
                             or "per_day" in s or "free_tier_requests" in s)
                    if daily:
                        break  # this model's daily quota is spent -> try fallback
                    if "429" in s or "503" in s or "unavailable" in s or "overload" in s:
                        time.sleep(1.5 * (attempt + 1))  # transient -> back off
                        continue
                    raise
            # force a fresh session for the next model
            self._chat = None
        raise last_err

    def _chat_anthropic(self, user_text):
        self.history.append({"role": "user", "content": user_text})
        resp = self._client.messages.create(
            model=self.model or "claude-sonnet-5",
            max_tokens=self.max_tokens,
            system=self.system,
            messages=self.history,
        )
        reply = "".join(b.text for b in resp.content
                        if getattr(b, "type", "") == "text").strip()
        self.history.append({"role": "assistant", "content": reply})
        return reply or "Hmm, I drew a blank there, Boss."