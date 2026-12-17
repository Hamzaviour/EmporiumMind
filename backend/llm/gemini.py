"""Google Gemini provider (free tier).  Set GEMINI_API_KEY in EmporiumMind/.env"""

from __future__ import annotations

import json
import os
import re
import threading
import time

from .base import LLMResponse, estimate_tokens

SYSTEM = ("You are a reasoning component inside a multi-agent shopping assistant for Emporium Mall, "
          "Lahore. Always answer with ONE valid JSON object exactly matching the requested schema. "
          "Use only item ids that appear in the provided catalogue.")


class GeminiProvider:
    _lock = threading.Lock()
    _last = 0.0

    def __init__(self):
        self.key = os.environ.get("GEMINI_API_KEY", "").strip()
        self.model = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash")
        self.min_interval = float(os.environ.get("GEMINI_MIN_INTERVAL", "4.5"))  # free tier RPM pacing
        self.client = None
        if self.key:
            try:
                from google import genai
                self.client = genai.Client(api_key=self.key)
            except Exception:
                self.client = None

    def available(self) -> bool:
        return self.client is not None

    def generate(self, task: str, prompt: str, temperature: float) -> LLMResponse:
        from google.genai import types
        with GeminiProvider._lock:
            wait = self.min_interval - (time.time() - GeminiProvider._last)
            if wait > 0:
                time.sleep(wait)
            GeminiProvider._last = time.time()
        t0 = time.time()
        resp = self.client.models.generate_content(
            model=self.model,
            contents=prompt,
            config=types.GenerateContentConfig(
                system_instruction=SYSTEM,
                temperature=temperature,
                response_mime_type="application/json",
            ),
        )
        latency = time.time() - t0
        text = resp.text or "{}"
        data = parse_json(text)
        um = getattr(resp, "usage_metadata", None)
        pt = getattr(um, "prompt_token_count", None) or estimate_tokens(prompt)
        ct = getattr(um, "candidates_token_count", None) or estimate_tokens(text)
        return LLMResponse(data=data, text=text, prompt_tokens=pt, completion_tokens=ct,
                           latency_s=latency, provider=f"gemini:{self.model}")


def parse_json(text: str) -> dict:
    try:
        d = json.loads(text)
        return d if isinstance(d, dict) else {"result": d}
    except Exception:
        m = re.search(r"\{.*\}", text, re.S)
        if m:
            try:
                return json.loads(m.group(0))
            except Exception:
                pass
    return {}
