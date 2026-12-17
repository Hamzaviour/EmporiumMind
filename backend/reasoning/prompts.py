"""Prompt templates for every reasoning technique.  These exact strings are sent to Gemini;
in offline mode they are still rendered (token accounting + shown in the UI trace)."""

from __future__ import annotations

import json

CATEGORIES_HELP = ("women_outfit, men_kurta, shoes, gift, kids_toy, dinner, dessert, movie")

PLAN_SCHEMA = '{"plan": {"<category>": "<item_id>", ...}, "claimed_total": <int PKR>}'

# ----------------------------------------------------------------------------- intent
INTENT_FEW_SHOT_EXAMPLES = [
    {"utterance": "Hum 4 log hain, budget 30 hazar, wife ke liye joda aur khana",
     "label": {"needs": ["women_outfit", "dinner"], "budget": 30000, "party_size": 4, "avoid_tags": []}},
    {"utterance": "Mujhe joote chahiye aur Ammi ke liye tohfa, 15 hazar tak",
     "label": {"needs": ["shoes", "gift"], "budget": 15000, "party_size": 1, "avoid_tags": []}},
    {"utterance": "Bachon ke liye khilona aur film dekhni hai, hum 3 log, 12k",
     "label": {"needs": ["kids_toy", "movie"], "budget": 12000, "party_size": 3, "avoid_tags": []}},
    {"utterance": "Beti ke liye joda aur tohfa, 25 hazar, blue rang nahi",
     "label": {"needs": ["women_outfit", "gift"], "budget": 25000, "party_size": 1, "avoid_tags": ["blue"]}},
    {"utterance": "Need a kurta for Eid and khana for 2 people, budget 20000",
     "label": {"needs": ["men_kurta", "dinner"], "budget": 20000, "party_size": 2, "avoid_tags": []}},
    {"utterance": "Khilona, joote aur meetha, hum 5 log, 18 hazar",
     "label": {"needs": ["kids_toy", "shoes", "dessert"], "budget": 18000, "party_size": 5, "avoid_tags": []}},
]

INTENT_SCHEMA = ('{"needs": [categories], "budget": <int PKR or null>, "party_size": <int>, '
                 '"avoid_tags": [colours/tags to avoid], "like_tags": [tags]}')


def intent_prompt(utterance: str, examples: list | None) -> str:
    p = ("Task: extract the shopper's request as structured JSON.\n"
         f"Valid categories: {CATEGORIES_HELP}.\nThe shopper may speak English, Urdu or Roman Urdu.\n")
    if examples:
        p += "\nExamples:\n"
        for ex in examples:
            p += f"Input: {ex['utterance']}\nOutput: {json.dumps(ex['label'])}\n\n"
    p += f"\nInput: {utterance}\nRespond with JSON: {INTENT_SCHEMA}"
    return p


# ----------------------------------------------------------------------------- planning
def _header(task) -> str:
    return (f"You are the Budget Planner agent at Emporium Mall, Lahore. Current time {task.world.now()}.\n"
            f"SHOPPER REQUEST\n{task.request_text()}\n\nLIVE CATALOGUE (only these items exist)\n{task.catalog_text()}\n")


def io_prompt(task) -> str:
    return _header(task) + (f"\nChoose exactly one item per needed category. Answer directly.\n"
                            f"Respond with JSON: {PLAN_SCHEMA}")


COT_FEW_SHOT = """Example 1
Request: needs dinner, movie, gift; budget Rs 12,000; party of 3.
Step 1: Per-person categories first: dinner and movie are priced per person -> multiply by 3.
Step 2: Movie Standard Rs 1,300 x 3 = Rs 3,900. Dinner Johnny & Jugnu Rs 1,450 x 3 = Rs 4,350.
Step 3: Remaining Rs 12,000 - 8,250 = Rs 3,750 for gift. Skip CLOSED or OUT OF STOCK items.
Step 4: Gift: Miniso set Rs 3,900 is over; choose cheaper or downgrade dinner -> OPTP Rs 1,100 x 3 = 3,300.
Step 5: Re-total: 3,900 + 3,300 + 3,900 = Rs 11,100 <= 12,000. OK.
Answer: {"plan": {"movie": "uc_standard", "dinner": "optp_meal", "gift": "mn_set"}, "claimed_total": 11100}

Example 2
Request: needs women_outfit, shoes; budget Rs 20,000; likes pastel; Khaadi is CLOSED.
Step 1: No per-person categories.
Step 2: Khaadi is CLOSED -> exclude kh_lawn3, kh_silk.
Step 3: Outfit: Limelight pastel kurta Rs 5,900 (likes pastel). Remaining Rs 14,100.
Step 4: Shoes: Skechers Rs 13,900 fits; total Rs 19,800 <= 20,000. OK.
Answer: {"plan": {"women_outfit": "ll_pret", "shoes": "sk_walk"}, "claimed_total": 19800}
"""


def cot_prompt(task, few_shot: bool) -> str:
    p = _header(task)
    if few_shot:
        p += "\nWorked examples of careful planning:\n" + COT_FEW_SHOT
    p += ("\nThink step by step: (1) handle per-person categories (x party size), (2) exclude CLOSED / "
          "OUT OF STOCK items, (3) allocate the budget, (4) pick the best-matching item per category, "
          "(5) add up the exact total and fix any overspend.\n"
          f'Respond with JSON: {{"steps": ["..."], "plan": {{...}}, "claimed_total": <int>}}')
    return p


def tot_propose_prompt(task) -> str:
    return _header(task) + ("\nPropose 4 DIFFERENT high-level budget strategies (thoughts) for this shopper. "
                            "For each give a name, a one-line description and relative weights per category.\n"
                            'Respond with JSON: {"strategies": [{"name": "", "description": "", "weights": {"<category>": <float>}}]}')


def tot_expand_prompt(task, strategy: dict) -> str:
    return _header(task) + (f"\nFollow this strategy: {json.dumps(strategy)}\nProduce a full plan.\n"
                            f'Respond with JSON: {{"steps": ["..."], "plan": {{...}}, "claimed_total": <int>}}')


def tot_evaluate_prompt(task, plan: dict) -> str:
    return _header(task) + (f"\nEvaluate this candidate plan: {json.dumps(plan)}\nCheck exact total (x party for "
                            "per-person items), availability and preference fit. Give a value 0-10.\n"
                            '{"value": <float>, "estimated_total": <int>, "within_budget": <bool>, "issues": ["..."]}')


def tot_refine_prompt(task, plan: dict) -> str:
    return _header(task) + (f"\nCurrent best plan: {json.dumps(plan)}\nPropose up to 3 single-category swaps that "
                            "increase satisfaction without exceeding the budget.\n"
                            '{"proposals": [{"category": "", "item_id": "", "reason": ""}]}')


REACT_TOOLS = """TOOLS
- search_catalog {"category": str, "max_price": int|null} -> list of items with live price, cost_for_party, availability
- check_item {"item_id": str} -> live availability, price and reason if unavailable
- calculate_total {"plan": {category: item_id}} -> exact total for the party and leftover
- finish {"plan": {category: item_id}} -> submit final plan (ends the loop)"""


def react_prompt(task, history: list, feedback: list | None, max_steps: int) -> str:
    p = (f"You are the Concierge agent at Emporium Mall solving a shopping request with the ReAct pattern.\n"
         f"Current time {task.world.now()}.\nSHOPPER REQUEST\n{task.request_text()}\n\n{REACT_TOOLS}\n"
         f"Loop: Thought -> Action -> Observation. Stop with 'finish' (max {max_steps} steps).\n")
    if feedback:
        p += "\nREFLECTION FEEDBACK FROM CRITIC (must be addressed):\n" + "\n".join(
            f"- {f['action']} {f['category']}: {f['reason']}" for f in feedback) + "\n"
    if history:
        p += "\nTRAJECTORY SO FAR\n"
        for i, h in enumerate(history, 1):
            obs = json.dumps(h["observation"])[:600]
            p += f"{i}. Thought: {h['thought']}\n   Action: {h['action']} {json.dumps(h['action_input'])}\n   Observation: {obs}\n"
    p += ('\nRespond with JSON: {"thought": "", "action": "search_catalog|check_item|calculate_total|finish", '
          '"action_input": {}, "working_plan": {"<category>": "<item_id>"}}')
    return p


def critique_prompt(task, plan: dict, tool_report: dict) -> str:
    return _header(task) + (f"\nYou are the Critic agent. Review the plan {json.dumps(plan)}.\n"
                            f"Verified facts from tools: {json.dumps(tool_report)}\n"
                            "Find errors (budget, availability, missing items, avoided tags) and sub-optimal use of "
                            "money. Suggest concrete fixes.\n"
                            '{"verdict": "ACCEPT|REVISE", "issues": [""], "suggestions": [{"category": "", '
                            '"action": "downgrade|upgrade|replace", "reason": ""}], "summary": ""}')


def route_prompt(stops: list, evaluated: list | None = None) -> str:
    p = (f"You are the Navigator agent. Stops to visit: {stops}. Escalators E1 (west), E2 (east), glass lift L1 (centre).\n"
         "Generate alternative visiting orders (tree of thoughts), then evaluate them on walking minutes, crowd "
         "exposure and whether the cinema deadline is met.\n")
    if evaluated:
        p += f"Measured branches: {json.dumps(evaluated)}\n" + \
             '{"scores": [{"name": "", "value": <float>}], "choice": "", "justification": ""}'
    else:
        p += '{"orderings": [{"name": "", "stops": []}], "thought": ""}'
    return p
