"""FastAPI server: serves the Three.js front-end, streams the mission over WebSocket and exposes
the Reasoning Lab / evaluation APIs.

    python -m backend.main            (then open http://localhost:8765)
"""

from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from .agents.memory import EpisodicMemory
from .evaluation import run_eval
from .evaluation.testcases import PLANNING_CASES, build_case
from .llm.base import LLMClient, load_env
from .mall.data import (ANCHOR_X, CATALOG, CATEGORY_LABELS, FLOOR_HEIGHT, FLOORS, MALL_FACTS, ROW_Z, SHOP_INDEX,
                        SLOT_X)
from .mall.routing import NODES, node_pos3d
from .orchestrator import Mission
from .reasoning.techniques import TECHNIQUE_LABELS, TECHNIQUES, run_technique

ROOT = Path(__file__).resolve().parents[1]
FRONT = ROOT / "frontend"
RESULTS = ROOT / "results"
load_env()

app = FastAPI(title="Emporium Mind")
app.mount("/static", StaticFiles(directory=FRONT), name="static")


@app.get("/")
def index():
    return FileResponse(FRONT / "index.html")


@app.get("/api/config")
def config():
    return {"gemini_available": bool(os.environ.get("GEMINI_API_KEY")),
            "gemini_model": os.environ.get("GEMINI_MODEL", "gemini-2.5-flash"),
            "techniques": [{"id": t, "label": TECHNIQUE_LABELS[t]} for t in TECHNIQUES],
            "cases": [{k: c[k] for k in ("id", "title", "challenge")} | {"request": c["request"], "events": c["events"]}
                      for c in PLANNING_CASES]}


@app.get("/api/mall")
def mall():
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


@app.get("/api/results")
def results(provider: str = "offline"):
    p = RESULTS / f"eval_{provider}.json"
    if not p.exists():
        return JSONResponse({"error": "no results yet - run the evaluation"}, status_code=404)
    d = json.loads(p.read_text(encoding="utf-8"))
    d.pop("rows", None)
    return d


class EvalReq(BaseModel):
    provider: str = "offline"
    runs: int = 5


@app.post("/api/eval")
async def evaluate(req: EvalReq):
    def job():
        rows, optima, used = run_eval.evaluate_planning(req.provider, req.runs)
        summary = run_eval.summarise(rows)
        intent = run_eval.evaluate_intent(used, runs=3 if used == "offline" else 1)
        run_eval.write_outputs(rows, optima, summary, intent, used, req.runs)
        return used
    used = await asyncio.to_thread(job)
    return results(used)


class LabReq(BaseModel):
    technique: str
    case: str
    seed: int = 0
    provider: str = "offline"


@app.post("/api/lab")
async def lab(req: LabReq):
    case = next(c for c in PLANNING_CASES if c["id"] == req.case)

    def job():
        task = build_case(case)
        llm = LLMClient(req.provider)
        prompts = []
        llm.listener = lambda t, p, r: prompts.append({"task": t, "prompt": p[-3000:], "response": r.text[:1200]})
        res = run_technique(req.technique, llm, task, seed=req.seed)
        sc = task.score(res.plan)
        opt = task.optimal()
        view = lambda plan: [{"category": k, "item": v, "name": CATALOG[v]["name"], "shop": CATALOG[v]["shop_name"],
                              "cost": task.cost(v)} for k, v in (plan or {}).items() if v in CATALOG]
        return {"technique": req.technique, "label": TECHNIQUE_LABELS[req.technique], "case": case["title"],
                "provider": llm.provider_name, "result": res.to_dict() | {"plan_view": view(res.plan)},
                "score": sc, "optimal": opt | {"plan_view": view(opt["plan"])},
                "request": task.request.to_dict(), "prompts": prompts[:30]}
    return await asyncio.to_thread(job)


@app.get("/api/memory")
def memory():
    return EpisodicMemory().episodes


@app.delete("/api/memory")
def clear_memory():
    EpisodicMemory().clear()
    return {"ok": True}


@app.websocket("/ws")
async def ws(socket: WebSocket):
    await socket.accept()
    queue: asyncio.Queue = asyncio.Queue()
    mission: Mission | None = None
    task: asyncio.Task | None = None

    async def pump():
        while True:
            msg = await queue.get()
            await socket.send_text(json.dumps(msg, ensure_ascii=False, default=str))

    pumper = asyncio.create_task(pump())
    try:
        while True:
            cmd = json.loads(await socket.receive_text())
            c = cmd.get("cmd")
            if c == "start":
                if task and not task.done():
                    task.cancel()
                mission = Mission(queue.put_nowait, provider=cmd.get("provider", "offline"),
                                  speed=float(cmd.get("speed", 1.0)), interactive=bool(cmd.get("interactive")))
                visit = int(cmd.get("visit") or len(EpisodicMemory().episodes) + 1)

                async def runner(m=mission, v=visit):
                    try:
                        await m.run(v)
                    except asyncio.CancelledError:
                        pass
                    except Exception as exc:  # surface errors in the UI instead of dying silently
                        queue.put_nowait({"type": "error", "data": {"text": repr(exc)}})
                        raise
                task = asyncio.create_task(runner())
            elif c == "speed" and mission:
                mission.speed = float(cmd.get("value", 1.0))
            elif c == "arrived" and mission:
                mission.arrived.set()
            elif c == "interactive" and mission:
                mission.interactive = bool(cmd.get("value"))
                if not mission.interactive:
                    mission.arrived.set()
            elif c == "pause" and mission:
                mission.paused = bool(cmd.get("value", True))
            elif c == "inject" and mission:
                mission.inject(cmd["event"])
                queue.put_nowait({"type": "chat", "data": {"who": "Operator", "text": f"Injected event: {cmd['event']['type']}"}})
            elif c == "stop" and task:
                task.cancel()
    except WebSocketDisconnect:
        pass
    finally:
        pumper.cancel()
        if task:
            task.cancel()


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=int(os.environ.get("PORT", 8765)))
