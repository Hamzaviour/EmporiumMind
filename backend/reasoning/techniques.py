"""Seven reasoning techniques solving the same PlanningTask.

    io               - direct Input->Output prompt (baseline, zero-shot)
    cot              - zero-shot Chain of Thought
    fewshot_cot      - Chain of Thought with worked examples
    cot_sc           - CoT + Self-Consistency (k samples, majority vote)
    tot              - Tree of Thoughts (propose -> expand -> evaluate -> beam -> refine)
    react            - ReAct loop (Thought -> Action(tool) -> Observation) with termination rule
    react_reflection - ReAct + Critic reflection rounds (evaluate -> feedback -> revise)

Every runner returns a ReasoningResult with the plan, a human-readable trace and cost metrics.
"""

from __future__ import annotations

import time
from collections import Counter
from dataclasses import dataclass, field

from ..mall.data import CATALOG
from . import prompts as P
from .task import PlanningTask

TECHNIQUES = ["io", "cot", "fewshot_cot", "cot_sc", "tot", "react", "react_reflection"]
TECHNIQUE_LABELS = {
    "io": "Input-Output (zero-shot)", "cot": "Chain of Thought", "fewshot_cot": "Few-Shot CoT",
    "cot_sc": "CoT + Self-Consistency", "tot": "Tree of Thought", "react": "ReAct",
    "react_reflection": "ReAct + Reflection",
}


@dataclass
class ReasoningResult:
    technique: str
    plan: dict
    claimed_total: int | None = None
    trace: list = field(default_factory=list)
    llm_calls: int = 0
    tool_calls: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    model_latency_s: float = 0.0
    wall_time_s: float = 0.0
    steps: int = 0
    extra: dict = field(default_factory=dict)

    @property
    def tokens(self):
        return self.prompt_tokens + self.completion_tokens

    def to_dict(self):
        return {k: getattr(self, k) for k in ("technique", "plan", "claimed_total", "trace", "llm_calls", "tool_calls",
                                              "prompt_tokens", "completion_tokens", "model_latency_s", "wall_time_s",
                                              "steps", "extra")} | {"tokens": self.tokens}


def _clean_plan(plan, needs) -> dict:
    if not isinstance(plan, dict):
        return {}
    return {str(k): str(v) for k, v in plan.items() if k in needs and isinstance(v, str)}


class _Run:
    """Context helper that meters LLM usage for one technique run."""

    def __init__(self, technique, llm, task):
        self.r = ReasoningResult(technique=technique, plan={})
        self.llm, self.task = llm, task
        self.t0 = time.perf_counter()

    def call(self, name, prompt, payload, temperature, seed):
        resp = self.llm.call(name, prompt, payload, temperature, seed)
        self.r.llm_calls += 1
        self.r.prompt_tokens += resp.prompt_tokens
        self.r.completion_tokens += resp.completion_tokens
        self.r.model_latency_s += resp.latency_s
        return resp.data

    def log(self, kind, text, **kw):
        self.r.trace.append({"kind": kind, "text": text, **kw})

    def done(self, plan, claimed=None):
        self.r.plan = _clean_plan(plan, self.task.request.needs)
        self.r.claimed_total = claimed
        self.r.wall_time_s = time.perf_counter() - self.t0
        self.r.model_latency_s = round(self.r.model_latency_s, 3)
        if not self.r.steps:
            self.r.steps = self.r.llm_calls + self.r.tool_calls
        return self.r


# ============================================================================= IO / CoT
def run_io(llm, task: PlanningTask, seed=0, temperature=0.7):
    run = _Run("io", llm, task)
    d = run.call("plan_io", P.io_prompt(task), task.payload(), temperature, seed)
    run.log("answer", f"Direct answer: {d.get('plan')} (claimed Rs {d.get('claimed_total')})")
    run.r.steps = 1
    return run.done(d.get("plan"), d.get("claimed_total"))


def run_cot(llm, task, seed=0, temperature=0.7, few_shot=False):
    run = _Run("fewshot_cot" if few_shot else "cot", llm, task)
    payload = task.payload() | {"few_shot": few_shot}
    d = run.call("plan_cot", P.cot_prompt(task, few_shot), payload, temperature, seed)
    for i, s in enumerate(d.get("steps", []), 1):
        run.log("step", f"Step {i}: {s}")
    run.r.steps = len(d.get("steps", [])) or 1
    return run.done(d.get("plan"), d.get("claimed_total"))


def run_fewshot_cot(llm, task, seed=0, temperature=0.7):
    return run_cot(llm, task, seed, temperature, few_shot=True)


# ============================================================================= Self-consistency
def run_cot_sc(llm, task, seed=0, temperature=0.8, k=5):
    run = _Run("cot_sc", llm, task)
    samples = []
    payload = task.payload() | {"few_shot": False}
    prompt = P.cot_prompt(task, False)
    for i in range(k):
        d = run.call("plan_cot", prompt, payload, temperature, seed * 7919 + i * 104729 + 13)
        plan = _clean_plan(d.get("plan"), task.request.needs)
        samples.append((plan, d.get("claimed_total"), len(d.get("steps", []))))
        run.log("sample", f"Sample {i + 1}: {plan} (claimed Rs {d.get('claimed_total')})")
        run.r.steps += len(d.get("steps", [])) or 1
    # Aggregation.  A plan is a structured answer (one item per category), so exact-match votes over
    # whole plans rarely agree.  We therefore take a majority vote PER CATEGORY and return the
    # sample that agrees with the most slot-wise majorities (the "consensus medoid").  Returning a real
    # sample (not a Frankenstein of slots) keeps the budget arithmetic coherent.
    sig = lambda p: tuple(sorted(p.items()))
    slot_votes = {cat: Counter(p.get(cat) for p, _, _ in samples) for cat in task.request.needs}
    majority = {cat: v.most_common(1)[0][0] for cat, v in slot_votes.items()}

    def support(sample):
        p, claimed, _ = sample
        agree = sum(1 for cat in task.request.needs if p.get(cat) == majority[cat])
        self_check = 1 if (claimed is not None and claimed <= task.request.budget) else 0
        return (agree, self_check, sum(slot_votes[c][p.get(c)] for c in task.request.needs))

    winner = max(samples, key=support)
    plan, claimed = winner[0], winner[1]
    exact = Counter(sig(p) for p, _, _ in samples)
    run.log("vote", "Slot-wise majority: " + ", ".join(
        f"{cat}={majority[cat]} ({slot_votes[cat][majority[cat]]}/{k})" for cat in task.request.needs) +
        f" -> consensus sample {plan}",
        slot_votes={c: dict(v) for c, v in slot_votes.items()})
    agreement = sum(slot_votes[c][majority[c]] for c in task.request.needs) / (k * len(task.request.needs))
    run.r.extra = {"k": k, "slot_agreement": round(agreement, 3), "distinct_answers": len(exact)}
    return run.done(plan, claimed)


# ============================================================================= Tree of Thoughts
def run_tot(llm, task, seed=0, temperature=0.7, beam=2):
    run = _Run("tot", llm, task)
    base = task.payload()
    d = run.call("tot_propose", P.tot_propose_prompt(task), base, temperature, seed)
    strategies = d.get("strategies", [])[:4]
    run.log("propose", f"Generated {len(strategies)} strategy thoughts: " + ", ".join(s.get("name", "?") for s in strategies))
    nodes = []
    for j, st in enumerate(strategies):
        e = run.call("tot_expand", P.tot_expand_prompt(task, st), base | {"strategy": st}, temperature, seed * 31 + j)
        plan = _clean_plan(e.get("plan"), task.request.needs)
        v = run.call("tot_evaluate", P.tot_evaluate_prompt(task, plan), base | {"plan": plan}, 0.2, seed * 37 + j)
        nodes.append({"name": st.get("name"), "plan": plan, "value": float(v.get("value", 0)),
                      "issues": v.get("issues", []), "depth": 1})
        run.log("branch", f"Branch '{st.get('name')}': value {v.get('value')} issues {v.get('issues', [])}",
                plan=plan, value=v.get("value"))
    nodes.sort(key=lambda n: -n["value"])
    frontier = nodes[:beam]
    run.log("prune", f"Beam keeps: {[n['name'] for n in frontier]}; pruned {[n['name'] for n in nodes[beam:]]}")
    children = []
    for b, node in enumerate(frontier):
        rf = run.call("tot_refine", P.tot_refine_prompt(task, node["plan"]), base | {"plan": node["plan"]}, 0.5, seed * 41 + b)
        for q, prop in enumerate(rf.get("proposals", [])[:3]):
            if prop.get("category") not in task.request.needs or prop.get("item_id") not in CATALOG:
                continue
            child = dict(node["plan"])
            child[prop["category"]] = prop["item_id"]
            v = run.call("tot_evaluate", P.tot_evaluate_prompt(task, child), base | {"plan": child}, 0.2, seed * 43 + b * 7 + q)
            children.append({"name": f"{node['name']} > swap {prop['category']}", "plan": child,
                             "value": float(v.get("value", 0)), "issues": v.get("issues", []), "depth": 2})
            run.log("branch", f"  Child '{node['name']} > {prop['category']}->{prop['item_id']}': value {v.get('value')}",
                    plan=child, value=v.get("value"))
    all_nodes = frontier + children
    best = max(all_nodes, key=lambda n: n["value"])
    run.log("select", f"Selected '{best['name']}' (value {best['value']}) - highest evaluated value among "
                      f"{len(nodes) + len(children)} nodes.")
    run.r.steps = len(nodes) + len(children) + 1
    run.r.extra = {"nodes": len(nodes) + len(children), "tree": [{k: n[k] for k in ("name", "value", "depth")} for n in nodes + children]}
    return run.done(best["plan"])


# ============================================================================= ReAct
class ReactTools:
    """Real tools backed by the live MallWorld (the environment, not the LLM)."""

    def __init__(self, task: PlanningTask):
        self.task = task

    def search_catalog(self, category, max_price=None, **_):
        if category not in self.task.request.needs:
            return {"error": f"category {category} not requested"}
        res = []
        for c in self.task.candidates(category):
            if max_price is not None and c["cost_for_party"] > max_price:
                continue
            res.append({"id": c["id"], "name": c["name"], "shop": c["shop_name"], "price": c["price"],
                        "cost_for_party": c["cost_for_party"], "tags": c["tags"], "rating": c["quality"],
                        "available": c["shop_open"] and c["in_stock"]})
        return {"category": category, "results": res}

    def check_item(self, item_id, **_):
        if item_id not in CATALOG:
            return {"available": False, "reason": "unknown item", "category": None, "name": item_id}
        it = CATALOG[item_id]
        is_open = self.task.world.is_open(it["shop"])
        stock = self.task.world.in_stock(item_id)
        reason = None if (is_open and stock) else ("shop closed" if not is_open else "out of stock")
        return {"item_id": item_id, "name": it["name"], "category": it["category"], "available": is_open and stock,
                "reason": reason, "price": self.task.world.price(item_id), "cost_for_party": self.task.cost(item_id)}

    def calculate_total(self, plan, **_):
        plan = _clean_plan(plan, self.task.request.needs)
        total = sum(self.task.cost(i) for i in plan.values() if i in CATALOG)
        return {"total": total, "budget": self.task.request.budget, "leftover": self.task.request.budget - total,
                "within_budget": total <= self.task.request.budget}

    def execute(self, action, args):
        fn = getattr(self, action, None)
        if not fn or action.startswith("_") or action == "execute":
            return {"error": f"unknown action {action}"}
        try:
            return fn(**(args or {}))
        except TypeError as e:
            return {"error": str(e)}


def run_react(llm, task, seed=0, temperature=0.7, max_steps=16, start_plan=None, feedback=None,
              avoid_items=None, _run=None, label="react"):
    run = _run or _Run(label, llm, task)
    tools = ReactTools(task)
    history, plan, stop_reason = [], dict(start_plan or {}), "max_steps"
    base = task.payload() | {"start_plan": start_plan or {}, "pending_feedback": feedback or [],
                             "avoid_items": list(avoid_items or [])}
    for step in range(1, max_steps + 1):
        d = run.call("react_step", P.react_prompt(task, history, feedback, max_steps), base | {"history": history},
                     temperature, seed * 1009 + step + len(run.r.trace) * 17)
        action, ai = d.get("action", "finish"), d.get("action_input") or {}
        wp = _clean_plan(d.get("working_plan") or plan, task.request.needs)
        run.log("thought", d.get("thought", ""), step=step)
        if action == "finish":
            plan = _clean_plan(ai.get("plan") or wp, task.request.needs)
            run.log("action", f"finish {plan}", step=step)
            stop_reason = "finish"
            run.r.steps += 1
            break
        obs = tools.execute(action, ai)
        run.r.tool_calls += 1
        run.r.steps += 1
        run.log("action", f"{action} {ai}", step=step)
        run.log("observation", _short_obs(obs), step=step)
        history.append({"thought": d.get("thought", ""), "action": action, "action_input": ai,
                        "observation": obs, "working_plan": wp})
        plan = wp
        if len(history) >= 3 and all(h["action"] == action and h["action_input"] == ai for h in history[-3:]):
            stop_reason = "loop_detected"
            break
    run.r.extra.setdefault("react_runs", []).append({"stop_reason": stop_reason, "iterations": len(history) + 1})
    if _run:
        return plan
    return run.done(plan)


def _short_obs(obs):
    if "results" in obs:
        return f"{len(obs['results'])} items: " + "; ".join(
            f"{r['id']} Rs{r['cost_for_party']:,}{'' if r['available'] else ' (N/A)'}" for r in obs["results"][:6])
    return str(obs)[:220]


def run_react_reflection(llm, task, seed=0, temperature=0.7, max_rounds=2):
    run = _Run("react_reflection", llm, task)
    plan = run_react(llm, task, seed, temperature, _run=run)
    history = []
    for rnd in range(1, max_rounds + 1):
        rep = task.validate(plan)                                       # Critic's calculator/availability tools
        run.r.tool_calls += 1
        tool_report = {k: rep[k] for k in ("valid", "issues", "total", "leftover")}
        c = run.call("critique", P.critique_prompt(task, plan, tool_report), task.payload() | {
            "plan": plan, "tool_report": tool_report}, 0.2, seed * 53 + rnd)
        run.log("critique", f"Round {rnd} Critic verdict {c.get('verdict')}: {c.get('issues', [])}",
                suggestions=c.get("suggestions", []))
        history.append({"round": rnd, "verdict": c.get("verdict"), "issues": c.get("issues", []), "plan": dict(plan)})
        if c.get("verdict") == "ACCEPT" or not c.get("suggestions"):
            break
        avoid = [plan[s["category"]] for s in c["suggestions"] if s.get("action") == "replace" and s.get("category") in plan]
        revised = run_react(llm, task, seed + rnd * 97, temperature * 0.6, start_plan=plan,
                            feedback=c["suggestions"], avoid_items=avoid, _run=run)
        new_rep = task.validate(revised)
        run.r.tool_calls += 1
        if revised == plan:
            run.log("reflect", "Revision produced no change - stop.")
            break
        if new_rep["valid"] or not rep["valid"]:
            run.log("reflect", f"Revised plan adopted (total Rs {new_rep['total']:,}, valid={new_rep['valid']}).")
            plan = revised
        else:
            run.log("reflect", "Revision broke a constraint - keep previous plan.")
    run.r.extra["reflection_rounds"] = history
    return run.done(plan)


RUNNERS = {"io": run_io, "cot": run_cot, "fewshot_cot": run_fewshot_cot, "cot_sc": run_cot_sc,
           "tot": run_tot, "react": run_react, "react_reflection": run_react_reflection}


def run_technique(name, llm, task, seed=0) -> ReasoningResult:
    return RUNNERS[name](llm, task, seed=seed)
