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

from . import api
from .llm.base import load_env

ROOT = Path(__file__).resolve().parents[1]
FRONT = ROOT / "frontend"
load_env()

app = FastAPI(title="Emporium Mind")
app.mount("/static", StaticFiles(directory=FRONT), name="static")


@app.get("/")
def index():
    return FileResponse(FRONT / "index.html")


@app.get("/api/config")
def config():
    return api.config()


@app.get("/api/mall")
def mall():
    return api.mall()


@app.get("/api/results")
def results(provider: str = "offline"):
    d = api.results(provider)
    return d if d is not None else JSONResponse({"error": "no results yet - run the evaluation"}, status_code=404)


class EvalReq(BaseModel):
    provider: str = "offline"
    runs: int = 5


@app.post("/api/eval")
async def evaluate(req: EvalReq):
    return await asyncio.to_thread(api.evaluate, req.provider, req.runs)


class LabReq(BaseModel):
    technique: str
    case: str
    seed: int = 0
    provider: str = "offline"


@app.post("/api/lab")
async def lab(req: LabReq):
    return await asyncio.to_thread(api.lab, req.technique, req.case, req.seed, req.provider)


@app.get("/api/memory")
def memory():
    return api.memory()


@app.delete("/api/memory")
def clear_memory():
    return api.clear_memory()


@app.websocket("/ws")
async def ws(socket: WebSocket):
    await socket.accept()
    queue: asyncio.Queue = asyncio.Queue()
    session = api.Session(queue.put_nowait)

    async def pump():
        while True:
            msg = await queue.get()
            await socket.send_text(json.dumps(msg, ensure_ascii=False, default=str))

    pumper = asyncio.create_task(pump())
    try:
        while True:
            session.handle(json.loads(await socket.receive_text()))
    except WebSocketDisconnect:
        pass
    finally:
        pumper.cancel()
        session.close()


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=int(os.environ.get("PORT", 8765)))
