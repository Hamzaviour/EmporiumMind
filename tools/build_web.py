"""Build the browser-only version of Emporium Mind into site/ (a static folder you can host anywhere,
for example Vercel, Netlify or GitHub Pages).

The agents run inside the page with Pyodide (Python compiled to WebAssembly), on the offline LLM,
so the site needs no server and no API key.

    npm install                    (downloads Pyodide into node_modules/pyodide)
    python tools/build_web.py      (writes site/)
    python -m http.server -d site  (then open http://localhost:8000)
"""

from __future__ import annotations

import argparse
import base64
import json
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FRONT = ROOT / "frontend"
BROWSER_SKIP = {"backend/main.py", "backend/llm/gemini.py"}  # server-only
PYODIDE_FILES = ["pyodide.mjs", "pyodide.asm.mjs", "pyodide.asm.wasm", "python_stdlib.zip", "pyodide-lock.json"]
SKIP_DIRS = {"models_raw"}
PYODIDE_VERSION = "314.0.8"
# --cdn: load the libraries from public CDNs instead of shipping copies (smaller upload)
CDN_PYODIDE = [f"https://cdn.jsdelivr.net/pyodide/v{PYODIDE_VERSION}/full/",
               f"https://cdn.jsdelivr.net/npm/pyodide@{PYODIDE_VERSION}/",
               "https://cdn.jsdelivr.net/pyodide/v0.27.7/full/"]
THREE = "https://cdn.jsdelivr.net/npm/three@0.160.0/"
CDN_IMPORTMAP = {
    "three": THREE + "build/three.module.js",
    "three/addons/OrbitControls.js": THREE + "examples/jsm/controls/OrbitControls.js",
    "three/addons/CSS2DRenderer.js": THREE + "examples/jsm/renderers/CSS2DRenderer.js",
    "three/addons/loaders/GLTFLoader.js": THREE + "examples/jsm/loaders/GLTFLoader.js",
}
CDN_CHART = "https://cdn.jsdelivr.net/npm/chart.js@4.4.1/dist/chart.umd.js"

# Some static hosts only serve common file types, so --cdn also ships each .glb model as JSON
# ({"glb": "<base64>"}) and people.js decodes it in the browser.
MODEL_JSON_LOADER = """async function loadModel(id) {
  if (!(id in cache)) cache[id] = (async () => {
    const r = await fetch(`./assets/models/${id}.glb.json`);
    if (!r.ok) return null;
    const bin = Uint8Array.from(atob((await r.json()).glb), (c) => c.charCodeAt(0)).buffer;
    const keep = window.createImageBitmap;
    window.createImageBitmap = undefined;      // load textures through <img> (blob: URLs)
    try { return await new Promise((ok, bad) => loader.parse(bin, "./", ok, bad)); }
    finally { window.createImageBitmap = keep; }
  })().catch(() => null);
  return cache[id];
}"""


def models_as_json(out: Path):
    for glb in sorted((out / "assets" / "models").glob("*.glb")):
        data = base64.b64encode(glb.read_bytes()).decode("ascii")
        (glb.parent / (glb.name + ".json")).write_text(json.dumps({"glb": data}), encoding="ascii")
        glb.unlink()
    people = out / "js" / "people.js"
    text = people.read_text(encoding="utf-8")
    start = text.index("async function loadModel(id) {")
    end = text.index("\n}\n", start) + 2
    people.write_text(text[:start] + MODEL_JSON_LOADER + text[end:], encoding="utf-8")


def rewrite(text: str) -> str:
    return text.replace('"/static/', '"./').replace("'/static/", "'./").replace("`/static/", "`./").replace("(/static/", "(./")


def build(out: Path, pyodide_dir: Path | None, cdn: bool = False):
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)

    for src in FRONT.rglob("*"):
        rel = src.relative_to(FRONT)
        if src.is_dir() or SKIP_DIRS & set(rel.parts):
            continue
        if cdn and (rel.parts[0] == "vendor" or rel.name == "scene.js"):   # scene.js is the old, unused view
            continue
        dst = out / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        if src.suffix in (".html", ".js", ".css") and "vendor" not in rel.parts:
            dst.write_text(rewrite(src.read_text(encoding="utf-8")), encoding="utf-8")
        else:
            shutil.copy2(src, dst)

    index = out / "index.html"
    html = index.read_text(encoding="utf-8")
    bases = CDN_PYODIDE if cdn else ["pyodide/"]
    shim = f'<script>window.EMPORIUM_WEB = {{ pyodide: {json.dumps(bases)} }};</script>\n<script src="./web/shim.js"></script>\n'
    if cdn:
        start, end = html.index('<script type="importmap">'), html.index("</script>", html.index('<script type="importmap">'))
        html = html[:start] + '<script type="importmap">\n' + json.dumps({"imports": CDN_IMPORTMAP}, indent=1) + "\n" + html[end:]
        html = html.replace('<script src="./vendor/chart.umd.js"></script>', f'<script src="{CDN_CHART}"></script>')
    html = html.replace('<script type="module" src="./js/main.js">', shim + '<script type="module" src="./js/main.js">', 1)
    index.write_text(html, encoding="utf-8")

    (out / "web").mkdir()
    shutil.copy2(ROOT / "web" / "shim.js", out / "web" / "shim.js")

    (out / "py").mkdir()
    files = {}
    for f in sorted((ROOT / "backend").rglob("*.py")):
        rel = f.relative_to(ROOT).as_posix()
        if rel in BROWSER_SKIP:
            continue
        files[rel] = f.read_text(encoding="utf-8")
    files["web_bridge.py"] = (ROOT / "web" / "web_bridge.py").read_text(encoding="utf-8")
    for extra in ("memory_store/episodes.json", "results/eval_offline.json"):
        if (ROOT / extra).exists():
            files[extra] = (ROOT / extra).read_text(encoding="utf-8")
    (out / "py" / "app.json").write_text(json.dumps(files, ensure_ascii=False), encoding="utf-8")

    if cdn:
        models_as_json(out)

    if not cdn:
        (out / "pyodide").mkdir()
        for name in PYODIDE_FILES:
            shutil.copy2(pyodide_dir / name, out / "pyodide" / name)

    size = sum(f.stat().st_size for f in out.rglob("*") if f.is_file())
    print(f"Built {out} ({size / 1e6:.1f} MB, {sum(1 for f in out.rglob('*') if f.is_file())} files)")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ROOT / "site"))
    ap.add_argument("--pyodide-dir", default=str(ROOT / "node_modules" / "pyodide"))
    ap.add_argument("--cdn", action="store_true", help="load Pyodide, three.js and Chart.js from CDNs")
    a = ap.parse_args()
    pdir = Path(a.pyodide_dir)
    if not a.cdn and not (pdir / "pyodide.mjs").exists():
        raise SystemExit(f"Pyodide not found in {pdir}. Run `npm install` first (or pass --pyodide-dir, or use --cdn).")
    build(Path(a.out), pdir, a.cdn)
