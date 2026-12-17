---
title: "Emporium Mind: a multi-agent shopping assistant for Emporium Mall, Lahore"
subtitle: "AGMM, Assignment 3"
author: "Hamza Younas"
---

# 1. Overview

Emporium Mind is a team of cooperating agents that helps a family shop at Emporium Mall, Johar Town, Lahore, on chaand raat, the busiest evening of the year. The family says what it needs in mixed Urdu and English:

> "Assalam o Alaikum! Chaand raat hai - hum 5 log hain, budget 60 hazar. Ammi ke liye tohfa, wife ke liye Eid ka joda, mere liye kurta aur joote, phir khana aur 9:30 wali film."

The agents turn this into a plan of six purchases within Rs 60,000, plan a route through four levels of the mall, and then carry it out while the evening goes wrong in Lahore-specific ways: a flash sale, load-shedding that stops an escalator, a sold-out item, a crowd surge at the food court and power coming back. Each visit is saved to episodic memory, so the next visit starts with the lessons of the last one.

The system is shown as a playable 3D game. The player walks the family through a model of the mall while the agents speak through a dialogue box, beams of light show messages passing between them, and a notebook (Tab) shows their reasoning, messages, memory and prompts as they happen.

# 2. System design

## 2.1 Architecture

The backend is a Python FastAPI server. The mission runs as an asynchronous task and streams every event (speech, agent status, messages, plans, traces, routes, world changes, purchases, memory) to the browser over a WebSocket. The frontend is a Three.js game. In play mode the server waits for the player to reach each shop and the browser reports "arrived"; on autopilot the family walks the planned route by itself.

| Layer | Contents |
|---|---|
| Environment | `mall/data.py` (4 floors, about 50 shops, catalogue with prices, tags and stock), `mall/routing.py` (graph of corridors, bridges, two escalators and a lift), `mall/world.py` (clock, power, escalators, crowds, closures, sales, stock) |
| Agents | `agents/agents.py`, nine agent types |
| Communication | `agents/bus.py`, message bus and blackboard |
| Memory | `agents/memory.py`, short-term, episodic and RAG |
| Reasoning | `reasoning/techniques.py`, seven techniques on one planning task |
| Language model | `llm/offline.py` (deterministic, default) and `llm/gemini.py` (Google Gemini, optional) |
| Mission | `orchestrator.py`, the main loop |
| Evaluation | `evaluation/testcases.py`, `evaluation/run_eval.py` |

## 2.2 Agents

| Agent | Responsibility | Main technique |
|---|---|---|
| Concierge | Talks to the family, extracts the shopping intent, recalls past visits, searches the catalogue, repairs failed purchases | Zero-shot and few-shot extraction, RAG, ReAct |
| Budget Planner | Chooses one item per need within budget, re-plans on flash sales and stock-outs | Tree of Thoughts or ReAct with Reflection, chosen from memory |
| Navigator | Orders the stops and plans the walking route, re-routes around stopped escalators | Tree of Thoughts over route orderings |
| Critic | Verifies every plan with tools, critiques it, accepts or rejects it, writes lessons at the end | Reflection |
| Treasurer | Keeps the ledger; every purchase needs its approval; warns when money runs low | Request-response |
| Deal Scout | Listens for promotions and ranks them by rupees saved for open needs | Blackboard |
| Mall Ops | Observes power, escalators, crowds, closures and sales and broadcasts alerts | Broadcast |
| Store agents | One per shop: answers stock queries and processes purchases | Request-response |
| Shopper | The family: walks the route and gives feedback on what it likes | |

# 3. Reasoning techniques

All seven techniques solve the same task: given a request (needs, budget, party size, liked and avoided tags, favourite brands) and the live state of the mall, choose one catalogue item per need so that the plan is feasible and its utility is as high as possible. Utility rewards liked tags and favourite brands and penalises crowds and long walks. Hard constraints are the budget (with per-person items multiplied by party size), stock, open shops and avoided tags. Because the catalogue is small, the exact optimum can be computed, so every plan can be scored against it.

| Technique | How it works here |
|---|---|
| Input-Output | One prompt, one answer, no reasoning steps. Baseline. |
| Chain of Thought | One prompt asking for step-by-step reasoning before the answer. |
| Few-Shot CoT | Chain of Thought with worked examples of correct budget arithmetic. |
| CoT + Self-Consistency | Five CoT samples; the most common plan wins. |
| Tree of Thoughts | Propose several partial plans, expand them, evaluate each with the model, keep the best (beam search), then refine. |
| ReAct | Thought, then Action (a tool: search catalogue, check stock, compute total, check open shops), then Observation, repeated until the plan is complete or a step limit is reached. |
| ReAct + Reflection | ReAct, followed by Critic rounds that evaluate the plan, give feedback and ask for a revision until the Critic accepts. |

Each run returns the plan, a readable trace and its cost: steps, model calls, tool calls, tokens and time. The Reasoning tab shows these traces live during a visit, and the Lab tab runs any technique on any test case.

# 4. Evaluation

## 4.1 Test cases

Eight test cases each target a known weakness of language-model planning:

| Case | Situation | What it tests |
|---|---|---|
| TC1 | Chaand raat family of 5 | Six categories with per-person dinner and film |
| TC2 | Student on a budget | Favourite brand (Nike) is far too expensive |
| TC3 | Flash sale and prayer closure | Khaadi at 30% off while favourite Sapphire is closed for Isha |
| TC4 | Party of 6 | Dinner, dessert and film must be multiplied by 6 |
| TC5 | Rs 17,000 for three big items | Greedy choices overspend |
| TC6 | Kids' treat during a food-court surge | Avoiding crowds |
| TC7 | No blue, favourite kurta sold out | Avoided tags and stock |
| TC8 | Load-shedding night, family of 6 | Five categories, a shop closed by the outage |

## 4.2 Metrics

- **Correctness:** the plan is feasible and reaches at least 97% of the optimal utility.
- **Validity:** the plan breaks no hard constraint.
- **Optimality:** utility as a share of the optimum (0 for infeasible plans).
- **Consistency:** share of runs that return the most common plan for a case.
- **Cost:** execution time, steps, model calls, tool calls and tokens.

## 4.3 Results

Offline model, 5 runs for each of the 8 cases (40 runs per technique):

| Technique | Correct % | Valid % | Optimal % | Consistent % | Time (s) | Steps | Model calls | Tool calls | Tokens |
|---|---|---|---|---|---|---|---|---|---|
| Input-Output | 7.5 | 75.0 | 67.5 | 22.5 | 1.2 | 1 | 1 | 0 | 1,101 |
| Chain of Thought | 30.0 | 92.5 | 87.8 | 37.5 | 2.8 | 6.9 | 1 | 0 | 1,274 |
| Few-Shot CoT | 45.0 | 97.5 | 93.7 | 52.5 | 3.0 | 7 | 1 | 0 | 1,554 |
| CoT + Self-Consistency | 32.5 | 92.5 | 87.4 | 35.0 | 14.2 | 34.2 | 5 | 0 | 6,374 |
| Tree of Thoughts | **75.0** | 100.0 | 97.6 | 42.5 | 26.1 | 8.1 | 14.1 | 0 | 17,139 |
| ReAct | 30.0 | 100.0 | 94.0 | 30.0 | 14.8 | 9.7 | 9.7 | 8.7 | 9,064 |
| ReAct + Reflection | 72.5 | 100.0 | **98.2** | **55.0** | 23.6 | 13.4 | 15.0 | 14.0 | 13,451 |

![Quality and cost of the seven techniques](results/comparison_chart.png)

Correctness per test case (%):

| Case | IO | CoT | Few-shot CoT | CoT+SC | ToT | ReAct | ReAct+Refl. |
|---|---|---|---|---|---|---|---|
| TC1 | 0 | 40 | 80 | 20 | 80 | 40 | 80 |
| TC2 | 0 | 0 | 0 | 40 | 80 | 40 | 80 |
| TC3 | 0 | 0 | 0 | 0 | 40 | 0 | 100 |
| TC4 | 0 | 20 | 20 | 0 | 100 | 20 | 60 |
| TC5 | 0 | 40 | 100 | 60 | 80 | 20 | 40 |
| TC6 | 60 | 100 | 100 | 80 | 100 | 20 | 80 |
| TC7 | 0 | 40 | 60 | 60 | 60 | 40 | 60 |
| TC8 | 0 | 0 | 0 | 0 | 60 | 60 | 80 |

## 4.4 Discussion

- **Searching beats answering.** Tree of Thoughts (75%) and ReAct with Reflection (72.5%) are about ten times as accurate as Input-Output (7.5%). Both explore or revise rather than commit to the first plan.
- **Tools fix validity, reflection fixes quality.** Plain ReAct is always valid (100%), because it checks stock, totals and opening hours with tools, but it stops at the first feasible plan, so it is correct only 30% of the time. Adding Critic reflection lifts it to 72.5% and gives the best optimality (98.2%) and consistency (55%).
- **The per-person trap (TC4)** defeats every single-pass technique. Only Tree of Thoughts, which evaluates whole candidate plans, solves it every time.
- **Live events (TC3, TC8)** need the world state. ReAct with Reflection, which queries it through tools, is the only technique that solves TC3 in every run.
- **Few-shot examples help a single prompt a lot:** Few-Shot CoT is 15 points above zero-shot CoT for about 280 more tokens.
- **Self-consistency did not pay off here.** Voting over five samples costs five times the tokens of CoT and gains 2.5 points, because the samples tend to make the same arithmetic mistake.
- **Cost.** Tree of Thoughts uses about 15 times the tokens of Input-Output and the most time. For the live mission the Planner starts with Tree of Thoughts, and episodic memory makes it skip a cheaper first attempt once the Critic has rejected one in an earlier visit.

## 4.5 Zero-shot vs few-shot intent extraction

The Concierge extracts needs, budget, party size and things to avoid from 12 mixed Urdu and English requests, 3 runs each (36 extractions):

| Mode | Needs | Budget | Party size | Avoid | Fully correct | Avg tokens |
|---|---|---|---|---|---|---|
| Zero-shot | 47.2 | 50.0 | 58.3 | 91.7 | 38.9 | 130 |
| Few-shot | 91.7 | 100.0 | 100.0 | 100.0 | 91.7 | 406 |

![Zero-shot vs few-shot](results/intent_chart.png)

Zero-shot extraction misses Roman Urdu words such as "joda" (outfit), "tohfa" (gift) and "60 hazar" (60,000). Six short worked examples teach these mappings and raise fully correct extractions from 38.9% to 91.7%, for about three times the tokens. The live mission runs both, shows them side by side in the Reasoning tab, and uses the few-shot result.

# 5. Memory

- **Short-term memory:** a bounded working memory for the current visit, holding recent observations, messages and facts such as "family dislikes crowds". It is cleared at the start of each visit.
- **Episodic memory:** each visit is saved to `memory_store/episodes.json` with the family's preferences, the incidents and the Critic's lessons ("Escalator E2 stopped during load-shedding on chaand raat; avoid E2 in the evening peak", "Items sold out mid-visit; verify stock before walking"). At the start of a visit the Concierge recalls the most relevant lessons by TF-IDF similarity, and they change decisions: the Navigator avoids the escalators that failed before, the Planner starts with Tree of Thoughts if a quick plan was rejected, and remembered likes such as "pastel" and "embroidered" are added to the request.
- **Retrieval-augmented generation:** a TF-IDF index over the catalogue grounds the Concierge's suggestions in items that really exist in the mall.

The visit summary compares each visit with the previous one, so the effect of memory is visible: in testing, later visits avoided both escalators from the start and made fewer model calls (57 against 61 in the last pair of runs).

# 6. Communication

All four mechanisms are used in every visit and drawn as beams between the characters:

| Mechanism | Example |
|---|---|
| Direct message | Planner sends the accepted plan to the Navigator |
| Broadcast | Mall Ops announces load-shedding to every agent |
| Request-response | Shopper asks a store agent for stock; every purchase asks the Treasurer for approval |
| Shared state (blackboard) | Deal Scout posts ranked deals; the plan, route and ledger are versioned entries |

The Messages tab lists every exchange with its type, sender, receiver and time.

# 7. The decision loop

One iteration of the main loop is: walk to the next stop while time passes, **observe** the world, **communicate** what changed, **adapt** the plan or route, and **act** by buying. The loop stops on the first of four conditions:

1. **mission_complete:** every need is bought and the family is at the cinema.
2. **mall_closing:** the simulated clock reaches 23:00.
3. **iteration_limit:** more than 40 iterations, as a safety net.
4. **budget_exhausted:** nothing affordable is left for an unmet need.

The inner loops have their own limits: ReAct has a maximum number of steps, reflection a maximum number of Critic rounds, and the route search a fixed beam width.

# 8. Adaptation

| Event | What the agents do |
|---|---|
| Flash sale | Deal Scout ranks it; the Planner swaps an item if the sale saves money and still fits the family's taste |
| Load-shedding | Mall Ops broadcasts that an escalator stopped; the Navigator re-routes through the other escalator or the lift and reports the time cost |
| Stock-out | The store refuses; the Concierge runs a ReAct repair to find the best substitute within the remaining budget |
| Crowd surge | The Concierge sees the food-court queue and asks the Planner to re-pick dinner away from the crowd |
| Shop closure | The store cannot sell, so the Concierge's ReAct repair picks an item from a shop that is open |

A typical offline visit ends at about 21:20 with Rs 53,100 spent of Rs 60,000, six purchases, two route re-plans, and the loop stopped by mission_complete after nine iterations.

# 9. The 3D game

The mall is built in Three.js from public descriptions and photos of Emporium Mall:

- **Outside:** cream stone cladding with dark glazing bands, a faceted glass "crystal" entrance pavilion on Abdul Haque Road, the EMPORIUM name on the parapet, Carrefour, Universal Cinemas and Food Court signs, a hotel tower above the north-east corner, lawns, street lamps and parked cars.
- **Inside:** four levels around a long elliptical atrium under a glazed barrel-vault skylight, glass balustrades, three bridges, two escalators that really stop during load-shedding, a glass lift, marble floors, shop fronts with brand fascias and window mannequins, a food court, a chaand raat bazaar on Level 3, palms, benches, kiosks, an LED screen and Eid banners.
- **Characters:** the family and agents are 3D models generated from photos and rigged in the browser so they walk and wave. Shoppers fill the corridors, more of them when a crowd surge happens.
![The family walking to Sapphire on autopilot, with the objective, minimap and Concierge's dialogue](docs/screenshots/game.png)

![The outside of the model: crystal entrance, EMPORIUM lettering, hotel tower and Abdul Haque Road](docs/screenshots/outside.png)

- **HUD:** objective with distance, clock and phase, budget bar, power and escalator status, a roster of agents with their current thought, a dialogue box with portraits, a minimap of the current level, and the Tab notebook.

![The agent notebook (Tab) during a visit: plan v1 by Tree of Thoughts and the Critic's verdict](docs/screenshots/drawer.png)

![End-of-visit summary comparing this visit with the previous one](docs/screenshots/summary.png)

# 10. Limitations and future work

- **Realism.** The model is a simplified interpretation of the building: four retail levels instead of the full height, a schematic shop layout, and generic materials rather than photo textures. It reads as Emporium but is not an exact replica.
- **Hamza's character** still uses the built-in stand-in character, because generating his 3D model needs a free GPU quota that had run out. The other characters are generated from photos.
- **Performance.** The scene has about 1,800 draw calls. It runs smoothly on a dedicated graphics card but can be slow on integrated graphics.
- **Offline model.** The evaluation above uses the deterministic offline model so the results are repeatable. With Gemini the numbers will differ, and free-tier rate limits make a full evaluation take much longer.
- **Simulation.** Prices, stock and events are simulated, not live data from the mall.

Future work: photo textures of the real shop fronts, real-time prices through shop websites, a voice interface in Urdu, and evaluation with a larger hosted model.
