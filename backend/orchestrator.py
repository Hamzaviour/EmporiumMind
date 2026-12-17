"""End-to-end mission: "Chaand Raat Rush" at Emporium Mall.

Main decision loop (one iteration = walk to next stop -> time passes -> observe -> communicate
-> adapt -> act/purchase).  Explicit stopping conditions:
    1. mission_complete  - every needed item purchased and family seated at the cinema
    2. mall_closing      - simulated clock reaches 23:00
    3. iteration_limit   - more than MAX_ITERATIONS loop iterations (safety net)
    4. budget_exhausted  - nothing affordable remains for an unmet need
Inner loops (ReAct, reflection rounds, route ToT) have their own termination rules.
"""

from __future__ import annotations

import asyncio
import time

from .agents.agents import (ConciergeAgent, CriticAgent, DealScoutAgent, MallOpsAgent, NavigatorAgent, PlannerAgent,
                            ShopperAgent, StoreAgent, TreasurerAgent)
from .agents.bus import Blackboard, MessageBus
from .agents.memory import EpisodicMemory, VectorStore
from .llm.base import LLMClient
from .mall.data import CATALOG, CATEGORY_LABELS, SHOP_INDEX
from .mall.routing import route_through, shop_node
from .mall.world import MallWorld, hhmm, parse_hhmm
from .reasoning.task import PlanningTask, ShoppingRequest

UTTERANCE = ("Assalam o Alaikum! Chaand raat hai - hum 5 log hain, budget 60 hazar. Ammi ke liye tohfa, "
             "wife ke liye Eid ka joda, mere liye kurta aur joote, phir khana aur 9:30 wali film.")

SCENARIO = [  # (time, event) - Lahore-specific disruptions
    ("18:05", {"type": "flash_sale", "shop": "khaadi", "pct": 30, "duration": 40}),
    ("18:30", {"type": "load_shedding", "escalator": "@on_route"}),
    ("18:45", {"type": "stock_out", "item": "@next_planned"}),
    ("19:20", {"type": "crowd_surge", "zone": "food_court", "level": 0.95}),
    ("20:15", {"type": "power_restored"}),
]

MAX_ITERATIONS = 40
CLOSING = parse_hhmm("23:00")
MOVIE_TIME = "21:30"
BROWSE_MIN = 15
DINNER_MIN = 40
DINNER_EARLIEST = parse_hhmm("19:40")


class Context:
    def __init__(self, world, emit, provider, seed):
        self.world = world
        self.emit = emit
        self.seed = seed
        self.llm = LLMClient(provider, seed=seed, listener=self._on_llm)
        self.bus = MessageBus(world.now, emit)
        self.bb = Blackboard(emit)
        self.episodic = EpisodicMemory()
        self.vectors = VectorStore(CATALOG)

    def _on_llm(self, task, prompt, resp):
        self.emit("llm", {"task": task, "prompt": prompt[-2200:], "response": resp.text[:900],
                          "tokens": resp.prompt_tokens + resp.completion_tokens, "provider": resp.provider,
                          "fallback": resp.fallback})


class Mission:
    def __init__(self, emit, provider="offline", speed=1.0, seed=11, interactive=False):
        self.raw_emit = emit
        self.interactive = interactive          # player walks the family in the 3D game
        self.arrived = asyncio.Event()
        self.speed = speed
        self.provider = provider
        self.seed = seed
        self.paused = False
        self.injected: list[dict] = []
        self.running = False

    # ------------------------------------------------------------------ plumbing
    def emit(self, kind, data):
        self.raw_emit({"type": kind, "data": data})

    async def pace(self, seconds):
        while self.paused:
            await asyncio.sleep(0.1)
        await asyncio.sleep(seconds / max(0.1, self.speed))

    def say(self, who, text):
        self.emit("chat", {"who": who, "text": text, "time": self.world.now()})

    def inject(self, ev):
        self.injected.append(ev)

    # ------------------------------------------------------------------ setup
    def setup(self, visit):
        self.world = MallWorld(seed=self.seed, start="18:00", day="Chaand Raat")
        self.ctx = Context(self.world, self.emit, self.provider, self.seed + visit)
        c = self.ctx
        self.concierge, self.planner = ConciergeAgent(c), PlannerAgent(c)
        self.navigator, self.critic = NavigatorAgent(c), CriticAgent(c)
        self.ops, self.shopper = MallOpsAgent(c), ShopperAgent(c)
        c.bus.register(self.concierge, ["alert", "promotion"])
        c.bus.register(self.planner, ["alert", "promotion"])
        c.bus.register(self.navigator, ["alert"])
        c.bus.register(self.critic, [])
        c.bus.register(self.ops, [])
        c.bus.register(self.shopper, [])
        self.treasurer, self.scout = TreasurerAgent(c), DealScoutAgent(c)
        c.bus.register(self.treasurer, [])
        c.bus.register(self.scout, ["promotion"])
        self.stores = {}
        for sid in {it["shop"] for it in CATALOG.values()}:
            s = StoreAgent(sid, c)
            self.stores[sid] = s
            c.bus.register(s, ["shopping_inquiry"])
        self.scenario = [(parse_hhmm(t), dict(e)) for t, e in SCENARIO]
        self.current_route = None
        self.log = {"draft_rejected": None, "escalator_failures": [], "crowd_dinner": False, "feedback": [],
                    "sales": [], "repairs": [], "replans": 0, "adaptations": []}

    # ------------------------------------------------------------------ main entry
    async def run(self, visit: int = 1):
        self.running = True
        t_start = time.perf_counter()
        self.setup(visit)
        w, c = self.world, self.ctx
        self.emit("reset", {"visit": visit, "world": w.snapshot(), "provider": c.llm.provider_name})
        self.emit("phase", {"name": "Arrival", "text": f"Visit #{visit} - {w.day}, {w.now()} at the main entrance"})
        self.emit("move", {"actor": "shopper", "teleport": shop_node("entrance")})
        await self.pace(0.8)

        # ---- 1. Understanding (zero-shot vs few-shot) ------------------------------------
        self.say("Family", UTTERANCE)
        await self.pace(1.0)
        req = self.concierge.understand(UTTERANCE)
        await self.pace(0.8)
        self.say("Family", "Aur haan - rush bilkul pasand nahi, bachay thak jaatay hain.")
        self.concierge.stm.set_fact("dislikes_crowds", True)
        self.concierge.remember("preference", "Family dislikes crowds (said at arrival)")
        await self.pace(0.6)

        # ---- 2. Episodic recall ----------------------------------------------------------------
        recall = c.episodic.recall("chaand raat family shopping escalator crowd plan budget")
        rules = {l.get("rule") for l in recall["lessons"]}
        self.emit("memory", {"agent": "concierge", "store": "episodic", "kind": "recall",
                             "content": f"{recall['episodes']} past visit(s); {len(recall['lessons'])} relevant lessons",
                             "lessons": recall["lessons"]})
        if recall["episodes"]:
            changes = self.concierge.apply_episodic(req, recall)
            self.concierge.think("Episodic memory: " + ("; ".join(l["text"] for l in recall["lessons"][:4])), "remembering")
            if changes:
                self.log["adaptations"].append(f"Request enriched from memory: {', '.join(changes)}")
                self.concierge.think(f"Applied remembered preferences: {', '.join(changes)}", "remembering")
            for r in rules:
                if r and r.startswith("avoid_E"):
                    self.navigator.avoid.add(r.split("_")[1])
            await self.pace(1.0)
        else:
            self.concierge.think("No previous visits in episodic memory - starting fresh.", "remembering")
        c.bb.write("request", req.to_dict(), "concierge")
        self.treasurer.open_account(req.budget)
        self.say("Concierge", f"Ji bilkul! {req.party_size} people, Rs {req.budget:,}: "
                              + ", ".join(CATEGORY_LABELS[n] for n in req.needs) + ". Let me coordinate the team.")

        # ---- 3. Broadcast inquiry -> stores post offers to the blackboard -------------------
        c.bus.broadcast("concierge", "shopping_inquiry", {"categories": req.needs, "party": req.party_size},
                        f"Inquiry to all stores: {', '.join(req.needs)}")
        for s in self.stores.values():
            s.observe()
        self.concierge.rag("pastel embroidered gift for mother traditional", category="gift")
        await self.pace(1.0)

        # ---- 4. Planning + reflection (initially sub-optimal decision improved by feedback) --
        self.emit("phase", {"name": "Planning", "text": "Budget Planner + Critic reflection loop"})
        c.bus.send("concierge", "planner", "plan_request", req.to_dict(), "Please plan purchases")
        first_tech = "tot" if "planner_skip_io" in rules else "io"
        if first_tech == "tot":
            self.planner.think("Episodic lesson: last time my quick IO draft was rejected -> plan with Tree of Thoughts "
                               "straight away.", "adapting")
        plan, task = await self.plan_with_reflection(req, first_tech)
        c.bb.write("plan", plan, "planner")

        # ---- 5. Route (ToT) ----------------------------------------------------------------------
        self.emit("phase", {"name": "Routing", "text": "Navigator explores alternative visiting orders"})
        purchased: dict[str, dict] = {}
        spent = 0
        first = "khaadi" if "visit_first_khaadi" in rules else None
        route = self.make_route(plan, first)
        await self.pace(1.0)

        # ---- 6. Execution loop -------------------------------------------------------------------
        self.emit("phase", {"name": "Shopping", "text": "Observe - communicate - adapt - act loop"})
        current, iteration, stop_reason = "entrance", 0, None
        while True:
            iteration += 1
            remaining = [cat for cat in req.needs if cat not in purchased]
            # ---- stopping conditions
            if not remaining:
                stop_reason = "mission_complete"
                break
            if w.clock >= CLOSING:
                stop_reason = "mall_closing"
                break
            if iteration > MAX_ITERATIONS:
                stop_reason = "iteration_limit"
                break
            stops = [s for s in route["stops"] if any(CATALOG[plan[cat]]["shop"] == s for cat in remaining)]
            if not stops:
                route = self.make_route({k: v for k, v in plan.items() if k in remaining}, None, start=current)
                stops = route["stops"]
                if not stops:
                    stop_reason = "budget_exhausted"
                    break
            target = stops[0]
            if SHOP_INDEX[target]["category"] == "food" and w.clock < DINNER_EARLIEST:
                wait = DINNER_EARLIEST - w.clock
                self.say("Family", "Abhi bhook nahi lagi - kids want Fun Factory first, khana thori der baad.")
                self.shopper.think(f"Family enjoys Fun Factory / The Boulevard for {wait:.0f} min before dinner.", "leisure")
                changes = self.advance(wait, plan, purchased)
                await self.pace(1.0)
                plan, route = await self.observe_and_adapt(req, plan, purchased, spent, route, current, changes)
                continue
            self.emit("loop", {"iteration": iteration, "time": w.now(), "target": SHOP_INDEX[target]["name"],
                               "remaining": remaining, "spent": spent})

            # ---- act: walk
            leg = route_through([target], w, start=current, avoid=self.navigator.avoid)["legs"][0]
            self.navigator.think(f"Leading family to {SHOP_INDEX[target]['name']} ({leg['minutes']:.1f} min via "
                                 f"{', '.join(k for k in leg['kinds'] if k != 'walk') or 'walkway'}).", "guiding")
            self.emit("move", {"actor": "shopper", "waypoints": leg["waypoints"], "minutes": leg["minutes"],
                               "target": target, "interactive": self.interactive,
                               "duration_ms": int(max(1.2, leg["minutes"]) * 650 / max(0.1, self.speed))})
            if self.interactive:
                # the player walks there in the game; the client reports arrival (autopilot fallback after 4 min)
                self.arrived.clear()
                try:
                    await asyncio.wait_for(self.arrived.wait(), timeout=240)
                except asyncio.TimeoutError:
                    self.emit("chat", {"who": "Navigator", "text": "Taking over on autopilot.", "time": w.now()})
            else:
                await self.pace(max(1.2, leg["minutes"]) * 0.65)
            changes = self.advance(leg["minutes"], plan, purchased)
            current = target

            # ---- observe / communicate / adapt
            plan, route = await self.observe_and_adapt(req, plan, purchased, spent, route, current, changes)
            if target not in [CATALOG[plan[cat]]["shop"] for cat in req.needs if cat not in purchased and cat in plan]:
                continue  # plan changed - this shop no longer needed

            # ---- act: purchases at this shop
            for cat in [k for k in req.needs if k not in purchased and k in plan and CATALOG[plan[k]]["shop"] == target]:
                iid = plan[cat]
                fb = self.shopper.react_to_item(iid, req)
                if fb:
                    plan = await self.handle_feedback(fb, req, plan, purchased, spent, cat)
                    route = self.make_route({k: v for k, v in plan.items() if k not in purchased}, None, start=current)
                    if CATALOG[plan[cat]]["shop"] != target:
                        continue
                    iid = plan[cat]
                if cat == "movie":
                    await self.wait_for_show()
                qty = req.party_size if CATALOG[iid]["per_person"] else 1
                cost = w.price(iid) * (qty if CATALOG[iid]["per_person"] else 1)
                ok = c.bus.request("concierge", "treasurer", "approve_purchase",
                                   {"cost": cost, "committed": self.committed(plan, purchased, req, cat)},
                                   f"Approve Rs {cost:,} for {CATALOG[iid]['name']}?")
                if not ok.get("ok"):
                    self.log["adaptations"].append(f"Treasurer blocked {CATALOG[iid]['name']} (over budget)")
                    plan = await self.replan_remaining(req, plan, purchased, spent, "Treasurer budget block", only=[cat])
                    route = self.make_route({k: v for k, v in plan.items() if k not in purchased}, None, start=current)
                    continue
                resp = c.bus.request("concierge", f"store:{target}", "purchase", {"item_id": iid, "qty": qty},
                                     f"Buy {CATALOG[iid]['name']}")
                if resp.get("ok"):
                    purchased[cat] = {"item": iid, "paid": resp["paid"], "time": w.now()}
                    spent += resp["paid"]
                    self.remember_purchase(cat, iid, resp["paid"], spent, req)
                else:
                    self.concierge.think(f"Purchase failed ({resp.get('reason')}). Starting ReAct repair loop for {cat}.",
                                         "repairing")
                    self.log["repairs"].append(CATALOG[iid]["name"])
                    new_iid, _ = self.concierge.react_repair(cat, req.budget - spent - self.committed(plan, purchased, req, cat),
                                                            req, [iid])
                    if new_iid:
                        plan[cat] = new_iid
                        self.log["adaptations"].append(f"{cat}: {CATALOG[iid]['name']} sold out -> {CATALOG[new_iid]['name']}")
                        self.say("Concierge", f"{CATALOG[iid]['name']} just sold out - found {CATALOG[new_iid]['name']} instead.")
                        if CATALOG[new_iid]["shop"] == target:
                            resp = c.bus.request("concierge", f"store:{target}", "purchase", {"item_id": new_iid, "qty": qty},
                                                 f"Buy {CATALOG[new_iid]['name']}")
                            if resp.get("ok"):
                                purchased[cat] = {"item": new_iid, "paid": resp["paid"], "time": w.now()}
                                spent += resp["paid"]
                                self.remember_purchase(cat, new_iid, resp["paid"], spent, req)
                        route = self.make_route({k: v for k, v in plan.items() if k not in purchased}, None, start=current)
                c.bb.write("purchases", purchased, "concierge")
                await self.pace(0.7)
            dwell = DINNER_MIN if SHOP_INDEX[target]["category"] == "food" else BROWSE_MIN
            if SHOP_INDEX[target]["category"] != "cinema":
                self.advance(dwell, plan, purchased)
                await self.pace(0.6)

        # ---- 7. Final reflection & episodic memory -------------------------------------------
        self.emit("phase", {"name": "Reflection", "text": f"Loop stopped: {stop_reason}"})
        final_task = PlanningTask(req, self.world, "final")
        sat = sum(final_task.item_utility(p["item"]) for p in purchased.values())
        lessons = self.critic.final_reflection(self.log)
        meter = c.llm.meter.snapshot()
        summary = {"visit": visit, "stop_reason": stop_reason, "iterations": iteration, "finish_time": w.now(),
                   "spent": spent, "budget": req.budget, "satisfaction": round(sat, 1),
                   "purchased": {k: CATALOG[v["item"]]["name"] for k, v in purchased.items()},
                   "replans": self.log["replans"], "adaptations": self.log["adaptations"],
                   "messages": c.bus.stats(), "llm": meter, "wall_s": round(time.perf_counter() - t_start, 1),
                   "first_planner": first_tech, "avoided": sorted(self.navigator.avoid)}
        prefs = {"like_tags": sorted(set(req.like_tags)), "avoid_crowds": req.avoid_crowds or self.log["crowd_dinner"]}
        ep = c.episodic.save_episode({"visit": visit, "request": req.to_dict(), "preferences": prefs,
                                      "incidents": [h for h in w.history], "lessons": lessons, "summary": summary})
        self.emit("memory", {"agent": "critic", "store": "episodic", "kind": "save",
                             "content": f"Episode #{ep['id']} saved with {len(lessons)} lessons", "lessons": lessons})
        self.emit("done", summary | {"previous": recall.get("last_visit") or None})
        self.say("Concierge", f"Eid Mubarak in advance! Spent Rs {spent:,} of Rs {req.budget:,}. Enjoy the 9:30 show!")
        self.running = False
        return summary

    # ------------------------------------------------------------------ planning with reflection
    async def plan_with_reflection(self, req, technique, max_rounds=3, title="Initial plan"):
        tech = technique
        plan, task = None, None
        for rnd in range(1, max_rounds + 1):
            res, task = self.planner.plan(req, tech, f"{title} (round {rnd})")
            plan = res.plan
            total = sum(task.cost(i) for i in plan.values())
            self.emit("plan", {"version": rnd, "technique": tech, "plan": self.plan_view(plan, task), "total": total,
                               "budget": req.budget})
            self.ctx.bus.send("planner", "critic", "review_request", {"plan": plan}, f"Plan v{rnd} for review")
            await self.pace(1.0)
            verdict, rep = self.critic.review(task, plan)
            self.ctx.bus.send("critic", "planner", "review", verdict, f"Verdict: {verdict.get('verdict')}")
            self.emit("critique", {"round": rnd, "verdict": verdict.get("verdict"), "issues": verdict.get("issues", []),
                                   "suggestions": verdict.get("suggestions", []), "total": rep["total"], "valid": rep["valid"]})
            await self.pace(1.0)
            if verdict.get("verdict") == "ACCEPT":
                self.planner.think(f"Critic accepted plan v{rnd}.", "done")
                break
            if rnd == 1 and tech == "io":
                self.log["draft_rejected"] = "; ".join(verdict.get("issues", []))[:200]
            sugg = verdict.get("suggestions", [])
            swaps = {s_["category"]: s_["prefer"] for s_ in sugg if s_.get("prefer") and s_.get("category") in plan}
            if rep["valid"] and swaps:
                # revise the answer directly with the Critic's concrete, tool-verified suggestions
                revised = dict(plan)
                revised.update(swaps)
                if task.validate(revised)["valid"]:
                    self.planner.think("Plan is feasible; applying the Critic's concrete improvements: " + ", ".join(
                        f"{c_} -> {CATALOG[i]['name']}" for c_, i in swaps.items()), "revising")
                    self.log["adaptations"].append("Reflection revision: " + ", ".join(
                        f"{CATEGORY_LABELS[c_]} -> {CATALOG[i]['name']}" for c_, i in swaps.items()))
                    plan = revised
                    total = sum(task.cost(i) for i in plan.values())
                    self.emit("plan", {"version": f"{rnd}r", "technique": f"{tech} + reflection", "plan": self.plan_view(plan, task),
                                       "total": total, "budget": req.budget})
                    await self.pace(0.8)
                    verdict, rep = self.critic.review(task, plan)
                    self.emit("critique", {"round": f"{rnd}r", "verdict": verdict.get("verdict"), "issues": verdict.get("issues", []),
                                           "suggestions": verdict.get("suggestions", []), "total": rep["total"], "valid": rep["valid"]})
                    if verdict.get("verdict") == "ACCEPT" or rep["valid"]:
                        self.planner.think("Revised plan verified feasible - accepted" +
                                           ("" if verdict.get("verdict") == "ACCEPT" else " (remaining notes are minor)") + ".", "done")
                        break
                    continue
            # adaptation: change strategy in response to failure feedback
            new_tech = {"io": "tot", "cot": "tot", "fewshot_cot": "tot"}.get(tech, "react_reflection")
            self.planner.think(f"Feedback received ({len(sugg)} suggestions). Switching strategy "
                               f"{tech} -> {new_tech} and re-planning.", "adapting")
            self.log["adaptations"].append(f"Planner strategy {tech} -> {new_tech} after Critic feedback")
            tech = new_tech
            await self.pace(0.6)
        return plan, task

    def plan_view(self, plan, task):
        return [{"category": cat, "label": CATEGORY_LABELS[cat], "item": iid, "name": CATALOG[iid]["name"],
                 "shop": CATALOG[iid]["shop_name"], "floor": CATALOG[iid]["floor"], "cost": task.cost(iid)}
                for cat, iid in plan.items()]

    def committed(self, plan, purchased, req, exclude_cat):
        t = PlanningTask(req, self.world)
        return sum(t.cost(i) for cat, i in plan.items() if cat not in purchased and cat != exclude_cat)

    # ------------------------------------------------------------------ routing
    def make_route(self, plan, first, start="entrance"):
        shops = []
        for cat, iid in plan.items():
            s = CATALOG[iid]["shop"]
            if s not in shops:
                shops.append(s)
        if not shops:
            return {"stops": []}
        choice = self.navigator.plan_route(shops, parse_hhmm(MOVIE_TIME), first=first, start=start, browse_min=BROWSE_MIN)
        full = route_through(choice["stops"], self.world, start=start, avoid=self.navigator.avoid)
        self.emit("route", {"stops": [{"id": s, "name": SHOP_INDEX[s]["name"], "floor": SHOP_INDEX[s]["floor"]}
                                      for s in choice["stops"]],
                            "waypoints": [wp for leg in full["legs"] for wp in leg["waypoints"]],
                            "minutes": choice["minutes"], "name": choice["name"], "uses": choice["uses"]})
        self.ctx.bb.write("route", choice["stops"], "navigator")
        self.current_route = choice
        return choice

    # ------------------------------------------------------------------ time & events
    def advance(self, minutes, plan, purchased):
        changes, left = [], minutes
        while left > 0:
            step = min(5.0, left)
            changes += self.world.tick(step)
            left -= step
            self.fire_events(plan, purchased)
        self.emit("world", self.world.snapshot())
        return changes

    def fire_events(self, plan, purchased):
        due = [e for t, e in self.scenario if t <= self.world.clock]
        self.scenario = [(t, e) for t, e in self.scenario if t > self.world.clock]
        due += self.injected
        self.injected = []
        for ev in due:
            if ev.get("item") == "@next_planned":     # the next un-bought (non per-person) item sells out
                pending = [plan[c] for c in plan if c not in purchased and not CATALOG[plan[c]]["per_person"]]
                if not pending:
                    continue
                ev["item"] = pending[0]
            if ev.get("escalator") == "@on_route":    # the outage hits an escalator the family still needs
                uses = [u for u in (self.current_route or {}).get("uses", []) if u in ("E1", "E2")]
                ev["escalator"] = uses[0] if uses else "E2"
            text = self.world.apply_event(ev)
            self.world.history[-1]["text"] = text
            self.emit("event", {"text": text, "event": ev, "time": self.world.now()})

    async def wait_for_show(self):
        show = parse_hhmm(MOVIE_TIME)
        if self.world.clock < show - 10:
            self.say("Concierge", f"We're early for the {MOVIE_TIME} show - relax at The Boulevard until then.")
            self.advance(show - 10 - self.world.clock, {}, {})
            await self.pace(1.0)

    # ------------------------------------------------------------------ adaptation
    async def observe_and_adapt(self, req, plan, purchased, spent, route, current, changes):
        c, w = self.ctx, self.world
        alerts = self.ops.observe(changes)
        for s in self.stores.values():
            s.observe()
        self.scout.scan([k for k in req.needs if k not in purchased], req.party_size)
        if not alerts and not any(a.inbox for a in (self.planner, self.navigator, self.concierge)):
            return plan, route
        await self.pace(0.8)
        replan_route, outage = False, False
        # Navigator: outages
        for m in self.navigator.drain():
            fact = m.content.get("fact", {}) if m.topic == "alert" else {}
            if fact.get("type") == "load_shedding":
                esc = fact.get("escalator", "E2")
                self.log["escalator_failures"].append(esc)
                self.navigator.remember("outage", f"{esc} stopped at {w.now()}")
                if esc in route.get("uses", []):
                    self.navigator.think(f"Escalator {esc} is on our route and is down - re-planning the remaining route "
                                         f"(other escalator / glass lift).", "adapting")
                    replan_route = outage = True
                else:
                    self.navigator.think(f"Escalator {esc} is down but our remaining route does not use it - no change.",
                                         "observing")
        # Planner: promotions -> re-plan remaining categories with the savings
        promos = [m for m in self.planner.drain() if m.topic == "promotion"]
        for m in promos:
            shop = m.content["shop"]
            cats = {CATALOG[i]["category"] for i in CATALOG if CATALOG[i]["shop"] == shop}
            open_cats = [cat for cat in req.needs if cat not in purchased and cat in cats]
            if not open_cats:
                continue
            self.log["sales"].append(shop)
            self.planner.remember("promotion", f"{SHOP_INDEX[shop]['name']} {m.content['pct']}% off")
            plan = await self.replan_remaining(req, plan, purchased, spent,
                                               f"{SHOP_INDEX[shop]['name']} flash sale ({m.content['pct']}% off)",
                                               only=open_cats)
            replan_route = True
        # Concierge: crowds at the food court while dinner is pending
        for m in self.concierge.drain():
            if m.topic == "alert" and "food court" in m.content.get("text", "").lower() and "dinner" not in purchased \
                    and "dinner" in plan:
                cur = plan["dinner"]
                q = w.queue_minutes(CATALOG[cur]["shop"])
                self.concierge.remember("crowd", f"Food court surge, {CATALOG[cur]['shop_name']} queue ~{q:.0f} min")
                self.concierge.think(f"Short-term memory: family said 'rush pasand nahi'. {CATALOG[cur]['shop_name']} queue "
                                     f"~{q:.0f} min -> ask Planner to re-pick dinner avoiding crowds.", "adapting")
                self.log["crowd_dinner"] = True
                req.avoid_crowds = True
                c.bus.send("concierge", "planner", "replan_dinner", {"avoid_crowds": True}, "Re-pick dinner: avoid crowds")
                self.planner.drain()
                plan = await self.replan_remaining(req, plan, purchased, spent, "food-court crowd surge", only=["dinner"])
                replan_route = True
        if replan_route:
            self.log["replans"] += 1
            remaining_plan = {k: v for k, v in plan.items() if k not in purchased}
            old_stops = [st for st in route.get("stops", []) if st in {CATALOG[i]["shop"] for i in remaining_plan.values()}]
            old = None
            if outage and old_stops:          # same remaining stops, estimated as if the escalator still worked
                ghost = w.clone()
                ghost.escalators = {"E1": True, "E2": True}
                ghost.lift_queue_min = 0
                old = round(route_through(old_stops, ghost, start=current)["total_minutes"] + BROWSE_MIN * len(old_stops), 1)
            route = self.make_route(remaining_plan, None, start=current)
            self.emit("adapt", {"what": "route", "outage": outage, "before_min": old if outage else None,
                                "after_min": route.get("minutes"), "time": w.now()})
        return plan, route

    async def replan_remaining(self, req, plan, purchased, spent, reason, only=None):
        remaining = [cat for cat in req.needs if cat not in purchased and (only is None or cat in only)]
        fixed = sum(PlanningTask(req, self.world).cost(plan[cat]) for cat in req.needs
                    if cat not in purchased and cat not in remaining and cat in plan)
        sub = ShoppingRequest(needs=remaining, budget=req.budget - spent - fixed, party_size=req.party_size,
                              like_tags=req.like_tags, avoid_tags=req.avoid_tags, fav_brands=req.fav_brands,
                              avoid_crowds=req.avoid_crowds)
        self.planner.think(f"Adapting to {reason}: re-planning {', '.join(remaining)} with Rs {sub.budget:,} left.", "adapting")
        res, task = self.planner.plan(sub, "tot", f"Re-plan: {reason}")
        new = dict(plan)
        diff = []
        for cat in remaining:
            if cat in res.plan and res.plan[cat] != plan.get(cat):
                diff.append(f"{CATEGORY_LABELS[cat]}: {CATALOG[plan[cat]]['name'] if cat in plan else '-'} -> "
                            f"{CATALOG[res.plan[cat]]['name']}")
                new[cat] = res.plan[cat]
        if diff:
            self.log["adaptations"].append(f"{reason}: " + "; ".join(diff))
            self.say("Planner", f"Update ({reason}): " + "; ".join(diff))
        else:
            self.planner.think(f"Re-plan for {reason} kept the current choices (still best).", "adapting")
        full = PlanningTask(req, self.world)
        self.emit("plan", {"version": "adapted", "technique": "tot", "reason": reason,
                           "plan": self.plan_view({k: v for k, v in new.items()}, full),
                           "total": sum(full.cost(i) for k, i in new.items() if k not in purchased) + spent,
                           "budget": req.budget})
        self.ctx.bb.write("plan", new, "planner")
        await self.pace(0.8)
        return new

    async def handle_feedback(self, fb, req, plan, purchased, spent, cat):
        self.say("Family", fb)
        self.log["feedback"].append("prefers pastel, embroidered outfits; dislikes bright colours")
        for t in ("pastel", "embroidered"):
            if t not in req.like_tags:
                req.like_tags.append(t)
        self.concierge.remember("feedback", "Family prefers pastel/embroidered (not bright)")
        self.ctx.bus.send("concierge", "planner", "feedback", {"like_tags": req.like_tags},
                          "Family feedback: pastel & embroidered please")
        await self.pace(0.8)
        return await self.replan_remaining(req, plan, purchased, spent, "family feedback", only=[cat, "gift"])

    def remember_purchase(self, cat, iid, paid, spent, req):
        self.ctx.bus.request("concierge", "treasurer", "record_purchase", {"category": cat, "item": iid, "paid": paid},
                             f"Record Rs {paid:,} ({CATEGORY_LABELS[cat]})")
        self.say("Store", f"{CATALOG[iid]['shop_name']}: {CATALOG[iid]['name']} - Rs {paid:,} (total Rs {spent:,})")
        self.concierge.remember("purchase", f"{CATEGORY_LABELS[cat]}: {CATALOG[iid]['name']} Rs {paid:,}")
        self.emit("purchase", {"category": cat, "item": iid, "name": CATALOG[iid]["name"], "shop": CATALOG[iid]["shop"],
                               "paid": paid, "spent": spent, "budget": req.budget, "time": self.world.now()})
