"""Comparative evaluation of the reasoning techniques.

Usage (from EmporiumMind/):
    python -m backend.evaluation.run_eval                      # offline, 8 cases x 5 runs
    python -m backend.evaluation.run_eval --provider gemini --runs 1 --cases TC1 TC3 TC4 TC5 TC7

Criteria (documented in the report):
  correctness  - % of runs whose plan is feasible AND reaches >= 97% of the exact optimum utility
  optimality   - mean utility / optimal utility (0 for infeasible plans)
  validity     - % of runs with no hard-constraint violation
  consistency  - per case, share of runs returning the modal (most common) plan; averaged
  exec time    - wall-clock + model latency (simulated for offline, real for Gemini), seconds
  steps        - reasoning steps (CoT steps / tree nodes / ReAct iterations)
  llm calls, tokens - resource usage
"""

from __future__ import annotations

import argparse
import csv
import json
import statistics as st
import time
from collections import Counter, defaultdict
from pathlib import Path

from ..llm.base import LLMClient
from ..reasoning import prompts as P
from ..reasoning.techniques import TECHNIQUES, TECHNIQUE_LABELS, run_technique
from .testcases import INTENT_CASES, PLANNING_CASES, build_case

RESULTS = Path(__file__).resolve().parents[2] / "results"


def evaluate_planning(provider="offline", runs=5, case_ids=None, techniques=None, progress=None):
    cases = [c for c in PLANNING_CASES if not case_ids or c["id"] in case_ids]
    techniques = techniques or TECHNIQUES
    llm = LLMClient(provider)
    rows = []
    total_jobs = len(cases) * len(techniques) * runs
    done = 0
    for case in cases:
        task = build_case(case)
        opt = task.optimal()
        for tech in techniques:
            for r in range(runs):
                task = build_case(case)  # fresh world each run (comparable conditions)
                res = run_technique(tech, llm, task, seed=1000 + r)
                sc = task.score(res.plan)
                kinds = sorted({i["kind"] for i in sc["issues"] if not i.get("soft")})
                rows.append({
                    "case": case["id"], "technique": tech, "run": r, "valid": sc["valid"], "correct": sc["correct"],
                    "ratio": sc["ratio"], "utility": sc["utility"], "optimal_utility": opt["utility"],
                    "total": sc["total"], "budget": task.request.budget, "errors": kinds,
                    "plan": res.plan, "llm_calls": res.llm_calls, "tool_calls": res.tool_calls, "steps": res.steps,
                    "tokens": res.tokens, "wall_s": round(res.wall_time_s, 4), "model_latency_s": res.model_latency_s,
                    "exec_s": round(res.wall_time_s + (res.model_latency_s if llm.provider_name == "offline" else 0), 3),
                    "extra": {k: v for k, v in res.extra.items() if k != "tree"},
                })
                done += 1
                if progress:
                    progress(done, total_jobs, case["id"], tech)
    return rows, {c["id"]: build_case(c).optimal() for c in cases}, llm.provider_name


def summarise(rows):
    by_t = defaultdict(list)
    for r in rows:
        by_t[r["technique"]].append(r)
    summary = []
    for tech in TECHNIQUES:
        rs = by_t.get(tech)
        if not rs:
            continue
        by_case = defaultdict(list)
        for r in rs:
            by_case[r["case"]].append(r)
        cons = []
        for case_rows in by_case.values():
            sigs = Counter(json.dumps(r["plan"], sort_keys=True) for r in case_rows)
            cons.append(sigs.most_common(1)[0][1] / len(case_rows))
        errs = Counter(e for r in rs for e in r["errors"])
        summary.append({
            "technique": tech, "label": TECHNIQUE_LABELS[tech], "n": len(rs),
            "correctness": round(100 * sum(r["correct"] for r in rs) / len(rs), 1),
            "validity": round(100 * sum(r["valid"] for r in rs) / len(rs), 1),
            "optimality": round(100 * st.mean(r["ratio"] for r in rs), 1),
            "consistency": round(100 * st.mean(cons), 1),
            "exec_s": round(st.mean(r["exec_s"] for r in rs), 3),
            "steps": round(st.mean(r["steps"] for r in rs), 1),
            "llm_calls": round(st.mean(r["llm_calls"] for r in rs), 1),
            "tool_calls": round(st.mean(r["tool_calls"] for r in rs), 1),
            "tokens": int(st.mean(r["tokens"] for r in rs)),
            "errors": dict(errs),
        })
    return summary


def per_case_table(rows):
    table = defaultdict(dict)
    for (case, tech), rs in _group(rows, ("case", "technique")).items():
        table[case][tech] = round(100 * sum(r["correct"] for r in rs) / len(rs), 0)
    return table


def _group(rows, keys):
    g = defaultdict(list)
    for r in rows:
        g[tuple(r[k] for k in keys)].append(r)
    return g


def evaluate_intent(provider="offline", runs=3):
    llm = LLMClient(provider)
    out = {}
    for mode, examples in (("zero_shot", None), ("few_shot", P.INTENT_FEW_SHOT_EXAMPLES)):
        hits = {"needs": 0, "budget": 0, "party": 0, "avoid": 0, "all": 0}
        n, tokens, t0, details = 0, 0, time.perf_counter(), []
        for r in range(runs):
            for c in INTENT_CASES:
                prompt = P.intent_prompt(c["utterance"], examples)
                resp = llm.call("intent_parse", prompt, {"utterance": c["utterance"], "examples": examples},
                                0.3, seed=500 + r * 31 + n)
                d, lab = resp.data, c["label"]
                ok_needs = set(d.get("needs") or []) == set(lab["needs"])
                ok_budget = d.get("budget") == lab["budget"]
                ok_party = (d.get("party_size") or 1) == lab["party_size"]
                ok_avoid = set(d.get("avoid_tags") or []) == set(lab.get("avoid_tags", []))
                for k, v in (("needs", ok_needs), ("budget", ok_budget), ("party", ok_party), ("avoid", ok_avoid)):
                    hits[k] += v
                hits["all"] += ok_needs and ok_budget and ok_party and ok_avoid
                tokens += resp.prompt_tokens + resp.completion_tokens
                n += 1
                if r == 0:
                    details.append({"utterance": c["utterance"], "parsed": {k: d.get(k) for k in
                                    ("needs", "budget", "party_size", "avoid_tags")}, "correct": bool(
                                    ok_needs and ok_budget and ok_party and ok_avoid)})
        out[mode] = {k: round(100 * v / n, 1) for k, v in hits.items()} | {
            "avg_tokens": int(tokens / n), "n": n, "time_s": round(time.perf_counter() - t0, 3), "details": details}
    return out


def charts(summary, intent, out_dir: Path):
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except Exception:
        return []
    labels = [s["label"].replace(" (zero-shot)", "").replace("CoT + Self-Consistency", "CoT+SC") for s in summary]
    colours = ["#9aa5b1", "#5b8def", "#3b6fd8", "#7b5be6", "#1aa37a", "#e08a1e", "#d14b4b"]
    files = []
    metrics = [("correctness", "Correctness (%)"), ("consistency", "Consistency (%)"),
               ("exec_s", "Execution time (s)"), ("tokens", "Tokens per run")]
    fig, axes = plt.subplots(2, 2, figsize=(13, 8))
    for ax, (m, title) in zip(axes.flat, metrics):
        vals = [s[m] for s in summary]
        ax.bar(labels, vals, color=colours[:len(vals)])
        ax.set_title(title, fontsize=11, fontweight="bold")
        ax.tick_params(axis="x", rotation=30, labelsize=8)
        for i, v in enumerate(vals):
            ax.text(i, v, f"{v:g}", ha="center", va="bottom", fontsize=8)
        ax.spines[["top", "right"]].set_visible(False)
    fig.suptitle("Emporium Mind - reasoning technique comparison", fontsize=14, fontweight="bold")
    fig.tight_layout()
    p = out_dir / "comparison_chart.png"
    fig.savefig(p, dpi=140)
    plt.close(fig)
    files.append(p.name)
    if intent:
        fig, ax = plt.subplots(figsize=(8, 4))
        keys = ["needs", "budget", "party", "avoid", "all"]
        x = range(len(keys))
        ax.bar([i - 0.2 for i in x], [intent["zero_shot"][k] for k in keys], width=0.4, label="Zero-shot", color="#9aa5b1")
        ax.bar([i + 0.2 for i in x], [intent["few_shot"][k] for k in keys], width=0.4, label="Few-shot", color="#1aa37a")
        ax.set_xticks(list(x), ["Needs", "Budget", "Party size", "Avoid tags", "Fully correct"])
        ax.set_ylabel("Accuracy (%)")
        ax.set_title("Concierge intent extraction: zero-shot vs few-shot", fontweight="bold")
        ax.legend()
        ax.spines[["top", "right"]].set_visible(False)
        fig.tight_layout()
        p = out_dir / "intent_chart.png"
        fig.savefig(p, dpi=140)
        plt.close(fig)
        files.append(p.name)
    return files


def write_outputs(rows, optima, summary, intent, provider, runs):
    RESULTS.mkdir(exist_ok=True)
    tag = provider
    data = {"provider": provider, "runs": runs, "generated": time.strftime("%Y-%m-%d %H:%M"),
            "summary": summary, "per_case": per_case_table(rows), "optima": optima, "intent": intent,
            "cases": [{k: c[k] for k in ("id", "title", "challenge")} for c in PLANNING_CASES], "rows": rows}
    (RESULTS / f"eval_{tag}.json").write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
    with open(RESULTS / f"eval_{tag}_runs.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["case", "technique", "run", "valid", "correct", "ratio", "total", "budget", "errors", "steps",
                    "llm_calls", "tool_calls", "tokens", "exec_s"])
        for r in rows:
            w.writerow([r["case"], r["technique"], r["run"], r["valid"], r["correct"], r["ratio"], r["total"],
                        r["budget"], "|".join(r["errors"]), r["steps"], r["llm_calls"], r["tool_calls"], r["tokens"], r["exec_s"]])
    md = [f"# Reasoning technique comparison ({provider}, {runs} runs x {len(per_case_table(rows))} cases)\n",
          "| Technique | Correctness % | Validity % | Optimality % | Consistency % | Exec time (s) | Steps | LLM calls | Tool calls | Tokens |",
          "|---|---|---|---|---|---|---|---|---|---|"]
    for s in summary:
        md.append(f"| {s['label']} | {s['correctness']} | {s['validity']} | {s['optimality']} | {s['consistency']} | "
                  f"{s['exec_s']} | {s['steps']} | {s['llm_calls']} | {s['tool_calls']} | {s['tokens']:,} |")
    pc = per_case_table(rows)
    md += ["\n## Correctness per test case (%)\n", "| Case | " + " | ".join(TECHNIQUE_LABELS[t] for t in TECHNIQUES) + " |",
           "|---" * (len(TECHNIQUES) + 1) + "|"]
    for case, d in pc.items():
        md.append(f"| {case} | " + " | ".join(f"{d.get(t, '-'):g}" if t in d else "-" for t in TECHNIQUES) + " |")
    if intent:
        md += ["\n## Zero-shot vs Few-shot intent extraction (%)\n", "| Mode | Needs | Budget | Party | Avoid | Fully correct | Avg tokens |",
               "|---|---|---|---|---|---|---|"]
        for mode in ("zero_shot", "few_shot"):
            i = intent[mode]
            md.append(f"| {mode} | {i['needs']} | {i['budget']} | {i['party']} | {i['avoid']} | {i['all']} | {i['avg_tokens']} |")
    (RESULTS / f"comparison_{tag}.md").write_text("\n".join(md), encoding="utf-8")
    files = charts(summary, intent, RESULTS)
    return data, files


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--provider", default="offline", choices=["offline", "gemini"])
    ap.add_argument("--runs", type=int, default=5)
    ap.add_argument("--cases", nargs="*")
    ap.add_argument("--techniques", nargs="*")
    a = ap.parse_args()

    def prog(d, n, c, t):
        if d % 10 == 0 or d == n:
            print(f"  [{d}/{n}] {c} {t}")
    print(f"Planning evaluation ({a.provider}) ...")
    rows, optima, used = evaluate_planning(a.provider, a.runs, a.cases, a.techniques, prog)
    if used != a.provider:
        print(f"!! provider '{a.provider}' unavailable (no GEMINI_API_KEY?) -> used '{used}'")
    summary = summarise(rows)
    print("Intent evaluation ...")
    intent = evaluate_intent(used, runs=3 if used == "offline" else 1)
    write_outputs(rows, optima, summary, intent, used, a.runs)
    print((RESULTS / f"comparison_{used}.md").read_text(encoding="utf-8"))


if __name__ == "__main__":
    main()
