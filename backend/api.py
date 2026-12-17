"""Plain-Python handlers shared by the FastAPI server (backend/main.py) and the browser build
(web/web_bridge.py, which runs the same agents inside the page with Pyodide).

Session turns the game's commands (start, speed, arrived, ...) into a running Mission and sends
every event it emits through `emit`.
"""

from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path

from .agents.memory import EpisodicMemory
from .evaluation import run_eval
from .evaluation.testcases import PLANNING_CASES, build_case
from .llm.base import LLMClient
from .mall.data import (ANCHOR_X, CATALOG, CATEGORY_LABELS, FLOOR_HEIGHT, FLOORS, MALL_FACTS, ROW_Z, SHOP_INDEX,
                        SLOT_X)
from .mall.routing import NODES, node_pos3d
from .orchestrator import Mission
from .reasoning.techniques import TECHNIQUE_LABELS, TECHNIQUES, run_technique

RESULTS = Path(__file__).resolve().parents[1] / "results"


def config(gemini_allowed: bool = True) -> dict:
    return {"gemini_available": gemini_allowed and bool(os.environ.get("GEMINI_API_KEY")),
            "gemini_model": os.environ.get("GEMINI_MODEL", "gemini-2.5-flash"),
            "techniques": [{"id": t, "label": TECHNIQUE_LABELS[t]} for t in TECHNIQUES],
            "cases": [{k: c[k] for k in ("id", "title", "challenge")} | {"request": c["request"], "events": c["events"]}
                      for c in PLANNING_CASES]}


def mall() -> dict:
    return {
        "facts": MALL_FACTS, "floors": FLOORS, "floor_height": FLOOR_HEIGHT, "slot_x": SLOT_X, "row_z": ROW_Z,
        "anchor_x": ANCHOR_X,
        "shops": list(SHOP_INDEX.values()),
        "escalators": [{"id": "E1", "x": -66, "z": 0}, {"id": "E2", "x": 66, "z": 0}],
        "lift": {"id": "L1", "x": 0, "z": 0},
        "nodes": {n: node_pos3d(n) for n in NODES},
        "categories": CATEGORY_LABELS,
        "catalog_size": len(CATALOG),
    }


def results(provider: str = "offline") -> dict | None:
    p = RESULTS / f"eval_{provider}.json"
    if not p.exists():
        return None
    d = json.loads(p.read_text(encoding="utf-8"))
    d.pop("rows", None)
    return d


def evaluate(provider: str = "offline", runs: int = 5) -> dict | None:
    rows, optima, used = run_eval.evaluate_planning(provider, runs)
    summary = run_eval.summarise(rows)
    intent = run_eval.evaluate_intent(used, runs=3 if used == "offline" else 1)
    run_eval.write_outputs(rows, optima, summary, intent, used, runs)
    return results(used)


def lab(technique: str, case_id: str, seed: int = 0, provider: str = "offline") -> dict:
    case = next(c for c in PLANNING_CASES if c["id"] == case_id)
    task = build_case(case)
    llm = LLMClient(provider)
    prompts = []
    llm.listener = lambda t, p, r: prompts.append({"task": t, "prompt": p[-3000:], "response": r.text[:1200]})
    res = run_technique(technique, llm, task, seed=seed)
    sc = task.score(res.plan)
    opt = task.optimal()

    def view(plan):
        return [{"category": k, "item": v, "name": CATALOG[v]["name"], "shop": CATALOG[v]["shop_name"],
                 "cost": task.cost(v)} for k, v in (plan or {}).items() if v in CATALOG]

    return {"technique": technique, "label": TECHNIQUE_LABELS[technique], "case": case["title"],
            "provider": llm.provider_name, "result": res.to_dict() | {"plan_view": view(res.plan)},
            "score": sc, "optimal": opt | {"plan_view": view(opt["plan"])},
            "request": task.request.to_dict(), "prompts": prompts[:30]}


def memory() -> list:
    return EpisodicMemory().episodes


def clear_memory() -> dict:
    EpisodicMemory().clear()
    return {"ok": True}


class Session:
    """One connected game screen: receives commands, runs one Mission at a time."""

    def __init__(self, emit, gemini_allowed: bool = True):
        self.emit = emit                      # emit(dict) -> delivers one event to the screen
        self.gemini_allowed = gemini_allowed
        self.mission: Mission | None = None
        self.task: asyncio.Task | None = None

    def handle(self, cmd: dict):
        c = cmd.get("cmd")
        m = self.mission
        if c == "start":
            self.close()
            provider = cmd.get("provider", "offline") if self.gemini_allowed else "offline"
            m = self.mission = Mission(self.emit, provider=provider, speed=float(cmd.get("speed", 1.0)),
                                       interactive=bool(cmd.get("interactive")))
            visit = int(cmd.get("visit") or len(EpisodicMemory().episodes) + 1)
            self.task = asyncio.ensure_future(self._run(m, visit))
        elif c == "speed" and m:
            m.speed = float(cmd.get("value", 1.0))
        elif c == "arrived" and m:
            m.arrived.set()
        elif c == "interactive" and m:
            m.interactive = bool(cmd.get("value"))
            if not m.interactive:
                m.arrived.set()
        elif c == "pause" and m:
            m.paused = bool(cmd.get("value", True))
        elif c == "inject" and m:
            m.inject(cmd["event"])
            self.emit({"type": "chat", "data": {"who": "Operator", "text": f"Injected event: {cmd['event']['type']}"}})
        elif c == "stop":
            self.close()

    async def _run(self, m: Mission, visit: int):
        try:
            await m.run(visit)
        except asyncio.CancelledError:
            pass
        except Exception as exc:  # surface errors in the UI instead of dying silently
            self.emit({"type": "error", "data": {"text": repr(exc)}})
            raise

    def close(self):
        if self.task and not self.task.done():
            self.task.cancel()
