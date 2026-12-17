"""Agent communication.

Four mechanisms are implemented and all are used during a mission:
  1. Direct messaging      bus.send(sender, receiver, topic, content)      -> receiver inbox
  2. Broadcast             bus.broadcast(sender, topic, content)            -> every subscriber
  3. Request-response      bus.request(sender, receiver, topic, content)    -> synchronous reply
  4. Shared state          Blackboard.write(key, value, author)             -> versioned shared memory
Every exchange is logged and streamed to the 3D UI (beams between avatars).
"""

from __future__ import annotations

import itertools
from dataclasses import dataclass, field

_ids = itertools.count(1)


@dataclass
class Message:
    sender: str
    receiver: str               # agent name or "*" for broadcast
    kind: str                   # direct | broadcast | request | response
    topic: str
    content: dict
    time: str = ""
    reply_to: int | None = None
    id: int = field(default_factory=lambda: next(_ids))

    def to_dict(self):
        return {"id": self.id, "from": self.sender, "to": self.receiver, "kind": self.kind, "topic": self.topic,
                "content": self.content, "time": self.time, "reply_to": self.reply_to}


class MessageBus:
    def __init__(self, clock, emit):
        self.agents: dict = {}
        self.subscriptions: dict[str, set] = {}
        self.log: list[Message] = []
        self.clock = clock          # callable -> "HH:MM"
        self.emit = emit

    def register(self, agent, topics=()):
        self.agents[agent.name] = agent
        for t in topics:
            self.subscriptions.setdefault(t, set()).add(agent.name)

    def _record(self, msg: Message, summary: str = ""):
        self.log.append(msg)
        self.emit("message", msg.to_dict() | {"summary": summary or msg.topic})

    def send(self, sender, receiver, topic, content, summary=""):
        msg = Message(sender, receiver, "direct", topic, content, self.clock())
        self._record(msg, summary)
        self.agents[receiver].inbox.append(msg)
        return msg

    def broadcast(self, sender, topic, content, summary=""):
        msg = Message(sender, "*", "broadcast", topic, content, self.clock())
        self._record(msg, summary)
        for name in self.subscriptions.get(topic, set()) | self.subscriptions.get("*", set()):
            if name != sender:
                self.agents[name].inbox.append(msg)
        return msg

    def request(self, sender, receiver, topic, content, summary=""):
        req = Message(sender, receiver, "request", topic, content, self.clock())
        self._record(req, summary)
        reply = self.agents[receiver].handle_request(req) or {}
        resp = Message(receiver, sender, "response", topic, reply, self.clock(), reply_to=req.id)
        self._record(resp, reply.get("summary", f"re: {topic}"))
        return reply

    def stats(self):
        out = {"direct": 0, "broadcast": 0, "request": 0, "response": 0}
        for m in self.log:
            out[m.kind] += 1
        return out


class Blackboard:
    def __init__(self, emit):
        self.data: dict = {}
        self.version: dict = {}
        self.emit = emit

    def write(self, key, value, author):
        self.data[key] = value
        self.version[key] = self.version.get(key, 0) + 1
        self.emit("blackboard", {"key": key, "author": author, "version": self.version[key],
                                 "preview": _preview(value)})

    def read(self, key, default=None):
        return self.data.get(key, default)


def _preview(v):
    s = str(v)
    return s if len(s) < 160 else s[:157] + "..."
