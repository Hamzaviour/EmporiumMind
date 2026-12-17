"""Offline simulated LLM.

Why: the project must run in a classroom with no API key / no internet, and evaluation must
be reproducible.  The OfflineProvider receives exactly the same prompt as Gemini *plus* the
structured payload the prompt was rendered from, and emulates an LLM's behaviour with a
seeded stochastic "cognition model".

Error model (documented in the report) - typical LLM failure modes whose probability falls as
the reasoning procedure gets more explicit:

    failure mode                         IO     CoT    Few-shot CoT   ToT-expand  ReAct
    forget per-person x party size      0.40   0.22   0.04           0.10        0 (tool)
    ignore CLOSED / OUT OF STOCK flag   0.40   0.08   0.04           0.06        0.04 (misread)
    arithmetic slip in the total        0.30   0.08   0.04           0.05        0 (tool)
    preference-judgement noise (sigma)  3.5    1.5    1.0            1.0         1.2
    skip final budget check             0.50   0.10   0.05           -           0 (tool)

Temperature scales the judgement noise, so repeated stochastic runs differ - exactly what
self-consistency and the consistency metric need.  Nothing in here looks at the ground-truth
optimum; plans emerge from the simulated reasoning procedure.
"""

from __future__ import annotations

import json
import random
import re

from .base import LLMResponse, estimate_tokens

PROFILES = {
    "io":        {"forget_pp": 0.40, "ignore_avail": 0.40, "slip": 0.30, "sigma": 3.5, "skip_check": 0.50},
    "cot":       {"forget_pp": 0.22, "ignore_avail": 0.08, "slip": 0.08, "sigma": 1.5, "skip_check": 0.10},
    "fewshot_cot": {"forget_pp": 0.04, "ignore_avail": 0.04, "slip": 0.04, "sigma": 1.0, "skip_check": 0.05},
    "tot":       {"forget_pp": 0.10, "ignore_avail": 0.06, "slip": 0.05, "sigma": 1.0, "skip_check": 0.0},
}

TYPICAL_SHARE = {"women_outfit": 0.30, "men_kurta": 0.20, "shoes": 0.22, "gift": 0.16, "kids_toy": 0.12,
                 "dinner": 0.16, "dessert": 0.06, "movie": 0.12}

STRATEGIES = [
    {"name": "Balanced", "description": "Spread budget according to typical category shares.", "tilt": None},
    {"name": "Wow-the-family", "description": "Put most money on the clothing the family will wear on Eid day.",
     "tilt": ["women_outfit", "men_kurta"]},
    {"name": "Smart saver", "description": "Grab sale items and value picks; keep a cushion.", "tilt": "save"},
    {"name": "Preference first", "description": "Prioritise liked tags and favourite brands everywhere.", "tilt": "prefs"},
]


class OfflineProvider:
    name = "offline-sim"

    def generate(self, task: str, prompt: str, payload: dict, temperature: float, seed: int) -> LLMResponse:
        rng = random.Random(seed)
        fn = getattr(self, f"_{task}", None)
        data = fn(payload, rng, temperature) if fn else {"text": "ok"}
        text = json.dumps(data, ensure_ascii=False)
        pt, ct = estimate_tokens(prompt), estimate_tokens(text)
        # simulated latency of a flash-class model: fixed overhead + decode time
        latency = 0.35 + 0.0004 * pt + 0.012 * ct + rng.uniform(0, 0.15)
        return LLMResponse(data=data, text=text, prompt_tokens=pt, completion_tokens=ct,
                           latency_s=round(latency, 3), provider=self.name)

    # ================================================================== intent parsing
    BASE_LEXICON = {
        "dress": "women_outfit", "suit": "women_outfit", "outfit": "women_outfit", "lawn": "women_outfit",
        "kurta": "men_kurta", "shalwar": "men_kurta", "kameez": "men_kurta",
        "shoes": "shoes", "sneakers": "shoes", "sandals": "shoes", "footwear": "shoes",
        "gift": "gift", "present": "gift",
        "toy": "kids_toy", "toys": "kids_toy", "kids": "kids_toy",
        "dinner": "dinner", "food": "dinner", "eat": "dinner", "lunch": "dinner",
        "dessert": "dessert", "coffee": "dessert", "icecream": "dessert", "gelato": "dessert",
        "movie": "movie", "cinema": "movie", "film": "movie",
    }
    STOP = {"i", "a", "the", "and", "for", "my", "to", "we", "of", "is", "are", "me", "with", "please", "need",
            "want", "rs", "budget", "ke", "liye", "aur", "hai", "hain", "ka", "ki", "bhi", "mein", "se", "tak",
            "hum", "mujhe", "chahiye", "phir", "ek", "do", "some", "also", "then", "our", "on", "in", "under"}
    COLOURS = {"blue", "red", "black", "white", "green", "pastel", "brown"}

    @staticmethod
    def _tokens(s: str):
        s = s.lower().replace("ice cream", "icecream")
        return re.findall(r"[a-z]+|\d+", s)

    def _learn_from_examples(self, examples):
        """Cross-situational learning: a new word maps to category c if c is the only
        label category shared by every example containing the word that is not already
        explained by a known word.  A word seen only once is learned only if it is the sole
        remaining candidate in its example (avoids spurious maps such as 'eid' -> dinner).
        Also learns number multipliers ('hazar'), people words ('log') and negation words."""
        lex, multipliers, people_words, avoid_words = {}, {}, set(), set()
        for _ in range(4):  # iterate: learning one word can disambiguate another
            known = {**self.BASE_LEXICON, **lex}
            occ: dict[str, list[set]] = {}
            per_example = []
            for ex in examples:
                toks = self._tokens(ex["utterance"])
                covered = {known[t] for t in toks if t in known}
                residual = set(ex["label"]["needs"]) - covered
                unexplained = [t for t in set(toks)
                               if not (t in known or t in self.STOP or t.isdigit() or len(t) < 3)]
                for t in unexplained:
                    occ.setdefault(t, []).append(residual)
                per_example.append((residual, unexplained))
            inter = {t: set.intersection(*sets) for t, sets in occ.items()}
            for residual, unexplained in per_example:
                for cat in residual:
                    cands = [t for t in unexplained if inter[t] == {cat}]
                    multi = [t for t in cands if len(occ[t]) >= 2]
                    if multi:
                        for t in multi:
                            lex[t] = cat
                    elif len(cands) == 1:
                        lex[cands[0]] = cat
        for ex in examples:
            toks = self._tokens(ex["utterance"])
            lab = ex["label"]
            for i, t in enumerate(toks):
                if t.isdigit() and i + 1 < len(toks):
                    n, nxt = int(t), toks[i + 1]
                    if lab.get("budget") and n * 1000 == lab["budget"]:
                        multipliers[nxt] = 1000
                    if lab.get("party_size") and n == lab["party_size"] and nxt not in ("k",):
                        people_words.add(nxt)
            for c in lab.get("avoid_tags", []):
                for i, t in enumerate(toks):
                    if t == c and i + 1 < len(toks) and toks[i + 1] not in self.COLOURS:
                        avoid_words.add(toks[i + 1])
        return lex, multipliers, people_words, avoid_words

    def _intent_parse(self, p, rng, temperature):
        examples = p.get("examples") or []
        lex = dict(self.BASE_LEXICON)
        mult = {"k": 1000, "thousand": 1000}
        people = {"people", "persons", "members", "adults"}
        avoid_after = set()
        learned = {}
        if examples:
            l2, m2, p2, a2 = self._learn_from_examples(examples)
            learned = l2
            lex.update(l2)
            mult.update(m2)
            people |= p2
            avoid_after |= a2
        toks = self._tokens(p["utterance"])
        needs = []
        for t in toks:
            c = lex.get(t)
            if c and c not in needs:
                needs.append(c)
        budget, party = None, 1
        for i, t in enumerate(toks):
            if t.isdigit():
                n = int(t)
                nxt = toks[i + 1] if i + 1 < len(toks) else ""
                if nxt in mult:
                    budget = n * mult[nxt]
                elif n >= 1000:
                    budget = n
                elif nxt in people:
                    party = n
                elif i > 0 and toks[i - 1] == "of" and n < 20:
                    party = n
        avoid = []
        for i, t in enumerate(toks):
            if t in self.COLOURS:
                prev = toks[i - 1] if i > 0 else ""
                nxt = toks[i + 1] if i + 1 < len(toks) else ""
                if prev in ("no", "not", "avoid", "without") or nxt in avoid_after:
                    avoid.append(t)
        likes = [t for t in toks if t in ("pastel", "embroidered", "traditional", "sporty", "desi", "luxury")
                 and t not in avoid]
        # stochastic slip: occasionally drop a detected need (higher at high temperature)
        if needs and rng.random() < 0.04 * (0.5 + temperature):
            needs.pop(rng.randrange(len(needs)))
        return {"needs": needs, "budget": budget, "party_size": party, "avoid_tags": avoid,
                "like_tags": sorted(set(likes)), "learned_words": learned}

    # ================================================================== planning helpers
    @staticmethod
    def _perceived_cost(c, party, forget_pp):
        return c["price"] * (1 if (forget_pp or not c["per_person"]) else party)

    def _choose(self, p, rng, cat, allowance, prof, temperature, forget_pp, exclude=()):
        util = p["utility_of"]
        party = p["request"]["party_size"]
        sigma = prof["sigma"] * (0.5 + temperature)
        best, best_u, cheapest = None, -1e9, None
        for c in p["candidates"][cat]:
            if c["id"] in exclude:
                continue
            avail = c["shop_open"] and c["in_stock"]
            if not avail and rng.random() >= prof["ignore_avail"]:
                continue
            cost = self._perceived_cost(c, party, forget_pp)
            if cheapest is None or cost < cheapest[1]:
                cheapest = (c, cost)
            if cost > allowance:
                continue
            u = util[c["id"]] + rng.gauss(0, sigma)
            if u > best_u:
                best, best_u = (c, cost), u
        return best or cheapest

    def _true_cost(self, p, iid):
        for cat, cs in p["candidates"].items():
            for c in cs:
                if c["id"] == iid:
                    return c["price"] * (p["request"]["party_size"] if c["per_person"] else 1), c
        return 0, None

    def _plan_procedure(self, p, rng, temperature, prof_name, weights=None, steps=None):
        """Core simulated reasoning used by IO / CoT / ToT expansion."""
        prof = PROFILES[prof_name]
        req = p["request"]
        needs, budget, party = req["needs"], req["budget"], req["party_size"]
        forget_pp = rng.random() < prof["forget_pp"]
        steps = steps if steps is not None else []
        w = weights or {c: TYPICAL_SHARE.get(c, 0.15) for c in needs}
        tot_w = sum(w[c] for c in needs)
        steps.append(f"Needs: {', '.join(needs)}; budget Rs {budget:,}; party of {party}.")
        # reserve per-person categories first (that's what good CoT does)
        order = sorted(needs, key=lambda c: 0 if c in ("dinner", "dessert", "movie") else 1)
        plan, perceived = {}, {}
        remaining = budget
        for i, cat in enumerate(order):
            rest_w = sum(w[c] for c in order[i:])
            allowance = remaining * (w[cat] / rest_w) * (1.15 if prof_name != "io" else 1.6)
            ch = self._choose(p, rng, cat, allowance, prof, temperature, forget_pp)
            if not ch:
                continue
            c, cost = ch
            plan[cat], perceived[cat] = c["id"], cost
            remaining -= cost
            pp = f" x {party} people" if (c["per_person"] and not forget_pp) else (" (per person price)" if c["per_person"] else "")
            steps.append(f"{cat}: pick {c['name']} @ Rs {c['price']:,}{pp} -> Rs {cost:,}; remaining Rs {remaining:,}.")
        claimed = sum(perceived.values())
        if rng.random() < prof["slip"]:
            claimed = int(claimed * rng.uniform(0.85, 0.95))
            steps.append(f"Total (mental arithmetic) ~ Rs {claimed:,}.")
        else:
            steps.append(f"Total = Rs {claimed:,}.")
        # budget repair loop (perceived)
        if rng.random() >= prof["skip_check"]:
            guard = 0
            while claimed > budget and guard < 6:
                guard += 1
                cat = max(perceived, key=lambda k: perceived[k])
                ch = self._choose(p, rng, cat, perceived[cat] - (claimed - budget), prof, temperature * 0.5,
                                  forget_pp, exclude={plan[cat]})
                if not ch or ch[1] >= perceived[cat]:
                    break
                steps.append(f"Over budget by Rs {claimed - budget:,}: downgrade {cat} to {ch[0]['name']} (Rs {ch[1]:,}).")
                claimed += ch[1] - perceived[cat]
                plan[cat], perceived[cat] = ch[0]["id"], ch[1]
            if claimed <= budget:
                steps.append(f"Check: Rs {claimed:,} <= Rs {budget:,} budget. OK.")
        return plan, claimed, steps, forget_pp

    # ================================================================== techniques
    def _plan_io(self, p, rng, temperature):
        plan, claimed, _, _ = self._plan_procedure(p, rng, temperature, "io", steps=[])
        return {"plan": plan, "claimed_total": claimed}

    def _plan_cot(self, p, rng, temperature):
        prof = "fewshot_cot" if p.get("few_shot") else "cot"
        plan, claimed, steps, _ = self._plan_procedure(p, rng, temperature, prof)
        return {"steps": steps, "plan": plan, "claimed_total": claimed}

    def _tot_propose(self, p, rng, temperature):
        needs = p["request"]["needs"]
        out = []
        for s in STRATEGIES:
            w = {c: TYPICAL_SHARE.get(c, 0.15) for c in needs}
            if isinstance(s["tilt"], list):
                for c in s["tilt"]:
                    if c in w:
                        w[c] *= 1.8
            elif s["tilt"] == "save":
                w = {c: v * (0.8 if c not in ("dinner", "movie") else 1.0) for c, v in w.items()}
            elif s["tilt"] == "prefs":
                w = {c: v * 1.1 for c, v in w.items()}
            out.append({"name": s["name"], "description": s["description"],
                        "weights": {c: round(v, 3) for c, v in w.items()}})
        return {"strategies": out}

    def _tot_expand(self, p, rng, temperature):
        st = p["strategy"]
        steps = [f"Strategy '{st['name']}': {st['description']}"]
        plan, claimed, steps, _ = self._plan_procedure(p, rng, temperature, "tot", weights=st["weights"], steps=steps)
        return {"plan": plan, "claimed_total": claimed, "steps": steps}

    def _tot_evaluate(self, p, rng, temperature):
        plan, req = p["plan"], p["request"]
        total, issues, util = 0, [], 0.0
        for cat in req["needs"]:
            iid = plan.get(cat)
            if not iid:
                issues.append(f"missing {cat}")
                continue
            cost, c = self._true_cost(p, iid)
            total += cost
            util += p["utility_of"].get(iid, 0) + rng.gauss(0, 0.6)
            if c and not (c["shop_open"] and c["in_stock"]) and rng.random() < 0.92:
                issues.append(f"{c['name']} unavailable")
        within = total <= req["budget"]
        score = util / max(1, len(req["needs"])) + 0.4 * max(0, req["budget"] - total) / 1000 / max(1, len(req["needs"]))
        if not within:
            issues.append(f"over budget by Rs {total - req['budget']:,}")
        if issues:
            score -= 4 * len(issues)
        return {"value": round(max(0.0, min(10.0, score)), 2), "estimated_total": total,
                "within_budget": within, "issues": issues}

    def _tot_refine(self, p, rng, temperature):
        """Propose single-category swaps that might improve the plan."""
        plan, req = p["plan"], p["request"]
        total = sum(self._true_cost(p, i)[0] for i in plan.values())
        leftover = req["budget"] - total
        props = []
        for cat in req["needs"]:
            cur = plan.get(cat)
            cur_cost = self._true_cost(p, cur)[0] if cur else 0
            for c in p["candidates"][cat]:
                if c["id"] == cur or not (c["shop_open"] and c["in_stock"]):
                    continue
                cost = self._true_cost(p, c["id"])[0]
                gain = p["utility_of"][c["id"]] - (p["utility_of"].get(cur, 0) if cur else 0) + rng.gauss(0, 0.5)
                if cost - cur_cost <= leftover and gain > 0.3:
                    props.append({"category": cat, "item_id": c["id"], "reason": f"+{gain:.1f} satisfaction for Rs {cost - cur_cost:+,}"})
        props.sort(key=lambda x: -float(x["reason"].split()[0]))
        return {"proposals": props[:3]}

    # ------------------------------------------------------------------ ReAct policy
    def _react_step(self, p, rng, temperature):
        req = p["request"]
        needs, budget = req["needs"], req["budget"]
        hist = p.get("history", [])
        wp = dict(hist[-1]["working_plan"]) if hist else dict(p.get("start_plan") or {})
        todo_feedback = list(p.get("pending_feedback") or [])
        last = hist[-1] if hist else None
        prof = {"ignore_avail": 0.04, "sigma": 1.2}
        excluded = {h["action_input"].get("item_id") for h in hist
                    if h["action"] == "check_item" and not h["observation"].get("available", True)}
        excluded |= set(p.get("avoid_items") or [])

        def out(thought, action, ai):
            return {"thought": thought, "action": action, "action_input": ai, "working_plan": wp}

        if last and last["action"] == "search_catalog":
            cat = last["action_input"]["category"]
            results = [r for r in last["observation"].get("results", []) if r["id"] not in excluded]
            committed = sum(self._true_cost(p, i)[0] for c, i in wp.items() if c != cat)
            open_cats = [c for c in needs if c not in wp or c == cat]
            share = TYPICAL_SHARE.get(cat, 0.15) / sum(TYPICAL_SHARE.get(c, 0.15) for c in open_cats)
            allowance = last["action_input"].get("max_price") or (budget - committed) * share * 1.2
            best, bu = None, -1e9
            prefer = last["action_input"].get("prefer")
            for r in results:
                if r["id"] == prefer and r["available"] and r["cost_for_party"] <= allowance:
                    best, bu = r, 1e9
                    break
                if not r["available"] and rng.random() >= prof["ignore_avail"]:
                    continue
                if r["cost_for_party"] > allowance:
                    continue
                u = p["utility_of"][r["id"]] + rng.gauss(0, prof["sigma"] * (0.5 + temperature))
                if u > bu:
                    best, bu = r, u
            if best is None and results:
                avail = [r for r in results if r["available"]] or results
                best = min(avail, key=lambda r: r["cost_for_party"])
            if best is None:
                return out(f"No acceptable {cat} found; I will finish with what I have.", "finish", {"plan": wp})
            wp[cat] = best["id"]
            if rng.random() < 0.8:
                return out(f"{best['name']} (Rs {best['cost_for_party']:,}) fits my {cat} allowance of Rs {int(allowance):,}. "
                           f"Let me verify it is really available.", "check_item", {"item_id": best["id"]})
        if last and last["action"] == "check_item" and not last["observation"].get("available", True):
            cat = last["observation"]["category"]
            wp.pop(cat, None)
            return out(f"{last['observation']['name']} is not available ({last['observation'].get('reason')}). "
                       f"Search {cat} again.", "search_catalog", {"category": cat})
        # apply reflection feedback first
        done_fb = {h["action_input"].get("fb_idx") for h in hist if h["action"] == "search_catalog"}
        for i, fb in enumerate(todo_feedback):
            if i in done_fb:
                continue
            cat = fb["category"]
            cur_cost = self._true_cost(p, wp[cat])[0] if wp.get(cat) else 0
            committed = sum(self._true_cost(p, x)[0] for c, x in wp.items() if c != cat)
            if fb["action"] == "downgrade":
                mp = max(0, budget - committed)
                return out(f"Critic says {cat} is too expensive ({fb['reason']}). Search cheaper {cat} under Rs {mp:,}.",
                           "search_catalog", {"category": cat, "max_price": mp, "fb_idx": i})
            if fb["action"] == "upgrade":
                mp = budget - committed
                return out(f"Critic suggests upgrading {cat} ({fb['reason']}). Search {cat} up to Rs {mp:,}.",
                           "search_catalog", {"category": cat, "max_price": mp, "fb_idx": i, "prefer": fb.get("prefer")})
            if fb["action"] == "replace":
                wp.pop(cat, None)
                return out(f"Critic flagged {cat}: {fb['reason']}. Replace it.", "search_catalog",
                           {"category": cat, "fb_idx": i, "prefer": fb.get("prefer"), "max_price": max(0, budget - committed)})
        for cat in needs:
            if cat not in wp:
                return out(f"I still need {cat}. Search the catalogue.", "search_catalog", {"category": cat})
        last_calc = next((h for h in reversed(hist) if h["action"] == "calculate_total"), None)
        if last_calc is None or last_calc["action_input"]["plan"] != wp:
            return out("All categories chosen. Compute exact total for the party.", "calculate_total", {"plan": dict(wp)})
        total = last_calc["observation"]["total"]
        if total > budget:
            over = total - budget
            costs = {c: self._true_cost(p, i)[0] for c, i in wp.items()}
            cat = max(costs, key=costs.get)
            return out(f"Over budget by Rs {over:,}. Downgrade the most expensive line ({cat}).", "search_catalog",
                       {"category": cat, "max_price": costs[cat] - over})
        return out(f"Total Rs {total:,} is within Rs {budget:,}. Plan complete.", "finish", {"plan": dict(wp)})

    # ------------------------------------------------------------------ Critic (reflection)
    def _critique(self, p, rng, temperature):
        req, plan, report = p["request"], p["plan"], p["tool_report"]
        issues, sugg = [], []
        for it in report["issues"]:
            issues.append(it["msg"])
            if it["kind"] == "over_budget":
                costs = {c: self._true_cost(p, i)[0] for c, i in plan.items()}
                cat = max(costs, key=costs.get)
                sugg.append({"category": cat, "action": "downgrade", "reason": it["msg"]})
            elif it["kind"] in ("shop_closed", "out_of_stock", "invalid_item", "missing", "preference"):
                sugg.append({"category": it["category"], "action": "replace", "reason": it["msg"]})
        if report["valid"]:
            # line-item review: is any choice dominated (a better AND cheaper option exists) or
            # could unused money buy a clearly better item?  Judgement carries LLM noise.
            leftover, reviews = report["leftover"], []
            for cat in req["needs"]:
                cur = plan.get(cat)
                cur_cost = self._true_cost(p, cur)[0]
                best = None
                for c in p["candidates"][cat]:
                    if c["id"] == cur or not (c["shop_open"] and c["in_stock"]):
                        continue
                    extra = self._true_cost(p, c["id"])[0] - cur_cost
                    gain = p["utility_of"][c["id"]] - p["utility_of"][cur] + rng.gauss(0, 0.5)
                    if extra <= 0 and gain > 0.5:
                        kind = "replace"
                    elif 0 < extra <= leftover and gain > 1.0:
                        kind = "upgrade"
                    else:
                        continue
                    if best is None or gain > best["gain"]:
                        best = {"category": cat, "action": kind, "prefer": c["id"], "gain": gain, "extra": max(0, extra),
                                "name": c["name"]}
                if best:
                    reviews.append(best)
            reviews.sort(key=lambda r: -r["gain"])
            spend = 0
            for r in reviews[:2]:
                if spend + r["extra"] > leftover:
                    continue
                spend += r["extra"]
                why = ("better fit and not more expensive" if r["action"] == "replace"
                       else f"Rs {leftover:,} unused; {r['name']} fits the budget")
                issues.append(f"{r['category']}: {r['name']} would suit the shopper better ({why}).")
                sugg.append({"category": r["category"], "action": r["action"], "prefer": r["prefer"],
                             "reason": why})
        verdict = "ACCEPT" if not sugg else "REVISE"
        return {"verdict": verdict, "issues": issues, "suggestions": sugg,
                "summary": "Plan is feasible and makes good use of the budget." if verdict == "ACCEPT"
                else f"{len(sugg)} improvement(s) required."}

    # ------------------------------------------------------------------ Navigator / Ops / Concierge
    def _route_propose(self, p, rng, temperature):
        return {"orderings": p["heuristic_orderings"],
                "thought": "Consider floor-by-floor, nearest-neighbour, crowd-avoiding and deadline-aware orders."}

    def _route_evaluate(self, p, rng, temperature):
        ev = []
        for o in p["evaluated"]:
            score = 10 - o["minutes"] / 4 - 3 * o["crowd_exposure"] - (6 if not o["meets_deadline"] else 0)
            ev.append({"name": o["name"], "value": round(score + rng.gauss(0, 0.2), 2)})
        best = max(ev, key=lambda e: e["value"])
        return {"scores": ev, "choice": best["name"],
                "justification": f"'{best['name']}' gives the best time/crowd trade-off and meets the movie deadline."}

    def _ops_assess(self, p, rng, temperature):
        alerts = []
        for ch in p["changes"]:
            sev = "high" if ch["type"] in ("load_shedding", "shop_closure") else "medium"
            alerts.append({"severity": sev, "text": ch["text"]})
        for zone, lvl in p["crowd"].items():
            if lvl > 0.85 and zone in ("food_court", "F3"):
                alerts.append({"severity": "medium", "text": f"Heavy crowd at {zone} ({lvl:.2f})."})
        return {"alerts": alerts}

    def _concierge_reply(self, p, rng, temperature):
        return {"reply": p.get("draft", "Ji, I'm on it!")}
