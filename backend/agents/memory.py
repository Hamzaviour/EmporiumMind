"""Memory mechanisms.

  ShortTermMemory  - bounded working memory for the current mission (recent observations,
                     messages, facts such as 'family dislikes crowds').  Cleared every visit.
  EpisodicMemory   - persistent JSON store of past visits (episodes) with preferences,
                     incidents and lessons.  Recalled by TF-IDF similarity at the start of a
                     new visit and changes later decisions.
  VectorStore      - small TF-IDF retrieval index over the product catalogue (RAG) used by the
                     Concierge to ground recommendations in real catalogue items.
"""

from __future__ import annotations

import json
import math
import re
import time
from collections import Counter, deque
from pathlib import Path

import numpy as np

STORE_DIR = Path(__file__).resolve().parents[2] / "memory_store"


def _tok(text: str):
    return re.findall(r"[a-z0-9]+", text.lower())


class TfidfIndex:
    def __init__(self, docs: list[str]):
        self.docs = docs
        toks = [_tok(d) for d in docs]
        vocab = sorted({t for ts in toks for t in ts})
        self.vocab = {t: i for i, t in enumerate(vocab)}
        df = Counter(t for ts in toks for t in set(ts))
        n = max(1, len(docs))
        self.idf = np.array([math.log((1 + n) / (1 + df[t])) + 1 for t in vocab]) if vocab else np.zeros(0)
        self.mat = np.vstack([self._vec(ts) for ts in toks]) if docs else np.zeros((0, len(vocab)))

    def _vec(self, toks):
        v = np.zeros(len(self.vocab))
        for t, c in Counter(toks).items():
            if t in self.vocab:
                v[self.vocab[t]] = c
        v = v * self.idf
        nrm = np.linalg.norm(v)
        return v / nrm if nrm else v

    def search(self, query: str, k: int = 5):
        if not self.docs:
            return []
        q = self._vec(_tok(query))
        sims = self.mat @ q
        idx = np.argsort(-sims)[:k]
        return [(int(i), float(sims[i])) for i in idx if sims[i] > 0]


class ShortTermMemory:
    def __init__(self, capacity: int = 25):
        self.items: deque = deque(maxlen=capacity)
        self.facts: dict = {}

    def add(self, kind: str, content, t: str = ""):
        self.items.append({"t": t, "kind": kind, "content": content})

    def set_fact(self, key, value):
        self.facts[key] = value

    def get(self, key, default=None):
        return self.facts.get(key, default)

    def recent(self, n=6, kind=None):
        it = [i for i in self.items if kind is None or i["kind"] == kind]
        return it[-n:]

    def dump(self):
        return {"facts": self.facts, "recent": list(self.items)[-10:]}


class EpisodicMemory:
    def __init__(self, path: Path | None = None):
        self.path = path or STORE_DIR / "episodes.json"
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.episodes = json.loads(self.path.read_text(encoding="utf-8")) if self.path.exists() else []

    def save_episode(self, ep: dict):
        ep = {"id": len(self.episodes) + 1, "saved_at": time.strftime("%Y-%m-%d %H:%M"), **ep}
        self.episodes.append(ep)
        self.path.write_text(json.dumps(self.episodes, indent=1, ensure_ascii=False), encoding="utf-8")
        return ep

    def clear(self):
        self.episodes = []
        if self.path.exists():
            self.path.unlink()

    def recall(self, query: str, k: int = 4) -> dict:
        """Return aggregated preferences + the most relevant lessons for `query`."""
        if not self.episodes:
            return {"episodes": 0, "lessons": [], "preferences": {}, "incidents": []}
        lessons = [(e["id"], l) for e in self.episodes for l in e.get("lessons", [])]
        idx = TfidfIndex([l["text"] for _, l in lessons])
        hits = idx.search(query, k=len(lessons)) if lessons else []
        top, seen = [], set()
        for i, s in hits:                          # most relevant first, skipping lessons repeated across visits
            if lessons[i][1]["text"] in seen:
                continue
            top.append(lessons[i][1] | {"episode": lessons[i][0], "relevance": round(s, 2)})
            seen.add(lessons[i][1]["text"])
            if len(top) >= k:
                break
        for _, l in lessons:                       # always include rule-type lessons (they are actionable)
            if l.get("rule") and l["text"] not in seen:
                top.append(l | {"relevance": 0.0})
                seen.add(l["text"])
        prefs: dict = {}
        for e in self.episodes:
            for key, val in (e.get("preferences") or {}).items():
                if isinstance(val, list):
                    prefs[key] = sorted(set(prefs.get(key, [])) | set(val))
                else:
                    prefs[key] = val
        return {"episodes": len(self.episodes), "lessons": top, "preferences": prefs,
                "incidents": [i for e in self.episodes for i in e.get("incidents", [])][-6:],
                "last_visit": self.episodes[-1].get("summary", {})}


class VectorStore:
    """RAG index over the catalogue."""

    def __init__(self, catalog: dict):
        self.ids = list(catalog)
        self.cats = [catalog[i]["category"] for i in self.ids]
        docs = []
        for iid in self.ids:
            it = catalog[iid]
            docs.append(f"{it['name']} {it['shop_name']} {it['category'].replace('_', ' ')} {' '.join(it['tags'])}")
        self.index = TfidfIndex(docs)
        self.docs = docs

    def search(self, query: str, k: int = 5, category: str | None = None):
        hits = self.index.search(query, k=len(self.ids))
        out = []
        for i, s in hits:
            iid = self.ids[i]
            if category and self.cats[i] != category:
                continue
            out.append({"id": iid, "score": round(s, 3), "doc": self.docs[i]})
            if len(out) >= k:
                break
        return out
