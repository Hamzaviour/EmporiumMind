// Playable third-person Emporium Mall. You are Hamza, out with the family on chaand raat.
// Walk the real four-level layout (WASD / arrows, Shift to run, drag to look, wheel to zoom), ride the
// escalators (E up, Q down) and the glass lift (0-3), and follow the agents' plan. Agents are 3D
// look-alikes: Rida (Concierge) and Rameen (Navigator) walk with you; Abdullah (Planner), Sir Zeeshan
// (Critic), the Treasurer, the Deal Scout and Mall Ops work from the concierge desk on Level 0.
import * as THREE from "three";
import { OrbitControls } from "three/addons/OrbitControls.js";
import { CSS2DRenderer, CSS2DObject } from "three/addons/CSS2DRenderer.js";
import { makePerson, portraitOf } from "./people.js";
import { PEOPLE } from "./avatars.js";

export const FH = 7;
const ATRIUM = { rx: 48, rz: 7 };
const FOOT = { x: 98, z: 35 };
const CORR = { x: 69.5, z: 13.4 };
const BRIDGES = [-27, 0, 27];
const ESC = [{ id: "E1", x: -66 }, { id: "E2", x: 66 }];
const LANE = 1.6, ESC_Z = 9;
const PERSON_H = 2.9;

export const AGENTS = {
  shopper:   { name: "Hamza", role: "You: head of the family, 5 shoppers on chaand raat", color: "#c0399f", person: "hamza" },
  concierge: { name: "Rida", role: "Concierge: understands requests, ReAct repairs", color: "#1aa37a", person: "rida" },
  navigator: { name: "Rameen", role: "Navigator: Tree-of-Thought routes, re-routes on outages", color: "#e08a1e", person: "rameen" },
  planner:   { name: "Abdullah", role: "Budget Planner: IO, CoT, self-consistency, ToT", color: "#3b6fd8", person: "abdullah" },
  critic:    { name: "Sir Zeeshan", role: "Critic: reflection, verifies plans, writes lessons", color: "#d14b4b", person: "zeeshan" },
  treasurer: { name: "Treasurer", role: "Approves every purchase against the budget ledger", color: "#2f8f86", person: "treasurer" },
  dealscout: { name: "Deal Scout", role: "Watches promotions, ranks the rupees each sale saves", color: "#d65a93", person: "scout" },
  ops:       { name: "Mall Ops", role: "Observes power, crowds and sales; broadcasts alerts", color: "#e0a526", person: "guard" },
};

const rand = (a, b) => a + Math.random() * (b - a);
const pick = (arr) => arr[Math.floor(Math.random() * arr.length)];

export class MallGame {
  constructor(container) {
    this.container = container;
    this.clock = new THREE.Clock();
    this.keys = new Set();
    this.floorGroups = [];
    this.shopMeshes = {};
    this.people = {};          // agent id -> person
    this.followers = [];
    this.npcs = [];
    this.beams = [];
    this.trail = [];
    this.ride = null;          // escalator / lift animation
    this.auto = null;          // autopilot path animation
    this.autopilot = false;
    this.objective = null;
    this.mode = "third";       // third | overview
    this.onArrive = null;
    this.onHint = null;
    this.portraits = {};
    this.escOk = { E1: true, E2: true };
    this.init();
  }

  // ------------------------------------------------------------------ renderer, camera, input
  init() {
    const w = this.container.clientWidth, h = this.container.clientHeight;
    this.renderer = new THREE.WebGLRenderer({ antialias: true, powerPreference: "high-performance" });
    this.renderer.setPixelRatio(Math.min(window.devicePixelRatio, 1.5));
    this.renderer.setSize(w, h);
    this.renderer.outputColorSpace = THREE.SRGBColorSpace;
    this.renderer.toneMapping = THREE.ACESFilmicToneMapping;
    this.renderer.toneMappingExposure = 1.1;
    this.container.appendChild(this.renderer.domElement);
    this.labels = new CSS2DRenderer();
    this.labels.setSize(w, h);
    Object.assign(this.labels.domElement.style, { position: "absolute", top: 0, left: 0, pointerEvents: "none" });
    this.container.appendChild(this.labels.domElement);

    this.scene = new THREE.Scene();
    this.scene.background = new THREE.Color("#10122e");
    this.scene.fog = new THREE.Fog("#10122e", 140, 420);
    this.camera = new THREE.PerspectiveCamera(55, w / h, 0.3, 1200);
    this.camera.position.set(90, 9, -14);
    this.controls = new OrbitControls(this.camera, this.renderer.domElement);
    this.controls.enableDamping = true;
    this.controls.enablePan = false;
    this.controls.minDistance = 5;
    this.controls.maxDistance = 26;
    this.controls.maxPolarAngle = Math.PI * 0.53;
    this.controls.minPolarAngle = Math.PI * 0.12;

    const hemi = new THREE.HemisphereLight("#fff4e0", "#6b5a48", 1.25);
    const sun = new THREE.DirectionalLight("#fff1d6", 1.0); sun.position.set(-40, 120, -60);
    const amb = new THREE.AmbientLight("#ffe2b8", 0.35);
    this.scene.add(hemi, sun, amb);
    this.lightsNormal = [[hemi, 1.25], [sun, 1.0], [amb, 0.35]];
    this.sky();

    window.addEventListener("resize", () => this.resize());
    const typing = (e) => /INPUT|SELECT|TEXTAREA/.test(e.target.tagName);
    window.addEventListener("keydown", (e) => {
      if (typing(e)) return;
      const k = e.key.toLowerCase();
      this.keys.add(k);
      if (["arrowup", "arrowdown", "arrowleft", "arrowright", " "].includes(k)) e.preventDefault();
      if (k === "e") this.tryRide(+1);
      if (k === "q") this.tryRide(-1);
      if (/^[0-3]$/.test(k)) this.tryLift(Number(k));
      if (k === "v") this.setView(this.mode === "third" ? "overview" : "third");
      if (k === "h") { this.player.wave = 1.6; this.people.concierge?.person && (this.people.concierge.person.wave = 1.2); }
    });
    window.addEventListener("keyup", (e) => this.keys.delete(e.key.toLowerCase()));
    window.addEventListener("blur", () => this.keys.clear());
  }

  resize() {
    const w = this.container.clientWidth, h = this.container.clientHeight;
    this.camera.aspect = w / h; this.camera.updateProjectionMatrix();
    this.renderer.setSize(w, h); this.labels.setSize(w, h);
  }

  sky() {
    const g = new THREE.BufferGeometry(), pts = [];
    for (let i = 0; i < 1200; i++) {
      const th = Math.random() * Math.PI * 2, ph = Math.random() * Math.PI * 0.45, r = 600;
      pts.push(r * Math.sin(ph) * Math.cos(th), r * Math.cos(ph) * 0.8 + 40, r * Math.sin(ph) * Math.sin(th));
    }
    g.setAttribute("position", new THREE.Float32BufferAttribute(pts, 3));
    this.scene.add(new THREE.Points(g, new THREE.PointsMaterial({ color: "#ffffff", size: 1.5, sizeAttenuation: false, fog: false })));
    const c = document.createElement("canvas"); c.width = c.height = 256;
    const x = c.getContext("2d");
    x.fillStyle = "#fff3c4"; x.shadowColor = "#ffe08a"; x.shadowBlur = 30;
    x.beginPath(); x.arc(128, 128, 80, 0, Math.PI * 2); x.fill();
    x.globalCompositeOperation = "destination-out"; x.shadowBlur = 0;
    x.beginPath(); x.arc(160, 108, 74, 0, Math.PI * 2); x.fill();
    const moon = new THREE.Sprite(new THREE.SpriteMaterial({ map: new THREE.CanvasTexture(c), transparent: true, fog: false }));
    moon.scale.set(60, 60, 1); moon.position.set(-170, 190, -320);
    this.scene.add(moon);
  }

  // ------------------------------------------------------------------ textures
  canvasTex(w, h, draw, repeat) {
    const c = document.createElement("canvas"); c.width = w; c.height = h;
    draw(c.getContext("2d"), w, h);
    const t = new THREE.CanvasTexture(c);
    t.colorSpace = THREE.SRGBColorSpace; t.anisotropy = 4;
    if (repeat) { t.wrapS = t.wrapT = THREE.RepeatWrapping; t.repeat.set(repeat, repeat); }
    return t;
  }

  marbleTex(base, vein, tile) {
    return this.canvasTex(512, 512, (x, w, h) => {
      x.fillStyle = base; x.fillRect(0, 0, w, h);
      for (let i = 0; i < 26; i++) {
        x.strokeStyle = vein; x.globalAlpha = rand(0.05, 0.16); x.lineWidth = rand(0.6, 2.2);
        x.beginPath(); let px = rand(0, w), py = rand(0, h); x.moveTo(px, py);
        for (let k = 0; k < 6; k++) { px += rand(-90, 90); py += rand(-90, 90); x.lineTo(px, py); }
        x.stroke();
      }
      x.globalAlpha = 0.5; x.strokeStyle = tile; x.lineWidth = 2;
      for (let i = 0; i <= 2; i++) { x.beginPath(); x.moveTo(i * w / 2, 0); x.lineTo(i * w / 2, h); x.stroke(); x.beginPath(); x.moveTo(0, i * h / 2); x.lineTo(w, i * h / 2); x.stroke(); }
      x.globalAlpha = 1;
    }, 0.08);
  }

  fasciaTex(shop) {
    const W = 1024, Hh = 192;
    const tex = this.canvasTex(W, Hh, (x) => this.drawFascia(x, W, Hh, shop, null));
    const img = new Image();
    img.onload = () => { this.drawFascia(tex.image.getContext("2d"), W, Hh, shop, img); tex.needsUpdate = true; };
    img.src = `/static/assets/logos/${shop.id}.png`;
    return tex;
  }

  drawFascia(x, W, Hh, shop, img) {
    x.clearRect(0, 0, W, Hh);
    x.fillStyle = shop.color; x.fillRect(0, 0, W, Hh);
    x.fillStyle = "rgba(255,255,255,0.08)"; x.fillRect(0, 0, W, 10);
    if (img && img.width) {
      // logo on a soft light plate so dark and light logos both read
      const maxW = W * 0.62, maxH = Hh * 0.74;
      const s = Math.min(maxW / img.width, maxH / img.height);
      const lw = img.width * s, lh = img.height * s;
      const px = 24, py = 14;
      x.fillStyle = "rgba(255,255,255,0.92)";
      const rx = (W - lw) / 2 - px, ry = (Hh - lh) / 2 - py;
      x.beginPath(); x.roundRect(rx, ry, lw + px * 2, lh + py * 2, 16); x.fill();
      x.drawImage(img, (W - lw) / 2, (Hh - lh) / 2, lw, lh);
    } else {
      x.fillStyle = shop.sign || "#fff";
      let size = 96; x.font = `800 ${size}px Figtree, sans-serif`;
      while (x.measureText(shop.name).width > W - 60 && size > 30) { size -= 4; x.font = `800 ${size}px Figtree, sans-serif`; }
      x.textAlign = "center"; x.textBaseline = "middle"; x.fillText(shop.name, W / 2, Hh / 2 + 4);
    }
  }

  textTex(text, bg, fg, w = 512, h = 128) {
    return this.canvasTex(w, h, (x) => {
      x.fillStyle = bg; x.fillRect(0, 0, w, h); x.fillStyle = fg;
      let size = h * 0.55; x.font = `800 ${size}px Figtree, sans-serif`;
      while (x.measureText(text).width > w - 30 && size > 14) { size -= 3; x.font = `800 ${size}px Figtree, sans-serif`; }
      x.textAlign = "center"; x.textBaseline = "middle"; x.fillText(text, w / 2, h / 2 + 3);
    });
  }

  label(text, color, cls = "label3d") {
    const d = document.createElement("div"); d.className = cls; d.textContent = text; d.style.setProperty("--c", color);
    return new CSS2DObject(d);
  }

  // ------------------------------------------------------------------ mall
  async build(mall) {
    this.mall = mall;
    this.nFloors = mall.floors.length;
    this.roofY = this.nFloors * FH;
    this.anchors = {};
    mall.shops.forEach((s) => { if (s.side === "W" || s.side === "E") this.anchors[`${s.floor}${s.side}`] = s; });
    this.mats = {
      floor: new THREE.MeshStandardMaterial({ map: this.marbleTex("#efe8da", "#8b7f6a", "#d8ccb6"), roughness: 0.22, metalness: 0.05 }),
      floorG: new THREE.MeshStandardMaterial({ map: this.marbleTex("#e6dccb", "#6f604c", "#c9b99e"), roughness: 0.2, metalness: 0.05 }),
      ceiling: new THREE.MeshStandardMaterial({ color: "#f6f1e7", roughness: 0.9 }),
      edge: new THREE.MeshStandardMaterial({ color: "#ffffff", roughness: 0.4 }),
      glass: new THREE.MeshPhysicalMaterial({ color: "#cfe9ff", transparent: true, opacity: 0.18, roughness: 0.05, side: THREE.DoubleSide, depthWrite: false }),
      steel: new THREE.MeshStandardMaterial({ color: "#c7ccd6", metalness: 0.8, roughness: 0.25 }),
      rail: new THREE.MeshStandardMaterial({ color: "#1d1d22", roughness: 0.5 }),
      wall: new THREE.MeshStandardMaterial({ color: "#2b2d52", roughness: 0.85 }),
      hoarding: new THREE.MeshStandardMaterial({ color: "#d8cfbf", roughness: 0.8 }),
      lamp: new THREE.MeshBasicMaterial({ color: "#fff6dd" }),
    };
    for (const fl of mall.floors) this.buildFloor(fl);
    this.buildRoofAndShell();
    mall.shops.forEach((s) => this.buildShop(s));
    this.buildEmptyUnits(mall);
    this.buildEscalators();
    this.buildLift();
    this.buildFountain();
    this.buildDesk();
    this.buildBazaar();
    this.buildMarker();
    await this.buildPeople();
    this.buildCrowd();
  }

  slabShape(f, withHoles) {
    const s = new THREE.Shape();
    s.moveTo(-FOOT.x, -FOOT.z); s.lineTo(FOOT.x, -FOOT.z); s.lineTo(FOOT.x, FOOT.z); s.lineTo(-FOOT.x, FOOT.z); s.lineTo(-FOOT.x, -FOOT.z);
    if (withHoles) {
      const a = new THREE.Path(); a.absellipse(0, 0, ATRIUM.rx, ATRIUM.rz, 0, Math.PI * 2, false); s.holes.push(a);
      for (const e of ESC) {
        const h = new THREE.Path(), x0 = e.x - 3.4, x1 = e.x + 3.4;
        h.moveTo(x0, -ESC_Z); h.lineTo(x0, ESC_Z); h.lineTo(x1, ESC_Z); h.lineTo(x1, -ESC_Z); h.lineTo(x0, -ESC_Z);
        s.holes.push(h);
      }
    }
    return s;
  }

  buildFloor(fl) {
    const f = fl.id, y = f * FH;
    const grp = new THREE.Group(); grp.userData.floor = f;
    const geo = new THREE.ExtrudeGeometry(this.slabShape(f, f > 0), { depth: 0.6, bevelEnabled: false });
    const slab = new THREE.Mesh(geo, [f === 0 ? this.mats.floorG : this.mats.floor, this.mats.edge]);
    slab.rotation.x = Math.PI / 2; slab.position.y = y;
    grp.add(slab);
    if (f > 0) {
      // ceiling of the floor below: downlights in two rows along the corridors
      const lamps = new THREE.InstancedMesh(new THREE.CircleGeometry(0.45, 14), this.mats.lamp, 64);
      const m = new THREE.Matrix4(), r = new THREE.Matrix4().makeRotationX(Math.PI / 2);
      let i = 0;
      for (let x = -64; x <= 64 && i < 64; x += 8) for (const z of [-11, 11]) { m.makeTranslation(x, y - 0.62, z).multiply(r); lamps.setMatrixAt(i++, m); }
      lamps.count = i; grp.add(lamps);
      // atrium edge: white fascia band, glass balustrade, black handrail
      const band = new THREE.Mesh(new THREE.CylinderGeometry(1, 1, 0.9, 120, 1, true), this.mats.edge);
      band.scale.set(ATRIUM.rx, 1, ATRIUM.rz); band.position.y = y - 0.15; grp.add(band);
      const ring = new THREE.Mesh(new THREE.CylinderGeometry(1, 1, 1.2, 120, 1, true), this.mats.glass);
      ring.scale.set(ATRIUM.rx, 1, ATRIUM.rz); ring.position.y = y + 0.6; grp.add(ring);
      const rail = new THREE.Mesh(new THREE.TorusGeometry(1, 0.012, 6, 160), this.mats.rail);
      rail.rotation.x = Math.PI / 2; rail.scale.set(ATRIUM.rx, ATRIUM.rz, 4); rail.position.y = y + 1.22; grp.add(rail);
      for (const bx of BRIDGES) this.bridge(grp, bx, y);
      grp.add(this.fairyLights(y + 1.5, f));
    }
    const lab = this.label(`${fl.name}`, "#f0b54a", "label3d floor-tag");
    lab.position.set(FOOT.x - 30, y + 6.2, 0); grp.add(lab);
    this.scene.add(grp);
    this.floorGroups[f] = grp;
  }

  bridge(grp, bx, y) {
    const len = ATRIUM.rz * 2 + 1.2;
    const deck = new THREE.Mesh(new THREE.BoxGeometry(5.4, 0.6, len), [this.mats.edge, this.mats.edge, this.mats.floor, this.mats.ceiling, this.mats.edge, this.mats.edge]);
    deck.position.set(bx, y - 0.3, 0); grp.add(deck);
    for (const s of [-1, 1]) {
      const g = new THREE.Mesh(new THREE.PlaneGeometry(len, 1.2), this.mats.glass);
      g.rotation.y = Math.PI / 2; g.position.set(bx + s * 2.7, y + 0.6, 0); grp.add(g);
      const r = new THREE.Mesh(new THREE.BoxGeometry(0.1, 0.1, len), this.mats.rail);
      r.position.set(bx + s * 2.7, y + 1.22, 0); grp.add(r);
    }
  }

  fairyLights(y, f) {
    const pts = [], cols = [];
    const palette = ["#f0b54a", "#ff7fb0", "#9fe870", "#fff1c9"].map((c) => new THREE.Color(c));
    for (let i = 0; i < 220; i++) {
      const a = (i / 220) * Math.PI * 2;
      pts.push(Math.cos(a) * (ATRIUM.rx + 0.2), y + Math.sin(i * 1.7) * 0.2, Math.sin(a) * (ATRIUM.rz + 0.2));
      const c = palette[(i + f) % 4]; cols.push(c.r, c.g, c.b);
    }
    const g = new THREE.BufferGeometry();
    g.setAttribute("position", new THREE.Float32BufferAttribute(pts, 3));
    g.setAttribute("color", new THREE.Float32BufferAttribute(cols, 3));
    const p = new THREE.Points(g, new THREE.PointsMaterial({ size: 0.45, vertexColors: true, transparent: true }));
    p.userData.twinkle = true;
    return p;
  }

  buildRoofAndShell() {
    const y = this.roofY;
    const roof = new THREE.Mesh(new THREE.ExtrudeGeometry(this.roofShape(), { depth: 0.6, bevelEnabled: false }), this.mats.ceiling);
    roof.rotation.x = Math.PI / 2; roof.position.y = y;
    // glazed barrel-vault skylight over the atrium with steel ribs
    const vault = new THREE.Mesh(new THREE.CylinderGeometry(ATRIUM.rz + 1, ATRIUM.rz + 1, ATRIUM.rx * 2 + 4, 40, 1, true, -Math.PI / 2, Math.PI),
      new THREE.MeshPhysicalMaterial({ color: "#a9d4ff", transparent: true, opacity: 0.22, roughness: 0, side: THREE.DoubleSide, depthWrite: false }));
    vault.rotation.z = Math.PI / 2; vault.position.y = y;
    const ribs = new THREE.Group();
    for (let x = -ATRIUM.rx; x <= ATRIUM.rx; x += 4) {
      const rib = new THREE.Mesh(new THREE.TorusGeometry(ATRIUM.rz + 1, 0.08, 6, 24, Math.PI), this.mats.steel);
      rib.rotation.y = Math.PI / 2; rib.position.set(x, y, 0); ribs.add(rib);
    }
    this.roof = new THREE.Group(); this.roof.add(roof, vault, ribs);
    this.scene.add(this.roof);
    // outer shell walls (south wall hides in overview so you can look in)
    this.walls = [];
    const wallH = y + 3;
    const mk = (w, d, x, z) => { const m = new THREE.Mesh(new THREE.BoxGeometry(w, wallH, d), this.mats.wall); m.position.set(x, wallH / 2 - 0.4, z); this.scene.add(m); this.walls.push(m); return m; };
    mk(FOOT.x * 2, 1, 0, FOOT.z + 0.5);
    this.southWall = mk(FOOT.x * 2, 1, 0, -FOOT.z - 0.5);
    mk(1, FOOT.z * 2, -FOOT.x - 0.5, 0);
    // east wall: glazed main entrance on Abdul Haque Road
    const ew = mk(1, FOOT.z * 2, FOOT.x + 0.5, 0); ew.scale.y = 1;
    const entrance = new THREE.Mesh(new THREE.PlaneGeometry(24, 6), new THREE.MeshStandardMaterial({ color: "#ffe7b0", emissive: "#ffcf7a", emissiveIntensity: 0.7, transparent: true, opacity: 0.85 }));
    entrance.rotation.y = -Math.PI / 2; entrance.position.set(FOOT.x - 0.05, 3.6, 0); this.scene.add(entrance);
    const sign = new THREE.Mesh(new THREE.PlaneGeometry(40, 6.5), new THREE.MeshBasicMaterial({ map: this.textTex("EMPORIUM", "#1d1f4d", "#f0b54a", 1024, 160), side: THREE.DoubleSide }));
    sign.rotation.y = Math.PI / 2; sign.position.set(FOOT.x + 1.2, y - 2, 0); this.scene.add(sign);
    const inside = new THREE.Mesh(new THREE.PlaneGeometry(30, 3.2), new THREE.MeshBasicMaterial({ map: this.textTex("Welcome to Emporium Mall, Johar Town", "#1d1f4d", "#f6e7c1", 1024, 110) }));
    inside.rotation.y = -Math.PI / 2; inside.position.set(FOOT.x - 0.1, 6.4, 0); this.scene.add(inside);
    const plaza = new THREE.Mesh(new THREE.PlaneGeometry(800, 800), new THREE.MeshStandardMaterial({ color: "#1b1d3e", roughness: 1 }));
    plaza.rotation.x = -Math.PI / 2; plaza.position.y = -0.05; this.scene.add(plaza);
  }

  roofShape() {
    const s = this.slabShape(0, false);
    const a = new THREE.Path(); a.absellipse(0, 0, ATRIUM.rx, ATRIUM.rz, 0, Math.PI * 2, false); s.holes.push(a);
    return s;
  }

  buildShop(s) {
    const y = s.floor * FH, grp = this.floorGroups[s.floor], b = s.box;
    const hgt = FH - 0.6;
    const isAnchor = s.side === "W" || s.side === "E";
    let fx, fz, rot, frontW;
    if (s.side === "N") { fx = b.x; fz = b.z - b.d / 2; rot = Math.PI; frontW = b.w; }
    else if (s.side === "S") { fx = b.x; fz = b.z + b.d / 2; rot = 0; frontW = b.w; }
    else if (s.side === "W") { fx = b.x + b.w / 2; fz = 0; rot = Math.PI / 2; frontW = 2 * CORR.z; }
    else { fx = b.x - b.w / 2; fz = 0; rot = -Math.PI / 2; frontW = 2 * CORR.z; }
    const g = new THREE.Group(); g.position.set(fx, y, fz); g.rotation.y = rot; grp.add(g);
    const tint = new THREE.Color(s.color).lerp(new THREE.Color("#fff3dc"), 0.55);
    if (s.category === "food_court") {
      this.foodCourt(g, b);
    } else {
      // interior box seen through the glass: warm lit back wall in brand tint
      const depth = isAnchor ? 12 : b.d - 1;
      const room = new THREE.Mesh(new THREE.BoxGeometry(frontW - 0.8, hgt, depth), new THREE.MeshStandardMaterial({ color: tint, emissive: tint, emissiveIntensity: 0.25, side: THREE.BackSide, roughness: 0.9 }));
      room.position.set(0, hgt / 2 + 0.6, -depth / 2 - 0.2); g.add(room);
      // racks / shelves inside
      const rackM = new THREE.MeshStandardMaterial({ color: new THREE.Color(s.color).lerp(new THREE.Color("#333"), 0.3), roughness: 0.6 });
      for (let i = -1; i <= 1; i++) {
        const r = new THREE.Mesh(new THREE.BoxGeometry(frontW * 0.18, 1.6, 2.2), rackM);
        r.position.set(i * frontW * 0.28, 1.4, -depth * 0.45); g.add(r);
      }
      const glass = new THREE.Mesh(new THREE.PlaneGeometry(frontW - 1, 4.2), new THREE.MeshPhysicalMaterial({ color: "#e8f4ff", transparent: true, opacity: 0.2, roughness: 0.05, depthWrite: false }));
      glass.position.set(0, 2.7, 0.02); g.add(glass);
      // pillars between units
      for (const sx of [-1, 1]) { const p = new THREE.Mesh(new THREE.BoxGeometry(0.6, hgt, 0.8), this.mats.edge); p.position.set(sx * (frontW / 2 - 0.3), hgt / 2 + 0.6, 0); g.add(p); }
    }
    const fascia = new THREE.Mesh(new THREE.PlaneGeometry(isAnchor ? 20 : frontW - 1.4, isAnchor ? 3.6 : 2.4), new THREE.MeshBasicMaterial({ map: this.fasciaTex(s) }));
    fascia.position.set(0, isAnchor ? 6.0 - 0.6 : 5.6, 0.06); g.add(fascia);
    const glow = new THREE.Mesh(new THREE.PlaneGeometry(frontW - 1, 0.25), new THREE.MeshBasicMaterial({ color: "#ffe3a8" }));
    glow.position.set(0, 4.55, 0.05); g.add(glow);
    const door = new THREE.Vector3(s.door[0], y, s.door[1]);
    this.shopMeshes[s.id] = { group: g, fascia, glow, shop: s, door };
  }

  foodCourt(g, b) {
    // open seating hall (the real one seats about 3,000): tables and stools, counters at the back
    const table = new THREE.InstancedMesh(new THREE.CylinderGeometry(0.8, 0.8, 0.12, 14), new THREE.MeshStandardMaterial({ color: "#f3efe6" }), 24);
    const stool = new THREE.InstancedMesh(new THREE.CylinderGeometry(0.28, 0.28, 0.75, 8), new THREE.MeshStandardMaterial({ color: "#c58b3a" }), 96);
    const m = new THREE.Matrix4(); let i = 0, j = 0;
    for (let gx = 0; gx < 3; gx++) for (let gz = 0; gz < 8; gz++) {
      const x = -4.5 + gx * 4.5, z = -2 - gz * 2.3;
      m.makeTranslation(x, 1.45, z); table.setMatrixAt(i++, m);
      for (const [dx, dz] of [[1.1, 0], [-1.1, 0]]) { m.makeTranslation(x + dx, 0.95, z + dz); stool.setMatrixAt(j++, m); }
    }
    table.count = i; stool.count = j; g.add(table, stool);
    const counter = new THREE.Mesh(new THREE.BoxGeometry(14, 2.4, 1.6), new THREE.MeshStandardMaterial({ color: "#7a4a1d", emissive: "#3a1d00", emissiveIntensity: 0.4 }));
    counter.position.set(0, 1.8, -19); g.add(counter);
  }

  buildEmptyUnits(mall) {
    // Level 3 is only partly let: hoardings on the empty units ("coming soon")
    const used = new Set(mall.shops.filter((s) => s.floor === 3).map((s) => `${s.side}${s.slot}`));
    const tex = this.textTex("Coming soon", "#d8cfbf", "#8a7f6c", 512, 96);
    for (const side of ["N", "S"]) for (let i = 0; i < mall.slot_x.length; i++) {
      if (used.has(`${side}${i}`)) continue;
      const x = mall.slot_x[i], z = side === "N" ? CORR.z + 0.6 : -CORR.z - 0.6;
      const h = new THREE.Mesh(new THREE.BoxGeometry(15.4, FH - 0.6, 0.4), [this.mats.hoarding, this.mats.hoarding, this.mats.hoarding, this.mats.hoarding, new THREE.MeshStandardMaterial({ map: tex }), new THREE.MeshStandardMaterial({ map: tex })]);
      h.position.set(x, 3 * FH + (FH - 0.6) / 2 + 0.6, z); this.floorGroups[3].add(h);
    }
  }

  buildEscalators() {
    this.escParts = { E1: [], E2: [] };
    const L = Math.hypot(2 * ESC_Z, FH), ang = Math.atan2(FH, 2 * ESC_Z);
    const stepTex = this.canvasTex(64, 256, (x, w, h) => {
      x.fillStyle = "#5c616b"; x.fillRect(0, 0, w, h);
      x.fillStyle = "#2c2f35"; for (let i = 0; i < 16; i++) x.fillRect(0, i * 16, w, 3);
      x.fillStyle = "#f0c040"; x.fillRect(0, 0, 4, h); x.fillRect(w - 4, 0, 4, h);
    });
    stepTex.wrapS = stepTex.wrapT = THREE.RepeatWrapping; stepTex.repeat.set(1, 6);
    for (const e of ESC) {
      for (let f = 0; f < this.nFloors - 1; f++) {
        const y0 = f * FH;
        for (const lane of [-1, 1]) {                       // -1: up (inner), +1: down (outer)
          const x = e.x + lane * LANE * Math.sign(e.x);
          const grp = new THREE.Group();
          grp.position.set(x, y0 + FH / 2, 0); grp.rotation.x = -ang;
          const t = stepTex.clone(); t.needsUpdate = true;
          const steps = new THREE.Mesh(new THREE.PlaneGeometry(2.2, L), new THREE.MeshStandardMaterial({ map: t, roughness: 0.6, metalness: 0.4 }));
          steps.rotation.x = -Math.PI / 2; steps.position.y = 0.05; grp.add(steps);
          const truss = new THREE.Mesh(new THREE.BoxGeometry(2.8, 1.1, L), this.mats.steel); truss.position.y = -0.55; grp.add(truss);
          for (const s of [-1, 1]) {
            const g = new THREE.Mesh(new THREE.PlaneGeometry(L, 1.0), this.mats.glass);
            g.rotation.y = Math.PI / 2; g.position.set(s * 1.25, 0.55, 0); grp.add(g);
            const hr = new THREE.Mesh(new THREE.BoxGeometry(0.12, 0.1, L + 0.6), this.mats.rail);
            hr.position.set(s * 1.25, 1.08, 0); grp.add(hr);
          }
          this.scene.add(grp);
          this.escParts[e.id].push({ steps: t, dir: -lane, mat: steps.material });
        }
      }
      const tag = this.label(`Escalator ${e.id}`, "#c9ccd6"); tag.position.set(e.x, 4.4, -ESC_Z - 1); this.scene.add(tag);
    }
  }

  buildLift() {
    const shaft = new THREE.Mesh(new THREE.CylinderGeometry(2.4, 2.4, this.roofY + 2, 32, 1, true), this.mats.glass);
    shaft.position.set(0, (this.roofY + 2) / 2, 0);
    const frame = new THREE.Group();
    for (let i = 0; i < 6; i++) {
      const a = (i / 6) * Math.PI * 2;
      const p = new THREE.Mesh(new THREE.BoxGeometry(0.14, this.roofY + 2, 0.14), this.mats.steel);
      p.position.set(Math.cos(a) * 2.4, (this.roofY + 2) / 2, Math.sin(a) * 2.4); frame.add(p);
    }
    this.cab = new THREE.Group();
    const floor = new THREE.Mesh(new THREE.CylinderGeometry(2.1, 2.1, 0.3, 24), this.mats.steel);
    const top = floor.clone(); top.position.y = 3.3;
    const glow = new THREE.Mesh(new THREE.TorusGeometry(2.1, 0.06, 6, 40), new THREE.MeshBasicMaterial({ color: "#f0b54a" }));
    glow.rotation.x = Math.PI / 2; glow.position.y = 3.2;
    this.cab.add(floor, top, glow);
    this.cab.position.set(0, 0.15, 0);
    this.cabTarget = 0;
    this.scene.add(shaft, frame, this.cab);
  }

  buildFountain() {
    const g = new THREE.Group();
    const base = new THREE.Mesh(new THREE.CylinderGeometry(9, 10, 0.8, 48), this.mats.edge); base.position.y = 0.4;
    const water = new THREE.Mesh(new THREE.CylinderGeometry(8.4, 8.4, 0.2, 48), new THREE.MeshStandardMaterial({ color: "#3d7fd6", emissive: "#103060", roughness: 0.1 }));
    water.position.y = 0.85;
    const gold = new THREE.MeshStandardMaterial({ color: "#f0b54a", emissive: "#8a5a00", emissiveIntensity: 0.8, metalness: 0.6, roughness: 0.3 });
    const cres = new THREE.Mesh(new THREE.TorusGeometry(3.4, 0.5, 16, 60, Math.PI * 1.3), gold); cres.position.y = 5.5; cres.rotation.z = -0.4;
    const star = new THREE.Mesh(new THREE.OctahedronGeometry(0.8), gold); star.position.set(1.9, 6, 0);
    g.add(base, water, cres, star); g.position.set(-24, 0, 0);
    this.crescent = cres;
    this.scene.add(g);
    const lab = this.label("Chaand raat display", "#f0b54a"); lab.position.set(-24, 9.5, 0); this.scene.add(lab);
  }

  buildDesk() {
    const desk = new THREE.Mesh(new THREE.CylinderGeometry(5, 5, 1.2, 40, 1, false, Math.PI * 0.3, Math.PI * 1.4),
      new THREE.MeshStandardMaterial({ color: "#2b3070", emissive: "#1a1f66", emissiveIntensity: 0.5, roughness: 0.4 }));
    desk.position.set(22, 0.6, 0); desk.scale.set(1.8, 1, 1);
    const top = new THREE.Mesh(new THREE.CylinderGeometry(5.2, 5.2, 0.12, 40, 1, false, Math.PI * 0.3, Math.PI * 1.4), new THREE.MeshStandardMaterial({ color: "#f3eee3" }));
    top.position.set(22, 1.25, 0); top.scale.set(1.8, 1, 1);
    const sign = new THREE.Mesh(new THREE.PlaneGeometry(10, 1.6), new THREE.MeshBasicMaterial({ map: this.textTex("Concierge & agent desk", "#1d1f4d", "#f0b54a", 768, 120), side: THREE.DoubleSide }));
    sign.position.set(22, 5.8, 0); sign.rotation.y = Math.PI / 2;
    this.scene.add(desk, top, sign);
  }

  buildBazaar() {
    // Level 3 east: chaand raat bazaar stalls - bangles, mehndi, jewellery, kids' toys
    const y = 3 * FH;
    const stalls = [["Choorian", "#c2185b"], ["Mehndi", "#2e7d32"], ["Jewellery", "#b8860b"], ["Toys", "#1565c0"], ["Chaat", "#e65100"], ["Dupattay", "#6a1b9a"]];
    stalls.forEach(([name, col], i) => {
      const x = 12 + i * 9, z = i % 2 ? 6.5 : -6.5;
      if ((x / ATRIUM.rx) ** 2 + (z / ATRIUM.rz) ** 2 < 1.3) return;
      const g = new THREE.Group(); g.position.set(x, y, z * 1.55);
      const counter = new THREE.Mesh(new THREE.BoxGeometry(5, 1.2, 2), new THREE.MeshStandardMaterial({ color: col, roughness: 0.7 })); counter.position.y = 0.6;
      const canopy = new THREE.Mesh(new THREE.ConeGeometry(3.8, 1.4, 4, 1), new THREE.MeshStandardMaterial({ color: "#fff2d0", emissive: col, emissiveIntensity: 0.25 }));
      canopy.position.y = 3.6; canopy.rotation.y = Math.PI / 4;
      for (const sx of [-2.2, 2.2]) { const p = new THREE.Mesh(new THREE.CylinderGeometry(0.08, 0.08, 3), this.mats.steel); p.position.set(sx, 1.5, 0); g.add(p); }
      const sign = new THREE.Mesh(new THREE.PlaneGeometry(4, 0.9), new THREE.MeshBasicMaterial({ map: this.textTex(name, col, "#fff", 256, 64), side: THREE.DoubleSide }));
      sign.position.y = 2.6; sign.position.z = z > 0 ? -1.05 : 1.05; if (z > 0) sign.rotation.y = Math.PI;
      g.add(counter, canopy, sign);
      this.floorGroups[3].add(g);
      this.bazaarStalls = (this.bazaarStalls || []).concat([{ x, z: z * 1.55 }]);
    });
  }

  buildMarker() {
    // objective beacon: a light pillar at the target door + a floating label
    this.marker = new THREE.Group();
    const pillar = new THREE.Mesh(new THREE.CylinderGeometry(1.4, 1.4, 14, 24, 1, true),
      new THREE.MeshBasicMaterial({ color: "#f0b54a", transparent: true, opacity: 0.22, side: THREE.DoubleSide, depthWrite: false }));
    pillar.position.y = 7;
    const ring = new THREE.Mesh(new THREE.RingGeometry(1.6, 2.1, 40), new THREE.MeshBasicMaterial({ color: "#f0b54a", transparent: true, opacity: 0.9, side: THREE.DoubleSide }));
    ring.rotation.x = -Math.PI / 2; ring.position.y = 0.08;
    this.markerLabel = this.label("", "#f0b54a", "label3d target-tag"); this.markerLabel.position.y = 6;
    this.marker.add(pillar, ring, this.markerLabel);
    this.marker.visible = false;
    this.markerRing = ring;
    this.scene.add(this.marker);
    // guide arrow at the player's feet
    const shape = new THREE.Shape(); shape.moveTo(0, 1.6); shape.lineTo(0.8, 0.2); shape.lineTo(0.3, 0.4); shape.lineTo(0.3, -0.8); shape.lineTo(-0.3, -0.8); shape.lineTo(-0.3, 0.4); shape.lineTo(-0.8, 0.2); shape.lineTo(0, 1.6);
    const ag = new THREE.ShapeGeometry(shape); ag.rotateX(Math.PI / 2);          // point along +z, lie flat
    this.arrow = new THREE.Mesh(ag, new THREE.MeshBasicMaterial({ color: "#f0b54a", transparent: true, opacity: 0.85, side: THREE.DoubleSide, depthWrite: false }));
    this.arrowHolder = new THREE.Group(); this.arrowHolder.add(this.arrow); this.arrowHolder.visible = false;
    this.scene.add(this.arrowHolder);
  }

  // ------------------------------------------------------------------ people
  async buildPeople() {
    const mk = async (agent, pos, rotY = 0) => {
      const a = AGENTS[agent];
      const p = await makePerson(a.person, a.person === "kid1" ? PERSON_H * 0.62 : PERSON_H);
      p.root.position.copy(pos); p.root.rotation.y = rotY;
      const tag = this.label(agent === "shopper" ? "You" : `${a.name}`, a.color, "label3d name-tag");
      tag.position.y = PERSON_H + 0.55; p.root.add(tag);
      p.tag = tag;
      this.scene.add(p.root);
      this.people[agent] = { person: p, agent };
      return p;
    };
    const desk = new THREE.Vector3(22, 0, 0);
    const [player] = await Promise.all([
      mk("shopper", new THREE.Vector3(80, 0, 0), -Math.PI / 2),
      mk("concierge", new THREE.Vector3(83, 0, 3)),
      mk("navigator", new THREE.Vector3(83, 0, -3)),
      mk("planner", desk.clone().add(new THREE.Vector3(-4.2, 0, 2.2)), Math.PI * 0.85),
      mk("critic", desk.clone().add(new THREE.Vector3(4.2, 0, 2.2)), -Math.PI * 0.85),
      mk("treasurer", desk.clone().add(new THREE.Vector3(0, 0, 3.4)), Math.PI),
      mk("dealscout", desk.clone().add(new THREE.Vector3(-6.5, 0, -1.5)), Math.PI * 0.5),
      mk("ops", desk.clone().add(new THREE.Vector3(6.8, 0, -1.2)), -Math.PI * 0.5),
    ]);
    this.player = player;
    this.player.f = 0;
    this.player.heading = -Math.PI / 2;
    this.deskSpots = {};
    for (const id of ["planner", "critic", "treasurer", "dealscout", "ops"]) this.deskSpots[id] = this.people[id].person.root.position.clone();
    // the rest of the family (generic, not real people) follows Hamza
    for (const [id, h] of [["wife", PERSON_H * 0.96], ["ammi", PERSON_H * 0.92], ["kid1", PERSON_H * 0.6], ["kid2", PERSON_H * 0.56]]) {
      const p = await makePerson(id, h);
      p.root.position.set(84 + Math.random() * 3, 0, rand(-3, 3));
      this.scene.add(p.root);
      this.followers.push({ person: p, slot: this.followers.length + 2 });
    }
    this.followers.unshift({ person: this.people.concierge.person, slot: 0, side: 1 }, { person: this.people.navigator.person, slot: 1, side: -1 });
    for (const id of Object.keys(AGENTS)) {
      try { this.portraits[id] = portraitOf(this.people[id].person); } catch { this.portraits[id] = null; }
    }
    this.placeCamera(true);
  }

  buildCrowd() {
    // ambient shoppers: generic outfits, never the real team
    const tops = ["#c95b84", "#2f8f86", "#6f7fa8", "#e3b04b", "#3a6ea5", "#7da04a", "#b8476b", "#efe7d8", "#1c1d22", "#d65a93"];
    const kinds = Object.keys(PEOPLE).filter((k) => !["hamza", "abdullah", "rida", "rameen", "zeeshan"].includes(k));
    const N = 34;
    const build = async () => {
      for (let i = 0; i < N; i++) {
        const base = PEOPLE[pick(kinds)];
        const spec = JSON.parse(JSON.stringify(base));
        spec.top.color = pick(tops);
        if (spec.dupatta) spec.dupatta = pick(tops);
        PEOPLE[`npc${i}`] = spec;
        const p = await makePerson(`npc${i}`, PERSON_H * (spec.height || 1) * 0.98);
        const f = i % this.nFloors;
        const pt = this.randomPoint(f);
        p.root.position.set(pt.x, f * FH, pt.z);
        p.npc = { f, target: this.randomPoint(f), speed: rand(1.8, 3.2), idx: i, wait: 0 };
        this.scene.add(p.root);
        this.npcs.push(p);
      }
      this.setCrowd(this.crowdLevels || { F0: 0.5, F1: 0.5, F2: 0.5, F3: 0.5, food_court: 0.5 });
    };
    build();
  }

  randomPoint(f) {
    for (let k = 0; k < 40; k++) {
      const x = rand(-CORR.x + 2, CORR.x - 2), z = rand(-CORR.z + 1, CORR.z - 1);
      if (this.walkable(x, z, f)) return { x, z };
    }
    return { x: 0, z: 11 };
  }

  setCrowd(crowd) {
    this.crowdLevels = crowd;
    this.npcs.forEach((n) => {
      let level = crowd[`F${n.npc.f}`] ?? 0.45;
      if (n.npc.f === 2) level = Math.max(level, crowd.food_court ?? 0);
      n.root.visible = (n.npc.idx / this.npcs.length) * 1.3 < level + 0.2;
    });
  }

  // ------------------------------------------------------------------ collision
  walkable(x, z, f) {
    const hasW = !!this.anchors[`${f}W`], hasE = !!this.anchors[`${f}E`];
    const xmin = hasW ? -CORR.x : -FOOT.x + 2, xmax = hasE ? CORR.x : FOOT.x - 2;
    let ok = x > xmin && x < xmax && Math.abs(z) < CORR.z;
    if (!ok && f === 2 && Math.abs(x) < 7 && z < -CORR.z + 1 && z > -32) ok = true;     // open food court
    if (!ok) return false;
    if (Math.hypot(x, z) < 3.0) return false;                                             // lift shaft
    if (f === 0) {
      if (Math.hypot(x + 24, z) < 10.6) return false;                                     // fountain
      if (((x - 22) / 9.8) ** 2 + (z / 5.8) ** 2 < 1) return false;                       // desk
    } else if ((x / (ATRIUM.rx + 0.6)) ** 2 + (z / (ATRIUM.rz + 0.6)) ** 2 < 1 && !BRIDGES.some((b) => Math.abs(x - b) < 2.4)) return false;
    for (const e of ESC) if (Math.abs(x - e.x) < 3.6 && Math.abs(z) < ESC_Z + 0.4) return false;
    if (f === 3 && this.bazaarStalls) for (const s of this.bazaarStalls) if (Math.abs(x - s.x) < 2.9 && Math.abs(z - s.z) < 1.5) return false;
    return true;
  }

  // ------------------------------------------------------------------ escalators and lift
  nearEscalator() {
    const p = this.player.root.position;
    let best = null;
    for (const e of ESC) {
      const d = Math.hypot(p.x - e.x, Math.max(0, Math.abs(p.z) - ESC_Z));
      if (d < 7 && (!best || d < best.d)) best = { e, d };
    }
    return best && best.e;
  }

  tryRide(dir) {
    if (this.ride || this.auto) return;
    const e = this.nearEscalator();
    if (!e) return;
    const f = this.player.f, to = f + dir;
    if (to < 0 || to >= this.nFloors) { this.hint(dir > 0 ? "This is the top floor." : "This is the ground floor."); return; }
    const lx = e.x + (dir > 0 ? -1 : 1) * LANE * Math.sign(e.x);
    const y0 = f * FH, y1 = to * FH;
    // up lane: bottom at z=-ESC_Z on f, top at z=+ESC_Z on f+1. Down lane: top at +ESC_Z on f, bottom at -ESC_Z on f-1.
    const zA = dir > 0 ? -ESC_Z : ESC_Z, zB = -zA;
    const pts = [this.player.root.position.clone(), new THREE.Vector3(lx, y0, zA + (dir > 0 ? -1.6 : 1.6)), new THREE.Vector3(lx, y0, zA),
      new THREE.Vector3(lx, y1, zB), new THREE.Vector3(lx, y1, zB + (dir > 0 ? 2 : -2))];
    const slow = !this.escOk[e.id];
    this.ride = this.pathAnim(pts, [7, 7, slow ? 3.2 : 5.2, 6], () => { this.player.f = to; this.ride = null; });
    this.hint(slow ? `Escalator ${e.id} is stopped (load-shedding). Walking it.` : `Riding escalator ${e.id} ${dir > 0 ? "up" : "down"} to ${this.floorName(to)}.`);
  }

  tryLift(to) {
    if (this.ride || this.auto || to >= this.nFloors) return;
    const p = this.player.root.position;
    if (Math.hypot(p.x, p.z) > 7) return;
    const f = this.player.f;
    if (to === f) return;
    const y0 = f * FH, y1 = to * FH;
    const pts = [p.clone(), new THREE.Vector3(0, y0, 3.2), new THREE.Vector3(0, y0, 0), new THREE.Vector3(0, y1, 0), new THREE.Vector3(0, y1, 3.6)];
    this.cabTarget = y0;
    this.ride = this.pathAnim(pts, [6, 3, 3.2, 4], () => { this.player.f = to; this.ride = null; });
    this.hint(`Glass lift to ${this.floorName(to)}.`);
  }

  pathAnim(pts, speeds, done) {
    const segs = [];
    for (let i = 1; i < pts.length; i++) segs.push({ a: pts[i - 1], b: pts[i], len: pts[i].distanceTo(pts[i - 1]) || 0.01, v: speeds[i - 1] || 6 });
    return { segs, i: 0, t: 0, done };
  }

  stepPath(anim, dt) {
    const s = anim.segs[anim.i];
    anim.t += (dt * s.v) / s.len;
    const pos = this.player.root.position;
    const prev = pos.clone();
    pos.lerpVectors(s.a, s.b, Math.min(1, anim.t));
    const d = pos.clone().sub(prev);
    const flat = Math.hypot(d.x, d.z);
    if (flat > 1e-4) this.player.heading = Math.atan2(d.x, d.z);
    this.player.speed = flat / Math.max(dt, 1e-4);
    this.player.f = Math.round(pos.y / FH);
    if (Math.abs(s.a.x) < 0.1 && Math.abs(s.b.x) < 0.1 && Math.abs(s.a.z) < 0.1 && Math.abs(s.b.z) < 0.1) { this.cab.position.y = pos.y + 0.15; this.player.speed = 0; }
    if (anim.t >= 1) { anim.i++; anim.t = 0; if (anim.i >= anim.segs.length) { anim.done && anim.done(); return false; } }
    return true;
  }

  floorName(f) { return this.mall.floors[f]?.name || `Level ${f}`; }
  hint(text) { this.onHint && this.onHint(text); }

  // ------------------------------------------------------------------ API used by main.js
  teleportFamily(pos) {
    this.auto = null; this.ride = null;
    this.player.root.position.set(pos[0] + 4, pos[1], pos[2]);
    this.player.f = Math.round(pos[1] / FH);
    this.player.heading = -Math.PI / 2;
    this.followers.forEach((fl, i) => fl.person.root.position.set(pos[0] + 7 + i * 0.8, pos[1], pos[2] + (i % 2 ? 2 : -2)));
    this.trail = [];
    this.placeCamera(true);
  }

  cancelAuto() { this.auto = null; }

  moveFamily(waypoints, speed = 9) {
    // autopilot: walk the planned route (used when "Autopilot" is on)
    if (!waypoints || waypoints.length < 1) return;
    const pts = [this.player.root.position.clone()];
    let prev = null;
    for (const w of waypoints) {
      const v = new THREE.Vector3(w[0], w[1], w[2]);
      if (prev && Math.abs(v.y - prev.y) > 0.5) {
        // floor change: use the escalator lanes / lift shaft geometry instead of a straight diagonal
        const dir = v.y > prev.y ? 1 : -1;
        if (Math.abs(prev.x) < 1) { pts.push(new THREE.Vector3(0, prev.y, 0), new THREE.Vector3(0, v.y, 0)); }
        else {
          const lx = prev.x + (dir > 0 ? -1 : 1) * LANE * Math.sign(prev.x);
          const floors = Math.round((v.y - prev.y) / FH);
          for (let k = 0; k < Math.abs(floors); k++) {
            const y0 = prev.y + k * dir * FH, y1 = y0 + dir * FH, zA = dir > 0 ? -ESC_Z : ESC_Z;
            pts.push(new THREE.Vector3(lx, y0, zA + Math.sign(zA) * 1.5), new THREE.Vector3(lx, y0, zA), new THREE.Vector3(lx, y1, -zA), new THREE.Vector3(lx, y1, -zA - Math.sign(zA) * 1.5));
          }
        }
      }
      pts.push(v); prev = v;
    }
    this.ride = null;
    this.auto = this.pathAnim(pts, pts.map(() => speed), () => { this.auto = null; this.onAutoDone && this.onAutoDone(); });
  }

  setObjective(target, interactive) {
    const sm = target && this.shopMeshes[target];
    if (!sm) { this.objective = null; this.marker.visible = false; this.arrowHolder.visible = false; return; }
    this.objective = { id: target, shop: sm.shop, door: sm.door.clone(), f: sm.shop.floor, interactive, reported: false };
    this.marker.position.copy(sm.door);
    this.markerLabel.element.textContent = sm.shop.name;
    this.marker.visible = true;
    this.highlightShop(target, true);
  }

  objectiveInfo() {
    const o = this.objective;
    if (!o || !this.player) return null;
    const p = this.player.root.position;
    if (this.player.f === o.f) return { text: `Walk to ${o.shop.name}`, dist: Math.hypot(p.x - o.door.x, p.z - o.door.z), aim: o.door };
    const up = o.f > this.player.f;
    // nearest of: escalator foot (correct lane) or the lift
    const opts = ESC.map((e) => ({ name: `escalator ${e.id}`, key: up ? "E" : "Q", aim: new THREE.Vector3(e.x, p.y, up ? -ESC_Z - 1.5 : ESC_Z + 1.5) }));
    opts.push({ name: "glass lift", key: String(o.f), aim: new THREE.Vector3(0, p.y, 3.6) });
    opts.forEach((x) => (x.dist = Math.hypot(p.x - x.aim.x, p.z - x.aim.z)));
    opts.sort((a, b) => a.dist - b.dist);
    const best = opts[0];
    return { text: `${o.shop.name} is on ${this.floorName(o.f)}. Take the ${best.name} ${up ? "up" : "down"} (press ${best.key})`, dist: best.dist, aim: best.aim };
  }

  showRoute(waypoints, stops) {
    if (this.routeObj) { this.routeObj.removeFromParent(); this.routeObj.geometry.dispose(); this.routeObj = null; }
    Object.keys(this.shopMeshes).forEach((id) => this.highlightShop(id, false));
    (stops || []).forEach((s) => this.highlightShop(s.id, true));
    if (!waypoints || waypoints.length < 2) return;
    const path = new THREE.CurvePath();
    for (let i = 1; i < waypoints.length; i++) {
      const a = new THREE.Vector3(...waypoints[i - 1]).add(new THREE.Vector3(0, 0.12, 0));
      const b = new THREE.Vector3(...waypoints[i]).add(new THREE.Vector3(0, 0.12, 0));
      if (a.distanceTo(b) > 0.01) path.add(new THREE.LineCurve3(a, b));
    }
    this.routeObj = new THREE.Mesh(new THREE.TubeGeometry(path, Math.max(64, waypoints.length * 12), 0.16, 5, false),
      new THREE.MeshBasicMaterial({ color: "#f0b54a", transparent: true, opacity: 0.55, depthWrite: false }));
    this.scene.add(this.routeObj);
  }

  highlightShop(id, on = true) {
    const sm = this.shopMeshes[id];
    if (!sm) return;
    sm.glow.material.color.set(on ? "#ffd166" : "#ffe3a8");
    sm.glow.scale.y = on ? 3 : 1;
  }

  setPower(snapshot) {
    const outage = snapshot.power !== "grid";
    this.lightsNormal.forEach(([l, v]) => (l.intensity = outage ? v * 0.55 : v));
    for (const id of ["E1", "E2"]) {
      const ok = !!snapshot.escalators[id];
      this.escOk[id] = ok;
      (this.escParts?.[id] || []).forEach((p) => p.mat.color.set(ok ? "#ffffff" : "#ff8080"));
    }
    for (const [sid, sm] of Object.entries(this.shopMeshes)) {
      const closed = snapshot.closed && snapshot.closed[sid];
      sm.fascia.material.color.set(closed ? "#555" : "#fff");
      const sale = snapshot.discounts && snapshot.discounts[sid];
      if (sale && !sm.saleTag) {
        const d = document.createElement("div"); d.className = "sale-tag"; d.textContent = `${sale.pct}% OFF`;
        sm.saleTag = new CSS2DObject(d); sm.saleTag.position.set(0, 7.4, 0.3); sm.group.add(sm.saleTag);
      } else if (!sale && sm.saleTag) { sm.saleTag.removeFromParent(); sm.saleTag.element.remove(); sm.saleTag = null; }
    }
    if (snapshot.crowd) this.setCrowd(snapshot.crowd);
  }

  agentPos(name) {
    if (name.startsWith("store:")) {
      const sm = this.shopMeshes[name.slice(6)];
      return sm ? sm.door.clone().add(new THREE.Vector3(0, 4, 0)) : new THREE.Vector3();
    }
    const a = this.people[name === "family" ? "shopper" : name];
    return a ? a.person.root.getWorldPosition(new THREE.Vector3()).add(new THREE.Vector3(0, PERSON_H + 0.3, 0)) : new THREE.Vector3(22, 3, 0);
  }

  beam(from, to, kind) {
    const colors = { direct: "#8fb6ff", broadcast: "#f0b54a", request: "#ff9bc3", response: "#b8e08a" };
    const a = this.agentPos(from);
    if (to === "*") {
      const ring = new THREE.Mesh(new THREE.RingGeometry(0.6, 0.9, 48), new THREE.MeshBasicMaterial({ color: colors.broadcast, transparent: true, side: THREE.DoubleSide, depthWrite: false }));
      ring.rotation.x = -Math.PI / 2; ring.position.copy(a);
      this.scene.add(ring); this.beams.push({ obj: ring, t0: performance.now(), life: 1500, ring: true });
      return;
    }
    const b = this.agentPos(to);
    const mid = a.clone().add(b).multiplyScalar(0.5); mid.y += 3 + a.distanceTo(b) * 0.12;
    const curve = new THREE.QuadraticBezierCurve3(a, mid, b);
    const obj = new THREE.Mesh(new THREE.TubeGeometry(curve, 40, 0.06, 5, false), new THREE.MeshBasicMaterial({ color: colors[kind] || "#fff", transparent: true, opacity: 0.9, depthWrite: false }));
    const dot = new THREE.Mesh(new THREE.SphereGeometry(0.28, 12, 10), new THREE.MeshBasicMaterial({ color: colors[kind] || "#fff" }));
    this.scene.add(obj, dot);
    this.beams.push({ obj, dot, curve, t0: performance.now(), life: 1400 });
  }

  bubble(agent, text, ms = 4200) {
    const a = this.people[agent];
    if (!a) return;
    const p = a.person;
    p.talk = Math.min(4, ms / 1000);
    if (p.bubble) { p.bubble.removeFromParent(); p.bubble.element.remove(); }
    const d = document.createElement("div"); d.className = "bubble"; d.textContent = text.length > 120 ? text.slice(0, 117) + "..." : text;
    const o = new CSS2DObject(d); o.position.y = PERSON_H + 1.6;
    p.root.add(o); p.bubble = o;
    setTimeout(() => { if (p.bubble === o) { o.removeFromParent(); d.remove(); p.bubble = null; } }, ms);
  }

  setView(mode) {
    this.mode = mode;
    const over = mode === "overview";
    this.southWall.visible = !over;
    this.roof.visible = !over;
    this.controls.maxDistance = over ? 320 : 26;
    this.controls.minDistance = over ? 40 : 5;
    this.controls.maxPolarAngle = over ? Math.PI * 0.45 : Math.PI * 0.53;
    if (over) { this.camera.position.set(40, 140, -190); this.controls.target.set(0, 8, 0); }
    else this.placeCamera(true);
    this.floorGroups.forEach((g, i) => (g.visible = true));
  }

  placeCamera(snap) {
    if (!this.player) return;
    const p = this.player.root.position;
    const target = new THREE.Vector3(p.x, p.y + PERSON_H * 0.8, p.z);
    if (snap) {
      const back = new THREE.Vector3(-Math.sin(this.player.heading), 0, -Math.cos(this.player.heading)).multiplyScalar(13);
      this.camera.position.copy(target).add(back).add(new THREE.Vector3(0, 4.2, 0));
    }
    this.controls.target.copy(target);
  }

  // ------------------------------------------------------------------ frame
  movePlayer(dt) {
    const k = this.keys;
    const fwd = (k.has("w") || k.has("arrowup") ? 1 : 0) - (k.has("s") || k.has("arrowdown") ? 1 : 0);
    const str = (k.has("d") || k.has("arrowright") ? 1 : 0) - (k.has("a") || k.has("arrowleft") ? 1 : 0);
    const p = this.player;
    if (!fwd && !str) { p.speed = 0; return; }
    const cam = new THREE.Vector3(); this.camera.getWorldDirection(cam); cam.y = 0; cam.normalize();
    const right = new THREE.Vector3(-cam.z, 0, cam.x);
    const dir = cam.multiplyScalar(fwd).add(right.multiplyScalar(str)).normalize();
    const v = k.has("shift") ? 13 : 7;
    const pos = p.root.position, f = p.f;
    const nx = pos.x + dir.x * v * dt, nz = pos.z + dir.z * v * dt;
    if (this.walkable(nx, nz, f)) { pos.x = nx; pos.z = nz; }
    else if (this.walkable(nx, pos.z, f)) pos.x = nx;
    else if (this.walkable(pos.x, nz, f)) pos.z = nz;
    pos.y = f * FH;
    p.heading = Math.atan2(dir.x, dir.z);
    p.speed = v;
  }

  updateFollowers(dt) {
    const p = this.player.root.position;
    if (!this.trail.length || this.trail[this.trail.length - 1].distanceTo(p) > 0.6) this.trail.push(p.clone());
    if (this.trail.length > 120) this.trail.shift();
    this.followers.forEach((fl, i) => {
      const back = Math.min(this.trail.length - 1, 4 + i * 3);
      const tp = this.trail[this.trail.length - 1 - back] || p;
      const side = fl.side ? fl.side * 1.6 : (i % 2 ? 1.1 : -1.1);
      const h = this.player.heading;
      const target = tp.clone().add(new THREE.Vector3(Math.cos(h) * side, 0, -Math.sin(h) * side));
      const r = fl.person.root;
      const d = target.clone().sub(r.position);
      if (Math.abs(d.y) > 2) { r.position.copy(target); fl.person.speed = 0; return; }   // floor changed: catch up
      const dist = Math.hypot(d.x, d.z);
      if (dist > 0.4) {
        const v = Math.min(dist * 2.2, 14);
        r.position.x += (d.x / dist) * v * dt; r.position.z += (d.z / dist) * v * dt;
        r.position.y += d.y * Math.min(1, dt * 6);
        r.rotation.y = Math.atan2(d.x, d.z);
        fl.person.speed = v;
      } else fl.person.speed = 0;
    });
  }

  updateNpcs(dt) {
    for (const n of this.npcs) {
      if (!n.root.visible) continue;
      const u = n.npc;
      if (u.wait > 0) { u.wait -= dt; n.speed = 0; continue; }
      const pos = n.root.position, dx = u.target.x - pos.x, dz = u.target.z - pos.z, dist = Math.hypot(dx, dz);
      if (dist < 0.6) { u.target = this.randomPoint(u.f); u.wait = Math.random() < 0.4 ? rand(1, 5) : 0; continue; }
      const nx = pos.x + (dx / dist) * u.speed * dt, nz = pos.z + (dz / dist) * u.speed * dt;
      if (this.walkable(nx, nz, u.f)) { pos.x = nx; pos.z = nz; } else u.target = this.randomPoint(u.f);
      n.root.rotation.y = Math.atan2(dx, dz);
      n.speed = u.speed;
    }
  }

  tick() {
    const dt = Math.min(0.05, this.clock.getDelta());
    const now = performance.now(), t = now / 1000;
    if (this.player) {
      if (this.ride) this.stepPath(this.ride, dt) || (this.ride = null);
      else if (this.auto) { if (!this.stepPath(this.auto, dt)) this.auto = null; }
      else if (this.mode === "third") this.movePlayer(dt);
      const p = this.player;
      const cur = p.root.rotation.y;
      let diff = p.heading - cur; diff = Math.atan2(Math.sin(diff), Math.cos(diff));
      p.root.rotation.y = cur + diff * Math.min(1, dt * 12);
      this.updateFollowers(dt);
      // camera follows the player, keeps your orbit angle, never pokes through the slab above
      if (this.mode === "third") {
        const target = new THREE.Vector3(p.root.position.x, p.root.position.y + PERSON_H * 0.8, p.root.position.z);
        const delta = target.clone().sub(this.controls.target);
        this.camera.position.add(delta); this.controls.target.copy(target);
        const ceil = (p.f + 1) * FH - 1.0;
        if (p.f < this.nFloors - 1 && this.camera.position.y > ceil) this.camera.position.y = ceil;
        if (this.camera.position.y < p.root.position.y + 0.8) this.camera.position.y = p.root.position.y + 0.8;
      }
      // objective: beacon, guide arrow, arrival
      const info = this.objectiveInfo();
      if (info) {
        this.arrowHolder.visible = !this.ride;
        this.arrowHolder.position.set(p.root.position.x, p.root.position.y + 0.1, p.root.position.z);
        this.arrowHolder.rotation.y = Math.atan2(info.aim.x - p.root.position.x, info.aim.z - p.root.position.z);
        this.arrow.position.z = 2.4 + Math.sin(t * 5) * 0.25;
        this.markerRing.scale.setScalar(1 + Math.sin(t * 4) * 0.12);
        const o = this.objective;
        if (!o.reported && p.f === o.f && Math.hypot(p.root.position.x - o.door.x, p.root.position.z - o.door.z) < 7) {
          o.reported = true;
          this.marker.visible = false; this.arrowHolder.visible = false;
          this.onArrive && this.onArrive(o.id);
          this.objective = null;
        }
        this.lastInfo = info;
      } else { this.arrowHolder.visible = false; this.lastInfo = null; }
      // prompts for escalator / lift
      const e = !this.ride && this.nearEscalator();
      const nearLift = !this.ride && Math.hypot(p.root.position.x, p.root.position.z) < 7;
      this.prompt = e ? `Escalator ${e.id}: E up, Q down` : nearLift ? "Glass lift: press 0, 1, 2 or 3" : "";
    }
    for (const a of Object.values(this.people)) a.person.update(dt, t);
    for (const fl of this.followers) if (!this.people.concierge || (fl.person !== this.people.concierge.person && fl.person !== this.people.navigator.person)) fl.person.update(dt, t);
    this.updateNpcs(dt);
    for (const n of this.npcs) if (n.root.visible) n.update(dt, t);
    for (const id of ["E1", "E2"]) for (const s of this.escParts?.[id] || []) if (this.escOk[id]) s.steps.offset.y += dt * 0.35 * s.dir;
    this.beams = this.beams.filter((b) => {
      const k = (now - b.t0) / b.life;
      if (k >= 1) { b.obj.removeFromParent(); b.obj.geometry.dispose(); if (b.dot) b.dot.removeFromParent(); return false; }
      if (b.ring) { const s = 1 + k * 30; b.obj.scale.set(s, s, s); b.obj.material.opacity = 1 - k; }
      else { b.obj.material.opacity = 0.9 * (1 - k * k); b.dot.position.copy(b.curve.getPoint(Math.min(1, k * 1.6))); }
      return true;
    });
    if (!this.ride && this.cab) this.cab.position.y += ((Math.sin(t * 0.25) * 0.5 + 0.5) * (this.roofY - FH) + 0.15 - this.cab.position.y) * Math.min(1, dt * 0.8);
    if (this.crescent) this.crescent.rotation.y = t * 0.4;
    this.controls.update();
    this.renderer.render(this.scene, this.camera);
    this.labels.render(this.scene, this.camera);
  }

  start() {
    const loop = () => { this.tick(); requestAnimationFrame(loop); };
    loop();
  }
}
