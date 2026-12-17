import { MallScene, AGENTS } from "./scene.js";

const $ = (s) => document.querySelector(s);
const el = (tag, cls, html) => { const e = document.createElement(tag); if (cls) e.className = cls; if (html !== undefined) e.innerHTML = html; return e; };
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const rs = (n) => "Rs " + Number(n || 0).toLocaleString("en-PK");

const scene = new MallScene($("#stage"));
let ws, config, budget = 0, currentPhase = null, shopNames = {};
const PHASES = ["Arrival", "Planning", "Routing", "Shopping", "Reflection"];

// ------------------------------------------------------------------ boot
(async function boot() {
  const mall = await (await fetch("/api/mall")).json();
  mall.shops.forEach((s) => (shopNames[s.id] = s.name));
  scene.build(mall);
  scene.start();
  config = await (await fetch("/api/config")).json();
  $("#provider-chip").textContent = config.gemini_available ? `Gemini ready (${config.gemini_model})` : "Offline LLM";
  buildAgentCards();
  buildLab();
  loadResults();
  loadEpisodic();
  renderPhases();
  connect();
})();

function connect() {
  ws = new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/ws`);
  ws.onmessage = (e) => handle(JSON.parse(e.data));
  ws.onclose = () => setTimeout(connect, 1500);
}
const send = (o) => ws && ws.readyState === 1 && ws.send(JSON.stringify(o));

// ------------------------------------------------------------------ controls
$("#btn-start").onclick = () => {
  clearRun();
  send({ cmd: "start", speed: Number($("#speed").value), provider: config?.gemini_available ? "gemini" : "offline" });
  $("#btn-start").textContent = "Restart visit";
};
let paused = false;
$("#btn-pause").onclick = () => { paused = !paused; send({ cmd: "pause", value: paused }); $("#btn-pause").textContent = paused ? "Resume" : "Pause"; };
$("#speed").oninput = (e) => send({ cmd: "speed", value: Number(e.target.value) });
document.querySelectorAll(".inject button").forEach((b) => (b.onclick = () => send({ cmd: "inject", event: JSON.parse(b.dataset.ev) })));
document.querySelectorAll(".tabs button").forEach((b) => (b.onclick = () => {
  document.querySelectorAll(".tabs button").forEach((x) => x.classList.toggle("active", x === b));
  document.querySelectorAll(".tab-body").forEach((t) => t.classList.toggle("hidden", t.id !== `tab-${b.dataset.tab}`));
  if (b.dataset.tab === "memory") loadEpisodic();
}));
document.querySelectorAll("#viewbar [data-view]").forEach((b) => (b.onclick = () => {
  document.querySelectorAll("#viewbar [data-view]").forEach((x) => x.classList.toggle("active", x === b));
  scene.setView(b.dataset.view);
}));
document.querySelectorAll("#viewbar [data-floor]").forEach((b) => (b.onclick = () => {
  document.querySelectorAll("#viewbar [data-floor]").forEach((x) => x.classList.toggle("active", x === b));
  scene.showFloor(b.dataset.floor);
}));
$("#btn-clear-mem").onclick = async () => { await fetch("/api/memory", { method: "DELETE" }); loadEpisodic(); toast("Episodic memory cleared - next visit starts fresh"); };

function clearRun() {
  ["#story", "#messages", "#stm", "#prompts"].forEach((s) => ($(s).innerHTML = ""));
  $("#reasoning").innerHTML = "";
  $("#summary").classList.add("hidden");
  currentPhase = null; renderPhases();
}

function toast(text) {
  const t = $("#toast"); t.textContent = text; t.classList.add("show");
  clearTimeout(toast._t); toast._t = setTimeout(() => t.classList.remove("show"), 3200);
}

// ------------------------------------------------------------------ agent cards
function buildAgentCards() {
  const box = $("#agent-cards");
  for (const [id, a] of Object.entries(AGENTS)) {
    const card = el("div", "agent");
    card.id = `agent-${id}`;
    card.style.setProperty("--c", a.color);
    const av = el("div", "avatar", a.name[0]);
    const img = new Image();
    img.onload = () => { av.style.backgroundImage = `url(${img.src})`; av.textContent = ""; };
    img.src = `/static/assets/avatars/${id}.png`;
    card.append(av, el("div", "", `<div class="name">${a.name}<span class="status">idle</span></div><div class="role">${a.role}</div><div class="thought"></div>`));
    box.append(card);
  }
}
function agentThought(id, status, text) {
  const card = $(`#agent-${id}`);
  if (!card) return;
  card.querySelector(".status").textContent = status || "";
  card.querySelector(".thought").textContent = text;
  card.classList.add("pulse");
  setTimeout(() => card.classList.remove("pulse"), 900);
}

// ------------------------------------------------------------------ story feed helpers
function story(cls, html, time) {
  const li = el("li", cls, (time ? `<span class="t">${time}</span>` : "") + html);
  $("#story").append(li);
  li.scrollIntoView({ block: "end", behavior: "smooth" });
  return li;
}
function renderPhases() {
  $("#phase-line").innerHTML = PHASES.map((p) => `<span class="${p === currentPhase ? "on" : ""}">${p}</span>`).join("");
}
const planTable = (rows) => `<table class="plan-table">${rows.map((r) => `<tr><td>${esc(r.label || r.category)}</td><td>${esc(r.name)}<br><small>${esc(r.shop)}${r.floor !== undefined ? `, floor ${r.floor}` : ""}</small></td><td>${rs(r.cost)}</td></tr>`).join("")}</table>`;

// ------------------------------------------------------------------ event handling
function handle(msg) {
  const { type, data } = msg;
  switch (type) {
    case "reset":
      $("#visit-label").textContent = `visit #${data.visit}`;
      $("#provider-chip").textContent = data.provider === "gemini" ? "Gemini live" : "Offline LLM";
      updateWorld(data.world); budget = 0; setSpent(0, 0);
      break;
    case "phase":
      currentPhase = data.name; renderPhases();
      story("phase", `<b>${esc(data.name)}</b>: ${esc(data.text)}`);
      break;
    case "chat": {
      const who = data.who;
      story("chat", `<span class="who">${esc(who)}</span>${esc(data.text)}`, data.time);
      const map = { Family: "shopper", Concierge: "concierge", Planner: "planner", Store: null };
      if (map[who]) scene.bubble(map[who], data.text);
      break;
    }
    case "agent":
      agentThought(data.agent, data.status, data.thought);
      if (["adapting", "repairing", "remembering", "revising"].includes(data.status))
        story("adapt", `<span class="who">${esc(AGENTS[data.agent]?.name || data.agent)}</span>${esc(data.thought)}`, data.time);
      break;
    case "message":
      addMessage(data);
      scene.beam(data.from, data.to, data.kind);
      break;
    case "blackboard":
      $("#messages").append(el("li", "", `<span class="k blackboard">shared state</span> <span class="route">${esc(data.author)}</span> wrote <b>${esc(data.key)}</b> v${data.version}<br><small>${esc(data.preview)}</small>`));
      break;
    case "intent": renderIntent(data); break;
    case "plan": {
      budget = data.budget;
      const v = data.version === "adapted" ? `Adapted plan (${esc(data.reason)})` : `Plan v${data.version}`;
      story("plan", `<b>${v}</b> by ${esc(data.technique)}: total ${rs(data.total)} of ${rs(data.budget)}${planTable(data.plan)}`);
      $("#budget-of").textContent = "of " + rs(data.budget);
      break;
    }
    case "critique":
      story("critique", `<b>Critic, round ${data.round}</b>: <span class="verdict-${data.verdict}">${data.verdict}</span> (total ${rs(data.total)}, ${data.valid ? "feasible" : "infeasible"})<ul>${(data.issues || []).map((i) => `<li>${esc(i)}</li>`).join("")}</ul>`);
      break;
    case "trace": renderTrace(data); break;
    case "tot_route": renderRouteTot(data); break;
    case "route":
      scene.showRoute(data.waypoints, data.stops);
      story("", `<b>Route</b> (${esc(data.name)}, ~${data.minutes} min): ${data.stops.map((s) => esc(s.name)).join(" &rarr; ")}`);
      break;
    case "move":
      if (data.teleport) scene.teleportFamily(scene.mall.nodes[data.teleport]);
      else scene.moveFamily(data.waypoints, data.duration_ms);
      break;
    case "world": updateWorld(data); break;
    case "event":
      story("event", `<b>Event:</b> ${esc(data.text)}`, data.time);
      toast(data.text);
      break;
    case "adapt":
      if (data.outage) story("adapt", `<b>Re-route</b>: same stops would take ~${data.before_min} min with the escalator working; new route ~${data.after_min} min avoiding it.`, data.time);
      break;
    case "loop":
      story("loop", `Loop iteration ${data.iteration}: next stop ${esc(data.target)}; ${data.remaining.length} item(s) left`, data.time);
      break;
    case "purchase":
      setSpent(data.spent, data.budget);
      scene.highlightShop(data.shop, false);
      break;
    case "memory": renderMemory(data); break;
    case "rag":
      $("#stm").append(el("li", "", `<b>RAG search</b> by ${esc(data.agent)}: "${esc(data.query)}" &rarr; ${data.hits.map((h) => `${esc(h.doc.split(" ").slice(0, 5).join(" "))} (${h.score})`).join("; ")}`));
      break;
    case "llm":
      addPrompt(data); break;
    case "done": showSummary(data); loadEpisodic(); break;
    case "error": story("event", `<b>Error:</b> ${esc(data.text)}`); break;
  }
}

function updateWorld(w) {
  $("#clock").textContent = w.time;
  const outage = w.power !== "grid";
  const pc = $("#power-chip");
  pc.textContent = outage ? "Load-shedding: solar back-up" : "Grid power";
  pc.className = "chip" + (outage ? " bad" : "");
  const down = Object.entries(w.escalators).filter(([, ok]) => !ok).map(([k]) => k);
  const ec = $("#esc-chip");
  ec.textContent = down.length ? `Escalator ${down.join(", ")} stopped` : "Escalators OK";
  ec.className = "chip" + (down.length ? " warn" : "");
  scene.setPower(w);
}
function setSpent(spent, b) {
  $("#spent").textContent = rs(spent);
  if (b) $("#budget-of").textContent = "of " + rs(b);
  $("#budget-fill").style.width = b ? Math.min(100, (100 * spent) / b) + "%" : "0";
}

function addMessage(m) {
  const to = m.to === "*" ? "everyone" : m.to;
  $("#messages").append(el("li", "", `<span class="k ${m.kind}">${m.kind}</span> <span class="route">${esc(m.from)} &rarr; ${esc(to)}</span> <small>${esc(m.time)}</small><br>${esc(m.summary)}`));
  const box = $("#tab-messages"); box.scrollTop = box.scrollHeight;
}

function addPrompt(d) {
  const li = el("li", "", `<details><summary><b>${esc(d.task)}</b> &middot; ${d.tokens} tokens &middot; ${esc(d.provider)}${d.fallback ? " (fallback)" : ""}</summary><h5>Prompt</h5><pre>${esc(d.prompt)}</pre><h5>Response</h5><pre>${esc(d.response)}</pre></details>`);
  $("#prompts").prepend(li);
  while ($("#prompts").children.length > 120) $("#prompts").lastChild.remove();
}

function renderIntent(d) {
  const box = $("#reasoning");
  if (box.querySelector(".empty")) box.innerHTML = "";
  let wrap = box.querySelector(".intent-wrap");
  if (!wrap) {
    wrap = el("section", "trace intent-wrap", `<header>Concierge: understanding the request<small>zero-shot vs few-shot</small></header><div class="intent-cmp"></div>`);
    box.prepend(wrap);
  }
  const p = d.parsed;
  const learned = d.learned && Object.keys(d.learned).length ? `<br>Learned from examples: ${Object.entries(d.learned).map(([k, v]) => `${k}&rarr;${v}`).join(", ")}` : "";
  wrap.querySelector(".intent-cmp").append(el("div", "", `<b>${d.mode === "few_shot" ? "Few-shot" : "Zero-shot"}</b><br>needs: ${esc((p.needs || []).join(", ") || "none")}<br>budget: ${p.budget ? rs(p.budget) : "missed"}<br>party: ${p.party_size}${learned}`));
}

function renderTrace(d) {
  const box = $("#reasoning");
  if (box.querySelector(".empty")) box.innerHTML = "";
  const m = d.metrics;
  const sec = el("section", "trace", `<header>${esc(AGENTS[d.agent]?.name || d.agent)}: ${esc(d.label)}<small>${esc(d.title)}</small></header>
    <div class="metrics">${m.llm_calls} LLM calls, ${m.tool_calls} tool calls, ${m.steps} steps, ${m.tokens.toLocaleString()} tokens, ${m.model_latency_s}s model time</div>
    <ol>${d.entries.map((e) => `<li class="${e.kind}">${esc(e.text)}</li>`).join("")}</ol>`);
  box.append(sec);
}

function renderRouteTot(d) {
  const box = $("#reasoning");
  if (box.querySelector(".empty")) box.innerHTML = "";
  const sc = Object.fromEntries((d.scores || []).map((s) => [s.name, s.value]));
  box.append(el("section", "trace", `<header>Navigator: Tree of Thoughts route<small>${d.branches.length} branches</small></header>
    <div class="tot-grid"><b>Branch</b><b>Minutes</b><b>Value</b>${d.branches.map((b) => `<span class="${b.name === d.choice ? "win" : ""}">${esc(b.name)}${b.meets_deadline ? "" : " (misses show)"}</span><span>${b.minutes}</span><span>${sc[b.name] ?? "-"}</span>`).join("")}</div>
    <p class="hint">${esc(d.justification)}</p>`));
}

function renderMemory(d) {
  if (d.store === "short_term") {
    $("#stm").append(el("li", "", `<b>${esc(AGENTS[d.agent]?.name || d.agent)}</b> &middot; ${esc(d.kind)}: ${esc(d.content)}`));
    return;
  }
  story("adapt", `<span class="who">Episodic memory</span>${esc(d.content)}${(d.lessons || []).length ? "<br>" + d.lessons.slice(0, 5).map((l) => `&bull; ${esc(l.text)}`).join("<br>") : ""}`);
}

async function loadEpisodic() {
  const eps = await (await fetch("/api/memory")).json();
  const box = $("#episodic");
  if (!eps.length) { box.innerHTML = `<p class="empty">No past visits stored. Finish a visit to create the first episode; the next visit will reuse its lessons.</p>`; return; }
  box.innerHTML = eps.map((e) => `<details ${e === eps[eps.length - 1] ? "open" : ""}><summary><b>Visit #${e.visit}</b> saved ${esc(e.saved_at)}: spent ${rs(e.summary.spent)}, satisfaction ${e.summary.satisfaction}, ${e.summary.replans} re-plans</summary>
    ${(e.lessons || []).map((l) => `<div class="lesson">${esc(l.text)}</div>`).join("")}
    <p class="hint">Preferences: ${esc(JSON.stringify(e.preferences))}</p></details>`).join("");
}

function showSummary(s) {
  const p = s.previous;
  const row = (label, a, b) => `<tr><td>${label}</td><td>${a}</td><td>${p ? b : "-"}</td></tr>`;
  const box = $("#summary");
  box.innerHTML = `<div class="card"><h2>Visit #${s.visit} complete</h2><div class="sub">Loop stopped by <b>${esc(s.stop_reason)}</b> after ${s.iterations} iterations at ${s.finish_time}</div>
    <table><tr><th></th><th>This visit</th><th>Previous visit</th></tr>
    ${row("Spent", rs(s.spent) + " of " + rs(s.budget), p ? rs(p.spent) : "")}
    ${row("Satisfaction score", s.satisfaction, p?.satisfaction)}
    ${row("First planner used", s.first_planner, p?.first_planner)}
    ${row("Route re-plans", s.replans, p?.replans)}
    ${row("Escalators avoided up front", s.avoided.join(", ") || "none", (p?.avoided || []).join(", ") || "none")}
    ${row("LLM calls / tokens", `${s.llm.calls} / ${s.llm.tokens.toLocaleString()}`, p ? `${p.llm.calls} / ${p.llm.tokens.toLocaleString()}` : "")}
    ${row("Messages (direct / broadcast / request)", `${s.messages.direct} / ${s.messages.broadcast} / ${s.messages.request}`, p ? `${p.messages.direct} / ${p.messages.broadcast} / ${p.messages.request}` : "")}
    </table>
    <h3>Purchased</h3><ul>${Object.entries(s.purchased).map(([k, v]) => `<li>${esc(k)}: ${esc(v)}</li>`).join("")}</ul>
    <h3>Adaptations</h3><ul>${s.adaptations.map((a) => `<li>${esc(a)}</li>`).join("")}</ul>
    <div class="row"><button class="primary" id="btn-next">Start the next visit (uses episodic memory)</button><button id="btn-close">Close</button></div></div>`;
  box.classList.remove("hidden");
  $("#btn-close").onclick = () => box.classList.add("hidden");
  $("#btn-next").onclick = () => $("#btn-start").click();
}

// ------------------------------------------------------------------ Lab
function buildLab() {
  $("#lab-tech").innerHTML = config.techniques.map((t) => `<option value="${t.id}">${t.label}</option>`).join("");
  $("#lab-case").innerHTML = config.cases.map((c) => `<option value="${c.id}">${c.id}: ${esc(c.title)}</option>`).join("");
  $("#btn-lab").onclick = runLab;
  $("#btn-eval").onclick = async () => {
    $("#eval-status").textContent = "Running 280 runs...";
    const r = await fetch("/api/eval", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ provider: "offline", runs: 5 }) });
    renderResults(await r.json());
    $("#eval-status").textContent = "Updated";
  };
}

async function runLab() {
  const out = $("#lab-out");
  out.innerHTML = `<p class="empty">Running...</p>`;
  const body = { technique: $("#lab-tech").value, case: $("#lab-case").value, seed: Number($("#lab-seed").value) };
  const d = await (await fetch("/api/lab", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) })).json();
  const r = d.result, s = d.score;
  const caseInfo = config.cases.find((c) => c.id === body.case);
  out.innerHTML = `<p class="hint">${esc(caseInfo.challenge)}</p>
    <div class="score-line"><span>Feasible: <b>${s.valid ? "yes" : "no"}</b></span><span>Optimality: <b>${(s.ratio * 100).toFixed(1)}%</b></span><span>Correct: <b>${s.correct ? "yes" : "no"}</b></span><span>Total: <b>${rs(s.total)}</b></span></div>
    <div class="score-line"><span>${r.llm_calls} LLM calls</span><span>${r.tool_calls} tool calls</span><span>${r.steps} steps</span><span>${r.tokens.toLocaleString()} tokens</span><span>${r.model_latency_s}s model time</span></div>
    ${s.issues.length ? `<ul>${s.issues.map((i) => `<li>${esc(i.msg)}</li>`).join("")}</ul>` : ""}
    <section class="trace"><header>${esc(d.label)} plan</header>${planTable(r.plan_view)}</section>
    <section class="trace"><header>Exact optimum (ground truth)</header>${planTable(d.optimal.plan_view || [])}</section>
    <section class="trace"><header>Trace</header><ol>${r.trace.map((e) => `<li class="${e.kind}">${esc(e.text)}</li>`).join("")}</ol></section>
    <details><summary>${d.prompts.length} prompts sent</summary>${d.prompts.map((p) => `<h5>${esc(p.task)}</h5><pre>${esc(p.prompt)}</pre><pre>${esc(p.response)}</pre>`).join("")}</details>`;
}

async function loadResults() {
  const r = await fetch("/api/results?provider=offline");
  if (r.ok) renderResults(await r.json());
  else $("#results").innerHTML = `<p class="empty">No evaluation yet. Press "Re-run evaluation".</p>`;
}

let charts = [];
function renderResults(d) {
  charts.forEach((c) => c.destroy()); charts = [];
  const sm = d.summary;
  const box = $("#results");
  box.innerHTML = `<p class="hint">${esc(d.provider)} provider, ${d.runs} runs per case, generated ${esc(d.generated)}. Correct = feasible and at least 97% of the exact optimum.</p>
   <table class="cmp"><tr><th>Technique</th><th>Correct %</th><th>Feasible %</th><th>Optimal %</th><th>Consistent %</th><th>Time s</th><th>Steps</th><th>Tokens</th></tr>
   ${sm.map((s) => `<tr><td>${esc(s.label)}</td><td>${s.correctness}</td><td>${s.validity}</td><td>${s.optimality}</td><td>${s.consistency}</td><td>${s.exec_s}</td><td>${s.steps}</td><td>${s.tokens.toLocaleString()}</td></tr>`).join("")}</table>
   <div class="chart-box"><canvas id="ch1" height="220"></canvas></div>
   <div class="chart-box"><canvas id="ch2" height="200"></canvas></div>
   <h4>Zero-shot vs few-shot request understanding</h4>
   <table class="cmp"><tr><th>Mode</th><th>Needs</th><th>Budget</th><th>Party</th><th>Fully correct</th><th>Tokens</th></tr>
   ${["zero_shot", "few_shot"].map((m) => { const i = d.intent[m]; return `<tr><td>${m.replace("_", "-")}</td><td>${i.needs}</td><td>${i.budget}</td><td>${i.party}</td><td>${i.all}</td><td>${i.avg_tokens}</td></tr>`; }).join("")}</table>`;
  const labels = sm.map((s) => s.label.replace(" (zero-shot)", "").replace("CoT + Self-Consistency", "CoT+SC"));
  Chart.defaults.color = "#a9acd6"; Chart.defaults.font.family = "Figtree";
  charts.push(new Chart($("#ch1"), { type: "bar", data: { labels, datasets: [
    { label: "Correct %", data: sm.map((s) => s.correctness), backgroundColor: "#f0b54a" },
    { label: "Consistent %", data: sm.map((s) => s.consistency), backgroundColor: "#7da04a" }] },
    options: { plugins: { title: { display: true, text: "Quality" } }, scales: { y: { max: 100 } } } }));
  charts.push(new Chart($("#ch2"), { type: "bar", data: { labels, datasets: [
    { label: "Execution time (s)", data: sm.map((s) => s.exec_s), backgroundColor: "#d23c77", yAxisID: "y" },
    { label: "Tokens / 1000", data: sm.map((s) => s.tokens / 1000), backgroundColor: "#5b8def", yAxisID: "y" }] },
    options: { plugins: { title: { display: true, text: "Cost" } } } }));
}
