"""LLM client abstraction shared by every agent and reasoning technique.

Two providers implement the same interface:
  * GeminiProvider  - real Google Gemini call (free tier) with JSON output.
  * OfflineProvider - a deterministic, seedable *simulated* LLM used when no API key /
                      internet is available.  It receives the same prompt plus a structured
                      payload and reproduces typical LLM failure modes (see offline.py).

Every call is metered (tokens, latency, call count) so that the comparative evaluation can
report resource usage per reasoning technique.
"""

from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass, field
from pathlib import Path


def estimate_tokens(text: str) -> int:
    return max(1, len(text) // 4)


@dataclass
class LLMResponse:
    data: dict
    text: str
    prompt_tokens: int
    completion_tokens: int
    latency_s: float           # model latency (real for Gemini, simulated for offline)
    provider: str
    fallback: bool = False


@dataclass
class Meter:
    calls: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    latency_s: float = 0.0
    by_task: dict = field(default_factory=dict)

    def add(self, task: str, r: LLMResponse):
        self.calls += 1
        self.prompt_tokens += r.prompt_tokens
        self.completion_tokens += r.completion_tokens
        self.latency_s += r.latency_s
        self.by_task[task] = self.by_task.get(task, 0) + 1

    def snapshot(self) -> dict:
        return {"calls": self.calls, "prompt_tokens": self.prompt_tokens,
                "completion_tokens": self.completion_tokens,
                "tokens": self.prompt_tokens + self.completion_tokens,
                "latency_s": round(self.latency_s, 3)}


def load_env():
    env = Path(__file__).resolve().parents[2] / ".env"
    if env.exists():
        for line in env.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


class LLMClient:
    """Facade used by agents: client.call(task, prompt, payload, temperature, seed)."""

    def __init__(self, provider: str = "offline", seed: int = 0, listener=None):
        load_env()
        from .offline import OfflineProvider
        self.offline = OfflineProvider()
        self.gemini = None
        self.provider_name = "offline"
        if provider == "gemini":
            from .gemini import GeminiProvider
            g = GeminiProvider()
            if g.available():
                self.gemini = g
                self.provider_name = "gemini"
        self.meter = Meter()
        self.seed = seed
        self._n = 0
        self.listener = listener      # callback(task, prompt, response) for UI tracing

    def reset_meter(self):
        self.meter = Meter()

    def call(self, task: str, prompt: str, payload: dict, temperature: float = 0.2,
             seed: int | None = None) -> LLMResponse:
        self._n += 1
        s = seed if seed is not None else self.seed * 100003 + self._n
        r = None
        if self.gemini is not None:
            try:
                r = self.gemini.generate(task, prompt, temperature)
                if not isinstance(r.data, dict) or not r.data:
                    raise ValueError("empty/invalid JSON from Gemini")
            except Exception as exc:     # quota, network or parse failure -> offline fallback
                r = self.offline.generate(task, prompt, payload, temperature, s)
                r.fallback = True
                r.data["_fallback_reason"] = str(exc)[:160]
        else:
            r = self.offline.generate(task, prompt, payload, temperature, s)
        self.meter.add(task, r)
        if self.listener:
            try:
                self.listener(task, prompt, r)
            except Exception:
                pass
        return r


def to_json(obj) -> str:
    return json.dumps(obj, ensure_ascii=False)
