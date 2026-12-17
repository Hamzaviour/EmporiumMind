"""Browser side of Emporium Mind: runs the same Python agents inside the page (Pyodide).

web/shim.js sends the game's API calls and WebSocket commands here instead of to a server.
Only the offline LLM is used, so the page never needs or holds an API key. Episodic memory is
kept in the visitor's own browser (localStorage).
"""

from __future__ import annotations

import json
from urllib.parse import parse_qs

import js

from backend import api
from backend.agents.memory import EpisodicMemory

STORE_KEY = "emporium-episodes"
_session = None


def _persist(episodes):
    try:
        if episodes:
            js.localStorage.setItem(STORE_KEY, json.dumps(episodes, ensure_ascii=False))
        else:
            js.localStorage.setItem(STORE_KEY, "[]")
    except Exception:
        pass


_save, _clear = EpisodicMemory.save_episode, EpisodicMemory.clear


def _save_episode(self, ep):
    out = _save(self, ep)
    _persist(self.episodes)
    return out


def _clear_memory(self):
    _clear(self)
    _persist([])


EpisodicMemory.save_episode = _save_episode
EpisodicMemory.clear = _clear_memory


def boot(saved: str | None = None):
    """Load the visitor's own episodes from localStorage (if any) over the bundled ones."""
    if saved:
        mem = EpisodicMemory()
        mem.path.write_text(saved, encoding="utf-8")


def http(method: str, path: str, query: str, body: str) -> str:
    q = {k: v[0] for k, v in parse_qs(query or "").items()}
    data = json.loads(body) if body else {}
    status, out = 200, None
    if path == "/api/config":
        out = api.config(gemini_allowed=False)
        out["browser_build"] = True
    elif path == "/api/mall":
        out = api.mall()
    elif path == "/api/results":
        out = api.results(q.get("provider", "offline"))
        if out is None:
            status, out = 404, {"error": "no results yet - run the evaluation"}
    elif path == "/api/eval":
        out = api.evaluate("offline", int(data.get("runs", 5)))
    elif path == "/api/lab":
        out = api.lab(data["technique"], data["case"], int(data.get("seed", 0)), "offline")
    elif path == "/api/memory":
        out = api.clear_memory() if method == "DELETE" else api.memory()
    else:
        status, out = 404, {"error": "not found"}
    return json.dumps({"status": status, "body": out}, ensure_ascii=False, default=str)


def connect():
    global _session
    if _session:
        _session.close()
    _session = api.Session(lambda msg: js.__emporiumEmit(json.dumps(msg, ensure_ascii=False, default=str)),
                           gemini_allowed=False)


def command(text: str):
    if _session is None:
        connect()
    _session.handle(json.loads(text))
