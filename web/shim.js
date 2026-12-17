// Browser build: runs the Python agents inside the page with Pyodide, so no server is needed.
// It answers the game's /api/... requests and its /ws socket locally (see web/web_bridge.py).
(() => {
  const CFG = window.EMPORIUM_WEB || { pyodide: ["pyodide/"] };
  const here = new URL(".", document.baseURI);
  const realFetch = window.fetch.bind(window);
  const RealWS = window.WebSocket;
  const say = (t) => { const el = document.getElementById("load-line"); if (el) el.textContent = t; };
  let store = null;
  try { store = window.localStorage.getItem("emporium-episodes"); } catch (e) { /* storage blocked */ }

  const ready = (async () => {
    say("Starting the agents in your browser (first load takes a few seconds)...");
    let py = null, lastErr = null;
    for (const b of [].concat(CFG.pyodide)) {       // first copy that loads wins
      try {
        const base = new URL(b, here).href;
        const { loadPyodide } = await import(base + "pyodide.mjs");
        py = await loadPyodide({ indexURL: base });
        break;
      } catch (e) { lastErr = e; console.warn("Pyodide not loaded from", b, e); }
    }
    if (!py) throw lastErr || new Error("Pyodide did not load");
    say("Loading the agents' code...");
    const files = await (await realFetch(new URL("py/app.json", here))).json();
    for (const [path, text] of Object.entries(files)) {
      const full = "/app/" + path;
      py.FS.mkdirTree(full.slice(0, full.lastIndexOf("/")));
      py.FS.writeFile(full, text);
    }
    py.runPython("import sys; sys.path.insert(0, '/app')");
    const bridge = py.pyimport("web_bridge");
    bridge.boot(store);
    say("Building the mall...");
    return bridge;
  })();
  ready.catch((e) => { say("Could not start the agents in this browser: " + e.message); console.error(e); });

  window.fetch = async (input, init = {}) => {
    const url = input instanceof Request ? input.url : String(input);
    if (!url.startsWith("/api/")) return realFetch(input, init);
    const bridge = await ready;
    const u = new URL(url, location.href);
    await new Promise((r) => setTimeout(r, 0)); // let the page paint "Running..." first
    const out = JSON.parse(bridge.http(init.method || "GET", u.pathname, u.search.slice(1), init.body || ""));
    return new Response(JSON.stringify(out.body), { status: out.status, headers: { "Content-Type": "application/json" } });
  };

  class LocalSocket {
    constructor() {
      this.readyState = 0;
      ready.then((bridge) => {
        this.bridge = bridge;
        window.__emporiumEmit = (s) => this.onmessage && this.onmessage({ data: s });
        bridge.connect();
        this.readyState = 1;
        this.onopen && this.onopen({});
      });
    }
    send(s) { if (this.bridge) this.bridge.command(s); }
    close() { this.readyState = 3; }
  }
  window.WebSocket = function (url, protocols) {
    return /\/ws$/.test(String(url)) ? new LocalSocket() : new RealWS(url, protocols);
  };
})();
