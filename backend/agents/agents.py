"""The agents of Emporium Mind.

    Concierge   - talks to the family, extracts intent (zero/few-shot), recalls memories, RAG,
                  repairs failed purchases with a ReAct loop.
    Planner     - Budget Planner; chooses items with a reasoning technique (IO, CoT, SC, ToT, ...),
                  adapts its strategy after Critic feedback and re-plans on flash sales.
    Navigator   - Tree-of-Thought route planner over the mall graph; re-routes on outages.
    Critic      - reflection: verifies plans with tools, critiques, writes end-of-visit lessons.
    MallOps     - observes the environment (power, crowds, closures, sales) and broadcasts alerts.
    StoreAgent  - one per shop: answers stock queries and processes purchases (request-response).
    Shopper     - the (simulated) family: walks the route and gives feedback.
    Treasurer   - keeps the ledger; every purchase needs its approval (request-response) and it
                  broadcasts a warning when the remaining budget gets thin.
    DealScout   - listens to store promotions, ranks the live deals by rupees saved for the
                  family's open needs and posts them to the blackboard for the Planner.
"""

from __future__ import annotations

import itertools

from ..mall.data import CATALOG, CATEGORY_LABELS, SHOP_INDEX
from ..mall.routing import route_through
from ..reasoning import prompts as P
from ..reasoning.task import PlanningTask, ShoppingRequest
from ..reasoning.techniques import TECHNIQUE_LABELS, run_react, run_technique, _Run
from .memory import ShortTermMemory


class Agent:
    role = "agent"
    color = "#888"

    def __init__(self, name: str, ctx):
        self.name = name
        self.ctx = ctx
        self.inbox: list = []
        self.stm = ShortTermMemory()
        self.status = "idle"

    # --------------------------------------------------------------- helpers
    def think(self, text: str, status: str | None = None):
        if status:
            self.status = status
        self.ctx.emit("agent", {"agent": self.name, "status": self.status, "thought": text, "time": self.ctx.world.now()})

    def remember(self, kind, content):
        self.stm.add(kind, content, self.ctx.world.now())
        self.ctx.emit("memory", {"agent": self.name, "store": "short_term", "kind": kind, "content": _short(content)})

    def drain(self):
        msgs, self.inbox = self.inbox, []
        for m in msgs:
            self.stm.add("message", {"from": m.sender, "topic": m.topic}, self.ctx.world.now())
        return msgs

    def handle_request(self, msg):
        return {}

    def emit_trace(self, technique, result, title=""):
        self.ctx.emit("trace", {"agent": self.name, "technique": technique, "label": TECHNIQUE_LABELS.get(technique, technique),
                                "title": title, "entries": result.trace[:80],
                                "metrics": {"llm_calls": result.llm_calls, "tool_calls": result.tool_calls,
                                            "tokens": result.tokens, "steps": result.steps,
                                            "model_latency_s": result.model_latency_s}})


def _short(v, n=180):
    s = str(v)
    return s if len(s) <= n else s[:n - 3] + "..."


# =========================================================================== Store agents
class StoreAgent(Agent):
    role = "store"

    def __init__(self, shop_id, ctx):
        super().__init__(f"store:{shop_id}", ctx)
        self.shop = SHOP_INDEX[shop_id]
        self.items = [i for i in CATALOG.values() if i["shop"] == shop_id]
        self.announced_sale = False

    def observe(self):
        """Stores observe their own promotions and the inquiries on the bus."""
        w = self.ctx.world
        for m in self.drain():
            if m.topic == "shopping_inquiry":
                cats = set(m.content["categories"])
                offers = [w.item_view(i["id"]) for i in self.items if i["category"] in cats]
                if offers:
                    board = self.ctx.bb.read("offers", {})
                    board[self.shop["id"]] = [{"id": o["id"], "price": o["price"], "available": o["in_stock"] and o["shop_open"]}
                                              for o in offers]
                    self.ctx.bb.write("offers", board, self.name)
        d = w.discounts.get(self.shop["id"])
        if d and not self.announced_sale and w.clock < d["until"]:
            self.announced_sale = True
            self.ctx.bus.broadcast(self.name, "promotion", {"shop": self.shop["id"], "pct": d["pct"]},
                                   f"{self.shop['name']}: {d['pct']}% OFF now!")

    def handle_request(self, msg):
        w = self.ctx.world
        if msg.topic == "purchase":
            iid, qty = msg.content["item_id"], msg.content.get("qty", 1)
            price = w.price(iid)
            ok, why = w.buy(iid, qty)
            if ok:
                return {"ok": True, "item_id": iid, "paid": price * (qty if CATALOG[iid]["per_person"] else 1),
                        "summary": f"Sold {CATALOG[iid]['name']} for Rs {price * (qty if CATALOG[iid]['per_person'] else 1):,}"}
            alts = [i["id"] for i in self.items if i["category"] == CATALOG[iid]["category"] and i["id"] != iid
                    and w.in_stock(i["id"])]
            return {"ok": False, "reason": why, "alternatives": alts, "summary": f"Sorry - {why}"}
        if msg.topic == "stock_check":
            iid = msg.content["item_id"]
            return {"available": w.is_open(self.shop["id"]) and w.in_stock(iid), "price": w.price(iid),
                    "summary": f"{CATALOG[iid]['name']}: {'available' if w.in_stock(iid) else 'sold out'}"}
        return {}


# =========================================================================== Mall operations
class MallOpsAgent(Agent):
    role = "Mall Operations & Security"
    color = "#e0a526"

    def __init__(self, ctx):
        super().__init__("ops", ctx)
        self.seen_history = 0
        self.alerted_crowd = set()

    def observe(self, changes):
        w = self.ctx.world
        new = w.history[self.seen_history:]
        self.seen_history = len(w.history)
        facts = [{"type": h["type"], "text": h.get("text", h["type"]), **{k: v for k, v in h.items() if k not in ("text",)}}
                 for h in new]
        for c in changes:
            facts.append({"type": c["type"], "text": f"{c['type'].replace('_', ' ')}: {SHOP_INDEX[c['shop']]['name']}",
                          **c})
        crowd = {z: v for z, v in w.crowd.items() if z in ("food_court", "F0", "F1", "F2", "F3")}
        if not facts and all(v <= 0.85 or z in self.alerted_crowd for z, v in crowd.items()):
            return []
        d = self.ctx.llm.call("ops_assess", f"Mall Ops: assess changes {facts} crowd {crowd}",
                              {"changes": facts, "crowd": {z: v for z, v in crowd.items() if z not in self.alerted_crowd}},
                              0.2).data
        alerts = d.get("alerts", [])
        for z, v in crowd.items():
            if v > 0.85:
                self.alerted_crowd.add(z)
        self.ctx.bb.write("mall_status", w.snapshot(), self.name)
        for a in alerts:
            fact = next((f for f in facts if f["text"] == a["text"]), {})
            self.think(f"Observed: {a['text']} -> broadcasting {a['severity']} alert.", "broadcasting")
            self.ctx.bus.broadcast(self.name, "alert", {"severity": a["severity"], "text": a["text"], "fact": fact},
                                   a["text"])
        return alerts


# =========================================================================== Concierge
class ConciergeAgent(Agent):
    role = "Concierge (customer-facing)"
    color = "#1aa37a"

    def __init__(self, ctx):
        super().__init__("concierge", ctx)

    def understand(self, utterance: str) -> ShoppingRequest:
        """Zero-shot first; if the parse is incomplete, adapt and switch to few-shot."""
        self.think("Parsing the family's request (zero-shot)...", "understanding")
        z = self.ctx.llm.call("intent_parse", P.intent_prompt(utterance, None), {"utterance": utterance, "examples": None}, 0.2).data
        self.ctx.emit("intent", {"mode": "zero_shot", "parsed": {k: z.get(k) for k in ("needs", "budget", "party_size", "avoid_tags")}})
        incomplete = (not z.get("budget")) or len(z.get("needs") or []) < 3 or (z.get("party_size") or 1) == 1
        chosen, mode = z, "zero_shot"
        if incomplete:
            self.think(f"Zero-shot parse looks incomplete (needs={z.get('needs')}, budget={z.get('budget')}, "
                       f"party={z.get('party_size')}). Roman-Urdu words not understood -> retry with few-shot examples.",
                       "adapting")
            f = self.ctx.llm.call("intent_parse", P.intent_prompt(utterance, P.INTENT_FEW_SHOT_EXAMPLES),
                                  {"utterance": utterance, "examples": P.INTENT_FEW_SHOT_EXAMPLES}, 0.2).data
            self.ctx.emit("intent", {"mode": "few_shot", "parsed": {k: f.get(k) for k in ("needs", "budget", "party_size", "avoid_tags")},
                                     "learned": f.get("learned_words", {})})
            chosen, mode = f, "few_shot"
        req = ShoppingRequest(needs=[n for n in (chosen.get("needs") or []) if n in CATEGORY_LABELS],
                              budget=int(chosen.get("budget") or 30000), party_size=int(chosen.get("party_size") or 1),
                              like_tags=list(chosen.get("like_tags") or []), avoid_tags=list(chosen.get("avoid_tags") or []),
                              utterance=utterance)
        self.stm.set_fact("intent_mode", mode)
        self.remember("request", req.to_dict())
        return req

    def apply_episodic(self, req: ShoppingRequest, recall: dict) -> list[str]:
        """Merge preferences learned in earlier visits into the new request."""
        changes = []
        prefs = recall.get("preferences", {})
        for t in prefs.get("like_tags", []):
            if t not in req.like_tags:
                req.like_tags.append(t)
                changes.append(f"like '{t}'")
        if prefs.get("avoid_crowds") and not req.avoid_crowds:
            req.avoid_crowds = True
            changes.append("avoid crowds")
        for b in prefs.get("fav_brands", []):
            if b not in req.fav_brands:
                req.fav_brands.append(b)
                changes.append(f"favourite {SHOP_INDEX[b]['name']}")
        return changes

    def rag(self, query: str, category: str | None = None, k=3):
        hits = self.ctx.vectors.search(query, k=k, category=category)
        self.ctx.emit("rag", {"agent": self.name, "query": query, "hits": hits})
        return hits

    def react_repair(self, category, remaining_budget, req: ShoppingRequest, avoid_items):
        """ReAct micro-loop to find a replacement when a purchase fails."""
        sub = ShoppingRequest(needs=[category], budget=max(0, remaining_budget), party_size=req.party_size,
                              like_tags=req.like_tags, avoid_tags=req.avoid_tags, fav_brands=req.fav_brands,
                              avoid_crowds=req.avoid_crowds)
        task = PlanningTask(sub, self.ctx.world, "repair")
        run = _Run("react", self.ctx.llm, task)
        plan = run_react(self.ctx.llm, task, seed=self.ctx.seed + 77, temperature=0.4, max_steps=8,
                         avoid_items=avoid_items, _run=run)
        res = run.done(plan)
        self.emit_trace("react", res, f"Repair {category}")
        return res.plan.get(category), res


# =========================================================================== Budget planner
class PlannerAgent(Agent):
    role = "Budget Planner"
    color = "#3b6fd8"

    def __init__(self, ctx):
        super().__init__("planner", ctx)
        self.technique = "io"

    def plan(self, req: ShoppingRequest, technique: str, title: str):
        self.technique = technique
        self.think(f"Planning with {TECHNIQUE_LABELS[technique]} ...", "reasoning")
        task = PlanningTask(req, self.ctx.world, "live")
        res = run_technique(technique, self.ctx.llm, task, seed=self.ctx.seed)
        self.emit_trace(technique, res, title)
        total = sum(task.cost(i) for i in res.plan.values())
        self.remember("plan", {"technique": technique, "plan": res.plan, "total": total})
        return res, task


# =========================================================================== Critic
class CriticAgent(Agent):
    role = "Critic (reflection)"
    color = "#d14b4b"

    def __init__(self, ctx):
        super().__init__("critic", ctx)

    def review(self, task: PlanningTask, plan: dict):
        self.think("Verifying the plan with calculator + availability tools, then critiquing...", "reflecting")
        rep = task.validate(plan)
        tool_report = {k: rep[k] for k in ("valid", "issues", "total", "leftover")}
        d = self.ctx.llm.call("critique", P.critique_prompt(task, plan, tool_report),
                              task.payload() | {"plan": plan, "tool_report": tool_report}, 0.2).data
        self.remember("critique", {"verdict": d.get("verdict"), "issues": d.get("issues")})
        self.think(f"Verdict {d.get('verdict')}: " + ("; ".join(d.get("issues", [])) or "no issues"), "reflecting")
        return d, tool_report

    def final_reflection(self, log: dict) -> list[dict]:
        """Turn the visit into reusable lessons for episodic memory."""
        lessons = []
        if log.get("draft_rejected"):
            lessons.append({"text": "Quick input-output draft plan was rejected by the Critic "
                                    f"({log['draft_rejected']}). Plan deliberately with Tree of Thoughts from the start.",
                            "rule": "planner_skip_io"})
        for esc in log.get("escalator_failures", []):
            lessons.append({"text": f"Escalator {esc} stopped during load-shedding on chaand raat; it cost a re-route. "
                                    f"Avoid {esc} in the evening peak.", "rule": f"avoid_{esc}"})
        if log.get("crowd_dinner"):
            lessons.append({"text": "Food court was packed around dinner time; family wanted a quieter place. "
                                    "Prefer low-queue outlets and avoid crowds.", "rule": "avoid_crowds"})
        for fb in log.get("feedback", []):
            lessons.append({"text": f"Family feedback: {fb}", "rule": "pref_feedback"})
        for s in log.get("sales", []):
            lessons.append({"text": f"{SHOP_INDEX[s]['name']} ran a flash sale early in the evening - visit it first.",
                            "rule": f"visit_first_{s}"})
        if log.get("repairs"):
            lessons.append({"text": f"Items sold out mid-visit ({', '.join(log['repairs'])}); verify stock before walking.",
                            "rule": "verify_stock"})
        self.think(f"Final reflection: {len(lessons)} lessons written to episodic memory.", "reflecting")
        return lessons


# =========================================================================== Navigator
class NavigatorAgent(Agent):
    role = "Navigator (Tree of Thoughts)"
    color = "#e08a1e"

    def __init__(self, ctx):
        super().__init__("navigator", ctx)
        self.avoid: set[str] = set()

    def orderings(self, stops: list[str], first: str | None):
        """Thought generation: candidate visiting orders (cinema always last)."""
        cinema = [s for s in stops if s == "universal_cinemas"]
        food = [s for s in stops if SHOP_INDEX[s]["category"] in ("food",)]
        shops = [s for s in stops if s not in cinema and s not in food]
        tail = food + cinema
        floor_up = sorted(shops, key=lambda s: (SHOP_INDEX[s]["floor"], SHOP_INDEX[s]["door"][0]))
        floor_up_west = sorted(shops, key=lambda s: (SHOP_INDEX[s]["floor"], -SHOP_INDEX[s]["door"][0]))
        nn, cur, left = [], "entrance", list(shops)
        while left:
            nxt = min(left, key=lambda s: route_through([s], self.ctx.world, start=cur, avoid=self.avoid)["total_minutes"])
            nn.append(nxt)
            left.remove(nxt)
            cur = nxt
        crowd = sorted(shops, key=lambda s: self.ctx.world.crowd.get(s, 0))
        opts = [("Floor-by-floor (east first)", floor_up_west), ("Floor-by-floor (west first)", floor_up),
                ("Nearest neighbour", nn), ("Quietest shops first", crowd)]
        if first and first in shops:
            opts.append((f"{SHOP_INDEX[first]['name']} first", [first] + [s for s in nn if s != first]))
        seen, out = set(), []
        for name, o in opts:
            key = tuple(o)
            if key not in seen:
                seen.add(key)
                out.append({"name": name, "stops": list(o) + tail})
        return out

    def plan_route(self, stops: list[str], deadline_min: int, first: str | None = None, start="entrance",
                   browse_min: float = 9.0):
        w = self.ctx.world
        self.think(f"Tree of Thoughts over visiting orders for {len(stops)} stops (avoid: {sorted(self.avoid) or 'none'})",
                   "routing")
        cands = self.orderings(stops, first)
        self.ctx.llm.call("route_propose", P.route_prompt(stops), {"heuristic_orderings": cands}, 0.5)
        evaluated = []
        for c in cands:
            r = route_through(c["stops"], w, start=start, avoid=self.avoid)
            minutes = r["total_minutes"] + browse_min * len(c["stops"])
            exposure = sum(w.crowd.get(s, 0.3) for s in c["stops"]) / max(1, len(c["stops"]))
            meets = w.clock + minutes <= deadline_min
            evaluated.append({"name": c["name"], "stops": c["stops"], "minutes": round(minutes, 1),
                              "crowd_exposure": round(exposure, 2), "meets_deadline": meets, "uses": r["uses"]})
        d = self.ctx.llm.call("route_evaluate", P.route_prompt(stops, evaluated), {"evaluated": evaluated}, 0.2).data
        choice = next((e for e in evaluated if e["name"] == d.get("choice")), None) or min(evaluated, key=lambda e: e["minutes"])
        self.ctx.emit("tot_route", {"branches": evaluated, "scores": d.get("scores", []), "choice": choice["name"],
                                    "justification": d.get("justification", "")})
        self.think(f"Chose '{choice['name']}' ({choice['minutes']} min incl. browsing, uses {choice['uses'] or ['walkways']}).",
                   "routing")
        return choice


# =========================================================================== Shopper (family)
class ShopperAgent(Agent):
    role = "Shopper family"
    color = "#c0399f"

    def __init__(self, ctx):
        super().__init__("shopper", ctx)
        self.position = "entrance"
        self.feedback_given = False

    def react_to_item(self, item_id: str, req: ShoppingRequest):
        """Family looks at an item in the shop and may give feedback (user-in-the-loop)."""
        it = CATALOG[item_id]
        if it["category"] == "women_outfit" and "pastel" not in it["tags"] and not self.feedback_given:
            self.feedback_given = True
            return "Yeh rang bohat tez hai - something pastel please, aur embroidered ho to behtar."
        return None


# =========================================================================== Treasurer
class TreasurerAgent(Agent):
    role = "Treasurer"
    color = "#3fb4a6"

    def __init__(self, ctx):
        super().__init__("treasurer", ctx)
        self.budget = 0
        self.spent = 0
        self.ledger: list[dict] = []
        self.warned = False

    def open_account(self, budget):
        self.budget = budget
        self.think(f"Ledger opened: Rs {budget:,} for the evening.", "ready")
        self.ctx.bb.write("ledger", {"budget": budget, "spent": 0, "left": budget}, self.name)

    def handle_request(self, msg):
        if msg.topic == "approve_purchase":
            cost, committed = msg.content["cost"], msg.content.get("committed", 0)
            left = self.budget - self.spent
            ok = cost <= left
            note = (f"Approved Rs {cost:,}; Rs {left - cost:,} left after this, Rs {committed:,} still committed."
                    if ok else f"Rejected: Rs {cost:,} exceeds the Rs {left:,} left.")
            self.think(note, "approving" if ok else "blocking")
            return {"ok": ok, "left": left, "summary": note}
        if msg.topic == "record_purchase":
            self.spent += msg.content["paid"]
            self.ledger.append(msg.content)
            left = self.budget - self.spent
            self.ctx.bb.write("ledger", {"budget": self.budget, "spent": self.spent, "left": left}, self.name)
            if left < 0.15 * self.budget and not self.warned:
                self.warned = True
                self.ctx.bus.broadcast(self.name, "budget_low", {"left": left},
                                       f"Budget low: only Rs {left:,} left")
            return {"ok": True, "summary": f"Recorded; spent Rs {self.spent:,}"}
        return {}


# =========================================================================== Deal scout
class DealScoutAgent(Agent):
    role = "Deal Scout"
    color = "#e06c9f"

    def __init__(self, ctx):
        super().__init__("dealscout", ctx)
        self.seen: set = set()

    def scan(self, open_needs: list[str], party: int):
        """Observe promotion broadcasts, rank deals by rupees saved for open needs, tell the Planner."""
        w = self.ctx.world
        found = []
        for m in self.drain():
            if m.topic != "promotion":
                continue
            shop = m.content["shop"]
            if shop in self.seen:
                continue
            self.seen.add(shop)
            for it in CATALOG.values():
                if it["shop"] != shop or it["category"] not in open_needs:
                    continue
                q = party if it["per_person"] else 1
                saved = (it["price"] - w.price(it["id"])) * q
                if saved > 0:
                    found.append({"item": it["id"], "name": it["name"], "shop": it["shop_name"], "saved": saved})
        if not found:
            return []
        found.sort(key=lambda d: -d["saved"])
        self.ctx.bb.write("deals", found[:5], self.name)
        top = found[0]
        self.think(f"Ranked {len(found)} live deal(s). Best: {top['name']} at {top['shop']} saves Rs {top['saved']:,}.",
                   "scouting")
        self.ctx.bus.send(self.name, "planner", "deal_tip", {"deals": found[:3]},
                          f"Deal tip: {top['name']} saves Rs {top['saved']:,}")
        return found
