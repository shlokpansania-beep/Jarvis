"""
Turn recognized text into actions, and run them.

Action types:
  app       -> launch a program (looked up in config "apps", or used as-is)
  url       -> open a link in the default browser
  workspace -> run a named list of actions (e.g. your "daily" screen)
"""

import os
import re
import subprocess
import webbrowser


KNOWN_SITES = {
    "youtube": "https://youtube.com", "gmail": "https://mail.google.com",
    "google": "https://google.com", "maps": "https://maps.google.com",
    "drive": "https://drive.google.com", "sheets": "https://sheets.google.com",
    "docs": "https://docs.google.com", "claude": "https://claude.ai",
    "chatgpt": "https://chat.openai.com", "flipkart": "https://flipkart.com",
    "amazon": "https://amazon.in", "instagram": "https://instagram.com",
    "facebook": "https://facebook.com", "whatsapp": "https://web.whatsapp.com",
    "twitter": "https://x.com", "x": "https://x.com", "github": "https://github.com",
    "netflix": "https://netflix.com", "linkedin": "https://linkedin.com",
    "reddit": "https://reddit.com", "spotify": "https://open.spotify.com",
}


def _normalize(text):
    return re.sub(r"[^a-z0-9 ]", "", text.lower()).strip()


def match_command(text, commands):
    """Return the matched command dict (with action + optional reply), or None."""
    norm = _normalize(text)
    best = None
    best_len = 0
    for cmd in commands:
        for phrase in cmd["phrases"]:
            p = _normalize(phrase)
            if p and p in norm and len(p) > best_len:
                best = cmd
                best_len = len(p)
    return best


class Runner:
    def __init__(self, config):
        self.apps = config.get("apps", {})
        self.workspaces = config.get("workspaces", {})

    def run(self, action):
        kind = action.get("type")
        target = action.get("target", "")
        if kind == "app":
            self._launch_app(target)
        elif kind == "url":
            browser = action.get("browser")
            if browser:
                self._open_in_browser(browser, target)
            elif target.startswith("http"):
                webbrowser.open(target)
            else:
                self._launch_app(target)  # protocols like whatsapp://
        elif kind == "workspace":
            for step in self.workspaces.get(target, []):
                self.run(step)
        else:
            print(f"(unknown action type: {kind})")

    def _open_in_browser(self, browser, url):
        """Open a URL in a specific browser (e.g. chrome)."""
        path = os.path.expandvars(os.path.expanduser(self.apps.get(browser, browser)))
        try:
            if os.path.isfile(path):
                subprocess.Popen([path, url])
                return
        except Exception:
            pass
        # fallbacks: registered browser by name, then the default browser
        try:
            webbrowser.get(browser).open(url)
        except Exception:
            webbrowser.open(url)

    def search_web(self, query, browser=None):
        """Open a Google search for the query (in Chrome if given)."""
        import urllib.parse
        q = urllib.parse.quote(query)
        self._open_url(f"https://www.google.com/search?q={q}", browser)
        return True

    def image_search(self, query, browser=None):
        """Open Google Images results for the query."""
        import urllib.parse
        q = urllib.parse.quote(query)
        self._open_url(f"https://www.google.com/search?tbm=isch&q={q}", browser)
        return True

    def open_site_or_search(self, name, browser=None):
        """Open X as a website in the browser. Known sites go straight there;
        a single word is treated as X.com; anything else becomes a search."""
        import urllib.parse
        key = name.lower().strip()
        url = KNOWN_SITES.get(key)
        if not url:
            if "." in key and " " not in key:
                url = "https://" + key
            elif " " not in key:
                url = f"https://{key}.com"
            else:
                url = "https://www.google.com/search?q=" + urllib.parse.quote(name)
        self._open_url(url, browser)
        return True

    def _open_url(self, url, browser=None):
        if browser:
            self._open_in_browser(browser, url)
        elif url.startswith("http"):
            webbrowser.open(url)
        else:
            self._launch_app(url)

    def play_youtube(self, query, browser=None):
        """Find the top YouTube result for query and open it (it autoplays)."""
        import urllib.parse, urllib.request, re
        q = urllib.parse.quote(query)
        search_url = f"https://www.youtube.com/results?search_query={q}"
        url = search_url  # fallback: the search page
        try:
            req = urllib.request.Request(
                search_url, headers={"User-Agent": "Mozilla/5.0"})
            html = urllib.request.urlopen(req, timeout=8).read().decode(
                "utf-8", "ignore")
            m = re.search(r'"videoId":"([0-9A-Za-z_-]{11})"', html)
            if m:
                url = f"https://www.youtube.com/watch?v={m.group(1)}"
        except Exception:
            pass  # no internet / parse failed -> just open search results
        self._open_url(url, browser)
        return True

    def play_spotify(self, query):
        """Open Spotify to the search results for a song/artist."""
        import urllib.parse
        q = urllib.parse.quote(query)
        try:
            startfile = getattr(os, "startfile", None)
            if startfile:
                startfile(f"spotify:search:{q}")
                return True
        except Exception:
            pass
        # fallback: open Spotify web search
        url = f"https://open.spotify.com/search/{q}"
        try:
            webbrowser.get("chrome").open(url)
        except Exception:
            webbrowser.open(url)
        return True

    def try_open(self, name):
        """Best-effort launch by spoken name. True if something plausibly started."""
        name = name.strip().lower()
        attempts = []
        # if the name matches a configured app, use that first
        for key, path in self.apps.items():
            if key in name:
                attempts.append(path)
        # then try common ways Windows can open it
        attempts += [name, name + ".exe", name + "://", name + ":"]
        for a in attempts:
            a2 = os.path.expandvars(os.path.expanduser(a))
            try:
                if os.path.isfile(a2):
                    subprocess.Popen([a2])
                    return True
                startfile = getattr(os, "startfile", None)
                if startfile:
                    startfile(a2)
                    return True
            except Exception:
                continue
        return False

    def _launch_app(self, key):
        raw = self.apps.get(key, key)  # allow raw names not in the apps map
        # expand things like %LOCALAPPDATA%\... and ~\... to real paths
        path = os.path.expandvars(os.path.expanduser(raw))
        try:
            if os.path.isfile(path):
                subprocess.Popen([path])
                return
            # registered app / document / protocol handler
            startfile = getattr(os, "startfile", None)
            if startfile:
                startfile(path)
            else:
                subprocess.Popen(path, shell=True)
        except Exception as e:
            print(f"(couldn't launch '{key}': {e})")