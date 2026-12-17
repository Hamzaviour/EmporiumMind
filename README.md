# Emporium Mind

A multi-agent shopping assistant for **Emporium Mall, Johar Town, Lahore**, played as a 3D game.

It is chaand raat. You are Hamza, out with a family of five and a budget of Rs 60,000: a gift for Ammi, an Eid outfit, a kurta, shoes, dinner and the 9:30 film. A team of agents understands the request, plans the budget, routes the family through the mall, reacts to load-shedding, flash sales, sold-out items and crowds, and remembers what went wrong for the next visit. You walk the family through a 3D model of the mall while the agents talk to you.

AGMM course, Assignment 3. The full write-up is in [REPORT.md](REPORT.md) (also as REPORT.docx).

![In the game](docs/screenshots/game.png)

## Run it

You need Python 3.10 or newer.

**Windows:** double-click `run.bat`, or run it from a terminal in this folder.

**macOS / Linux:** `./run.sh`

Either script creates a `.venv`, installs `requirements.txt`, opens http://localhost:8765 and starts the server. To start it by hand:

```
python -m venv .venv
.venv\Scripts\activate          (Windows)   |   source .venv/bin/activate   (macOS / Linux)
pip install -r requirements.txt
python -m backend.main
```

Then open http://localhost:8765. A recent Chrome or Edge with hardware acceleration on gives the smoothest 3D.

### Optional: Gemini

By default every agent uses a deterministic offline model, so the project runs with no key and gives repeatable results. To use Google Gemini (free tier) instead, create a `.env` file in this folder:

```
GEMINI_API_KEY=your-key
GEMINI_MODEL=gemini-2.5-flash
```

The HUD then shows "Gemini ready", and visits and the Lab use it. If a Gemini call fails, that call falls back to the offline model and the Prompts tab marks it.

### Browser version (no server)

`tools/build_web.py` builds a static copy of the game into `site/` in which the Python agents run inside the browser with Pyodide. It uses the offline model only, so no API key goes into the page, and episodic memory is kept in the browser's local storage.

```
npm install                      (downloads Pyodide into node_modules/)
python tools/build_web.py        (writes site/)
python -m http.server -d site 8000
```

Then open http://localhost:8000. The first load takes a few seconds while Python starts. `--cdn` builds a smaller copy that loads three.js, Chart.js and Pyodide from jsDelivr instead.

To put it online, import this repository in Vercel: `vercel.json` already sets the build command and the `site` output folder.

## How to play

| Key | Action |
|---|---|
| W A S D / arrows | Walk (Shift to run) |
| Mouse drag, wheel | Look around, zoom |
| E / Q | Ride an escalator up / down when you stand at its foot |
| 0 to 3 | Take the glass lift to that level (stand next to it) |
| V | Overview of the whole mall, and back |
| H | Wave |
| Tab | Open the agent notebook |
| M | Show or hide the minimap |
| P | Pause the visit |

On the start screen:

- **Play:** you walk. The Navigator marks the next shop with a gold beacon, a ground arrow and the minimap. When you reach the door, the agents buy and give you the next stop.
- **Watch on autopilot:** the family walks the planned route by itself. You can switch Autopilot on or off at any time.
- **Just explore:** walk around without starting a visit.

The **World** tab in the notebook lets you trigger events yourself during a visit: load-shedding stopping escalator E1, a flash sale at Sapphire, a food-court crowd surge, a shop closure and power coming back.

When a visit ends you get a summary that compares it with the previous visit. Start the next visit to see the agents use what they learned.

## What's inside

```
backend/
  main.py              FastAPI server, REST endpoints and the /ws WebSocket
  api.py               Request handlers shared by the server and the browser version
  orchestrator.py      The mission: the observe, communicate, adapt, act loop and its stopping conditions
  agents/
    agents.py          The nine agent types
    bus.py             Message bus (direct, broadcast, request-response) and the blackboard
    memory.py          Short-term memory, episodic memory and the RAG vector store
  reasoning/
    techniques.py      Seven reasoning techniques on the same planning task
    prompts.py         Prompt templates, zero-shot and few-shot
    task.py            The shopping request and the planning task with its tools
  llm/                 Offline model and the Gemini provider
  mall/                Mall data (floors, shops, catalogue), routing graph and the live world state
  evaluation/          Test cases and the evaluation runner
frontend/
  index.html, css/     Game HUD and the agent notebook
  js/game.js           The playable 3D mall (Three.js)
  js/people.js         Character loading and rigging
  js/main.js           Connects the game to the agents
  assets/              Character models and shop logos
web/                   Browser version: the Pyodide bridge and the fetch/WebSocket shim
tools/build_web.py     Builds the browser version into site/
memory_store/          Episodic memory (episodes.json), kept between visits
results/               Evaluation output: tables, charts, raw runs
```

### Agents

| Agent | In the game | Role |
|---|---|---|
| Concierge | Rida | Talks to the family, extracts intent (zero-shot and few-shot), recalls past visits, searches the catalogue (RAG), repairs failed purchases with ReAct |
| Budget Planner | Abdullah | Chooses items within budget with a reasoning technique and re-plans on flash sales |
| Navigator | Rameen | Tree of Thoughts route over the mall graph, re-routes around stopped escalators |
| Critic | Sir Zeeshan | Checks plans with tools, critiques them, writes lessons at the end of a visit |
| Treasurer | | Keeps the ledger and approves every purchase |
| Deal Scout | | Ranks live promotions by rupees saved for the open needs |
| Mall Ops | | Watches power, crowds, closures and sales and broadcasts alerts |
| Store agents | | One per shop: stock checks and purchases |
| Shopper | Hamza | The family: walks the route and gives feedback |

### Reasoning techniques

Input-Output, Chain of Thought, Few-Shot CoT, CoT with Self-Consistency, Tree of Thoughts, ReAct, and ReAct with Reflection. Each solves the same budget-planning task and reports its plan, a readable trace and its cost (steps, model calls, tool calls, tokens, time). Try any of them on any test case in the **Lab** tab.

### Evaluation

```
python -m backend.evaluation.run_eval --provider offline --runs 5
```

Options: `--provider offline|gemini`, `--runs N`, `--cases TC1 TC3`, `--techniques tot react_reflection`. Results go to `results/`. The Lab tab can re-run it and draws the same charts.

## Known limits

- Hamza's own 3D character is not generated yet, so he appears as the built-in stand-in character. The other family members and agents use models generated from their photos with TRELLIS and rigged in the browser.
- The mall is a scaled interpretation of Emporium Mall built from public descriptions and photos: the layout, shop list and positions are simplified, and the building is four retail levels.
- The scene is heavy for integrated graphics. On a slow laptop, close other tabs and keep the browser window smaller.
- With Gemini on the free tier, calls are spaced about 4.5 seconds apart, so a full visit is much slower than offline.
