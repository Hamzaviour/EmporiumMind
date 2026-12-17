// Three.js world: Emporium Mall at chaand raat - floors, atrium, skylight, shops, escalators,
// glass lift, agent avatars, the shopper family, ambient crowds and message beams.
import * as THREE from "three";
import { OrbitControls } from "three/addons/OrbitControls.js";
import { CSS2DRenderer, CSS2DObject } from "three/addons/CSS2DRenderer.js";

const FH = 7;                       // floor height (matches backend)
const ATRIUM = { rx: 48, rz: 7 };
const FOOT = { x: 98, z: 35 };

export const AGENTS = {
  concierge: { name: "Concierge", role: "Talks to the family, understands requests, ReAct repairs", color: "#1aa37a" },
  planner:   { name: "Budget Planner", role: "IO / CoT / Self-consistency / Tree of Thoughts", color: "#3b6fd8" },
  navigator: { name: "Navigator", role: "Tree-of-Thought routes, re-routes on outages", color: "#e08a1e" },
  critic:    { name: "Critic", role: "Reflection: verifies, critiques, writes lessons", color: "#d14b4b" },
  ops:       { name: "Mall Ops", role: "Observes power, crowds, sales; broadcasts alerts", color: "#e0a526" },
  shopper:   { name: "The family", role: "5 shoppers on chaand raat (simulated user)", color: "#c0399f" },
};

export class MallScene {
  constructor(container) {
    this.container = container;
    this.clock = new THREE.Clock();
    this.floorGroups = [];
    this.shopMeshes = {};
    this.figures = {};
    this.beams = [];
    this.npcs = [];
    this.followFamily = false;
    this.anim = null;          // family path animation
    this.lightsNormal = [];
    this.init();
  }

  init() {
    const w = this.container.clientWidth, h = this.container.clientHeight;
    this.renderer = new THREE.WebGLRenderer({ antialias: true });
    this.renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    this.renderer.setSize(w, h);
    this.renderer.toneMapping = THREE.ACESFilmicToneMapping;
    this.renderer.toneMappingExposure = 1.05;
    this.container.appendChild(this.renderer.domElement);
    this.labels = new CSS2DRenderer();
    this.labels.setSize(w, h);
    Object.assign(this.labels.domElement.style, { position: "absolute", top: 0, left: 0, pointerEvents: "none" });
    this.container.appendChild(this.labels.domElement);

    this.scene = new THREE.Scene();
    this.scene.background = new THREE.Color("#141638");
    this.scene.fog = new THREE.Fog("#141638", 260, 520);
    this.camera = new THREE.PerspectiveCamera(42, w / h, 0.5, 1200);
    this.camera.position.set(70, 85, -150);
    this.controls = new OrbitControls(this.camera, this.renderer.domElement);
    this.controls.target.set(0, 8, 0);
    this.controls.enableDamping = true;
    this.controls.maxPolarAngle = Math.PI * 0.49;
    this.controls.minDistance = 25;
    this.controls.maxDistance = 420;

    const hemi = new THREE.HemisphereLight("#9aa6ff", "#3a2a1a", 0.75);
    const moon = new THREE.DirectionalLight("#cfd6ff", 0.9);
    moon.position.set(-80, 160, 60);
    const warm = new THREE.AmbientLight("#ffd9a0", 0.35);
    this.scene.add(hemi, moon, warm);
    this.lightsNormal = [[hemi, 0.75], [moon, 0.9], [warm, 0.35]];
    this.sky();
    window.addEventListener("resize", () => this.resize());
  }

  resize() {
    const w = this.container.clientWidth, h = this.container.clientHeight;
    this.camera.aspect = w / h;
    this.camera.updateProjectionMatrix();
    this.renderer.setSize(w, h);
    this.labels.setSize(w, h);
  }

  // ------------------------------------------------------------------ sky: stars + crescent
  sky() {
    const g = new THREE.BufferGeometry();
    const pts = [];
    for (let i = 0; i < 1400; i++) {
      const th = Math.random() * Math.PI * 2, ph = Math.random() * Math.PI * 0.45;
      const r = 600;
      pts.push(r * Math.sin(ph) * Math.cos(th), r * Math.cos(ph) * 0.8 + 40, r * Math.sin(ph) * Math.sin(th));
    }
    g.setAttribute("position", new THREE.Float32BufferAttribute(pts, 3));
    this.stars = new THREE.Points(g, new THREE.PointsMaterial({ color: "#ffffff", size: 1.6, sizeAttenuation: false, transparent: true, opacity: 0.8 }));
    this.scene.add(this.stars);
    const c = document.createElement("canvas");
    c.width = c.height = 256;
    const x = c.getContext("2d");
    x.fillStyle = "#fff3c4";
    x.shadowColor = "#ffe08a"; x.shadowBlur = 30;
    x.beginPath(); x.arc(128, 128, 80, 0, Math.PI * 2); x.fill();
    x.globalCompositeOperation = "destination-out";
    x.shadowBlur = 0;
    x.beginPath(); x.arc(160, 108, 74, 0, Math.PI * 2); x.fill();
    const moon = new THREE.Sprite(new THREE.SpriteMaterial({ map: new THREE.CanvasTexture(c), transparent: true, fog: false }));
    moon.scale.set(60, 60, 1);
    moon.position.set(-170, 190, -320);
    this.scene.add(moon);
  }

  // ------------------------------------------------------------------ mall
  build(mall) {
    this.mall = mall;
    const marble = new THREE.MeshStandardMaterial({ color: "#efe9dc", roughness: 0.35, metalness: 0.05 });
    const marbleDark = new THREE.MeshStandardMaterial({ color: "#d9d0bf", roughness: 0.5 });
    const glass = new THREE.MeshPhysicalMaterial({ color: "#bfe3ff", transparent: true, opacity: 0.22, roughness: 0.05, metalness: 0.1, side: THREE.DoubleSide, depthWrite: false });
    this.glassMat = glass;

    mall.floors.forEach((fl) => {
      const f = fl.id, y = f * FH;
      const grp = new THREE.Group();
      grp.userData.floor = f;
      // slab with atrium void (upper floors)
      const shape = new THREE.Shape();
      shape.moveTo(-FOOT.x, -FOOT.z); shape.lineTo(FOOT.x, -FOOT.z); shape.lineTo(FOOT.x, FOOT.z); shape.lineTo(-FOOT.x, FOOT.z); shape.lineTo(-FOOT.x, -FOOT.z);
      if (f > 0) {
        const hole = new THREE.Path();
        hole.absellipse(0, 0, ATRIUM.rx, ATRIUM.rz, 0, Math.PI * 2, false);
        shape.holes.push(hole);
      }
      const slab = new THREE.Mesh(new THREE.ExtrudeGeometry(shape, { depth: 0.6, bevelEnabled: false }), f === 0 ? marbleDark : marble);
      slab.rotation.x = Math.PI / 2;
      slab.position.y = y;
      grp.add(slab);
      if (f > 0) {
        // glass balustrade + fairy lights around the void, bridge across the centre
        const ring = new THREE.Mesh(new THREE.CylinderGeometry(1, 1, 1.3, 96, 1, true), glass);
        ring.scale.set(ATRIUM.rx, 1, ATRIUM.rz);
        ring.position.y = y + 0.65;
        grp.add(ring);
        const bridge = new THREE.Mesh(new THREE.BoxGeometry(6, 0.6, ATRIUM.rz * 2 + 1), marble);
        bridge.position.set(0, y - 0.3, 0);
        grp.add(bridge);
        grp.add(this.fairyLights(y + 1.4, f));
      } else {
        grp.add(this.eidCrescent());
      }
      // floor label
      const lab = this.label(`${fl.name}: ${fl.theme}`, "#f0b54a");
      lab.position.set(-FOOT.x + 18, y + 1.2, -FOOT.z - 2);
      grp.add(lab);
      this.scene.add(grp);
      this.floorGroups[f] = grp;
    });
    // roof + skylight vault
    const roofY = mall.floors.length * FH;
    const roofShape = new THREE.Shape();
    roofShape.moveTo(-FOOT.x, -FOOT.z); roofShape.lineTo(FOOT.x, -FOOT.z); roofShape.lineTo(FOOT.x, FOOT.z); roofShape.lineTo(-FOOT.x, FOOT.z);
    const rh = new THREE.Path(); rh.absellipse(0, 0, ATRIUM.rx, ATRIUM.rz, 0, Math.PI * 2, false); roofShape.holes.push(rh);
    const roof = new THREE.Mesh(new THREE.ExtrudeGeometry(roofShape, { depth: 0.5, bevelEnabled: false }),
      new THREE.MeshStandardMaterial({ color: "#c9c2b4", transparent: true, opacity: 0.35, depthWrite: false }));
    roof.rotation.x = Math.PI / 2; roof.position.y = roofY;
    const vault = new THREE.Mesh(new THREE.SphereGeometry(1, 48, 16, 0, Math.PI * 2, 0, Math.PI / 2),
      new THREE.MeshPhysicalMaterial({ color: "#9fd0ff", transparent: true, opacity: 0.18, roughness: 0, side: THREE.DoubleSide, depthWrite: false }));
    vault.scale.set(ATRIUM.rx, 9, ATRIUM.rz + 1); vault.position.y = roofY;
    const ribs = new THREE.LineSegments(new THREE.WireframeGeometry(new THREE.SphereGeometry(1, 24, 6, 0, Math.PI * 2, 0, Math.PI / 2)),
      new THREE.LineBasicMaterial({ color: "#e8e2d2", transparent: true, opacity: 0.35 }));
    ribs.scale.copy(vault.scale); ribs.position.y = roofY;
    this.roof = new THREE.Group(); this.roof.add(roof, vault, ribs);
    this.scene.add(this.roof);
    // back facade with name
    const facade = new THREE.Mesh(new THREE.BoxGeometry(FOOT.x * 2, roofY + 4, 1.2), new THREE.MeshStandardMaterial({ color: "#2a2c55", roughness: 0.8 }));
    facade.position.set(0, (roofY + 4) / 2 - 0.5, FOOT.z + 0.6);
    this.scene.add(facade);
    const sign = this.signMesh("EMPORIUM", "#1d1f4d", "#f0b54a", 60, 8);
    sign.position.set(0, roofY + 6, FOOT.z + 0.2); sign.rotation.y = Math.PI;
    this.scene.add(sign);
    // ground plaza
    const plaza = new THREE.Mesh(new THREE.PlaneGeometry(700, 700), new THREE.MeshStandardMaterial({ color: "#1b1d3e", roughness: 1 }));
    plaza.rotation.x = -Math.PI / 2; plaza.position.y = -0.05;
    this.scene.add(plaza);
    // entrance arch (east, ground floor)
    const arch = new THREE.Mesh(new THREE.TorusGeometry(7, 0.7, 12, 40, Math.PI), new THREE.MeshStandardMaterial({ color: "#f0b54a", emissive: "#6b4300", emissiveIntensity: 0.6 }));
    arch.rotation.y = Math.PI / 2; arch.position.set(FOOT.x - 1, 0, 0);
    this.scene.add(arch);
    const el = this.label("Main entrance: Abdul Haque Road", "#f0b54a"); el.position.set(FOOT.x + 4, 9, -4); this.scene.add(el);

    mall.shops.forEach((s) => this.buildShop(s));
    this.buildEscalators(mall);
    this.buildLift(roofY);
    this.buildAgents();
    this.buildFamily();
    this.buildCrowd();
  }

  fairyLights(y, f) {
    const pts = [], cols = [];
    const palette = [new THREE.Color("#f0b54a"), new THREE.Color("#ff7fb0"), new THREE.Color("#9fe870"), new THREE.Color("#fff1c9")];
    for (let i = 0; i < 160; i++) {
      const a = (i / 160) * Math.PI * 2;
      pts.push(Math.cos(a) * (ATRIUM.rx + 0.4), y + Math.sin(i * 1.7) * 0.25, Math.sin(a) * (ATRIUM.rz + 0.4));
      const c = palette[(i + f) % palette.length];
      cols.push(c.r, c.g, c.b);
    }
    const g = new THREE.BufferGeometry();
    g.setAttribute("position", new THREE.Float32BufferAttribute(pts, 3));
    g.setAttribute("color", new THREE.Float32BufferAttribute(cols, 3));
    const p = new THREE.Points(g, new THREE.PointsMaterial({ size: 0.9, vertexColors: true, transparent: true, opacity: 0.95 }));
    p.userData.twinkle = true;
    return p;
  }

  eidCrescent() {
    const g = new THREE.Group();
    const base = new THREE.Mesh(new THREE.CylinderGeometry(9, 10, 0.8, 48), new THREE.MeshStandardMaterial({ color: "#e9e2d0" }));
    base.position.y = 0.4;
    const water = new THREE.Mesh(new THREE.CylinderGeometry(8.4, 8.4, 0.2, 48), new THREE.MeshStandardMaterial({ color: "#3d7fd6", emissive: "#103060", roughness: 0.1 }));
    water.position.y = 0.85;
    const cres = new THREE.Mesh(new THREE.TorusGeometry(4, 0.6, 16, 60, Math.PI * 1.3), new THREE.MeshStandardMaterial({ color: "#f0b54a", emissive: "#8a5a00", emissiveIntensity: 0.8, metalness: 0.6, roughness: 0.3 }));
    cres.position.y = 6; cres.rotation.z = -0.4;
    const star = new THREE.Mesh(new THREE.OctahedronGeometry(0.9), cres.material);
    star.position.set(2.2, 6.6, 0);
    g.add(base, water, cres, star);
    g.position.set(-24, 0, 0);
    this.crescent = cres;
    return g;
  }

  signTexture(text, bg, fg, w = 512, h = 128) {
    const c = document.createElement("canvas");
    c.width = w; c.height = h;
    const x = c.getContext("2d");
    x.fillStyle = bg; x.fillRect(0, 0, w, h);
    x.fillStyle = fg;
    let size = 64;
    x.font = `800 ${size}px Figtree, sans-serif`;
    while (x.measureText(text).width > w - 40 && size > 18) { size -= 3; x.font = `800 ${size}px Figtree, sans-serif`; }
    x.textAlign = "center"; x.textBaseline = "middle";
    x.fillText(text, w / 2, h / 2 + 3);
    const t = new THREE.CanvasTexture(c);
    t.colorSpace = THREE.SRGBColorSpace;
    t.anisotropy = 4;
    return t;
  }

  signMesh(text, bg, fg, w, h) {
    return new THREE.Mesh(new THREE.PlaneGeometry(w, h), new THREE.MeshBasicMaterial({ map: this.signTexture(text, bg, fg), side: THREE.DoubleSide }));
  }

  buildShop(s) {
    const y = s.floor * FH;
    const grp = this.floorGroups[s.floor];
    const hgt = 5.6;
    const col = new THREE.Color(s.color);
    const near = s.side === "S";
    const bodyMat = new THREE.MeshStandardMaterial({ color: col.clone().lerp(new THREE.Color("#ffffff"), 0.12), roughness: 0.6,
      transparent: near, opacity: near ? 0.35 : 1, depthWrite: !near });
    const b = s.box;
    const isAnchor = s.side === "W" || s.side === "E";
    const box = new THREE.Mesh(new THREE.BoxGeometry(b.w - 1, s.category === "food_court" ? 0.3 : hgt, b.d - 1), bodyMat);
    box.position.set(b.x, y + (s.category === "food_court" ? 0.75 : hgt / 2 + 0.6), b.z);
    grp.add(box);
    // glowing storefront glass
    const front = new THREE.Mesh(new THREE.PlaneGeometry(isAnchor ? b.d - 4 : b.w - 2.5, 3.6),
      new THREE.MeshStandardMaterial({ color: "#fff4d6", emissive: "#ffcf7a", emissiveIntensity: 0.55, transparent: true, opacity: 0.85 }));
    const sign = this.signMesh(s.name, s.color, s.sign, isAnchor ? 22 : 13, isAnchor ? 3.6 : 2.4);
    let fx, fz, rot;
    if (s.side === "N") { fx = b.x; fz = b.z - b.d / 2 + 0.45; rot = Math.PI; }
    else if (s.side === "S") { fx = b.x; fz = b.z + b.d / 2 - 0.45; rot = 0; }
    else if (s.side === "W") { fx = b.x + b.w / 2 - 0.45; fz = 0; rot = Math.PI / 2; }
    else { fx = b.x - b.w / 2 + 0.45; fz = 0; rot = -Math.PI / 2; }
    front.position.set(fx, y + 2.6, fz); front.rotation.y = rot;
    sign.position.set(fx, y + 5.3, fz); sign.rotation.y = rot;
    // offset slightly outwards so they don't z-fight
    const out = new THREE.Vector3(0, 0, 0.08).applyAxisAngle(new THREE.Vector3(0, 1, 0), rot);
    front.position.add(out); sign.position.add(out.clone().multiplyScalar(2));
    grp.add(front, sign);
    if (s.category === "food_court") this.foodCourtSeats(grp, b, y);
    const lab = this.label(s.name, s.color);
    lab.position.set(fx, y + 7, fz);
    lab.element.style.opacity = "0";
    grp.add(lab);
    this.shopMeshes[s.id] = { box, front, sign, label: lab, shop: s, door: new THREE.Vector3(s.door[0], y + 0.6, s.door[1]) };
  }

  foodCourtSeats(grp, b, y) {
    // open seating hall (3,000 seats in reality) - tables with chairs instead of a closed box
    const table = new THREE.InstancedMesh(new THREE.CylinderGeometry(1.0, 1.0, 0.15, 14), new THREE.MeshStandardMaterial({ color: "#f3efe6" }), 48);
    const stool = new THREE.InstancedMesh(new THREE.CylinderGeometry(0.35, 0.35, 0.8, 8), new THREE.MeshStandardMaterial({ color: "#c58b3a" }), 192);
    const m = new THREE.Matrix4();
    let i = 0, j = 0;
    for (let gx = 0; gx < 4; gx++) for (let gz = 0; gz < 12; gz++) {
      const x = b.x - b.w / 2 + 4 + gx * 6.5, z = -26 + gz * 4.7;
      m.makeTranslation(x, y + 1.6, z); table.setMatrixAt(i++, m);
      for (const [dx, dz] of [[1.5, 0], [-1.5, 0], [0, 1.4], [0, -1.4]]) { m.makeTranslation(x + dx, y + 1.0, z + dz); stool.setMatrixAt(j++, m); }
    }
    grp.add(table, stool);
  }

  buildEscalators(mall) {
    this.escalators = { E1: [], E2: [] };
    const steel = () => new THREE.MeshStandardMaterial({ color: "#c9ccd6", metalness: 0.7, roughness: 0.3, emissive: "#000000" });
    for (const e of mall.escalators) {
      for (let f = 0; f < mall.floors.length - 1; f++) {
        const y0 = f * FH;
        const len = Math.hypot(12, FH);
        const m = new THREE.Mesh(new THREE.BoxGeometry(len, 0.5, 3), steel());
        m.position.set(e.x, y0 + FH / 2 + 0.3, (f % 2 ? -2.2 : 2.2));
        m.rotation.z = (e.x < 0 ? 1 : -1) * Math.atan2(FH, 12);
        this.floorGroups[f].add(m);
        this.escalators[e.id].push(m);
      }
      const lab = this.label(`Escalator ${e.id} (${e.x < 0 ? "west" : "east"})`, "#c9ccd6");
      lab.position.set(e.x, 4, -6);
      this.floorGroups[0].add(lab);
    }
  }

  buildLift(roofY) {
    const shaft = new THREE.Mesh(new THREE.CylinderGeometry(2.4, 2.4, roofY, 32, 1, true), this.glassMat);
    shaft.position.set(0, roofY / 2, 0);
    this.cab = new THREE.Mesh(new THREE.CylinderGeometry(2, 2, 3, 24), new THREE.MeshStandardMaterial({ color: "#f0b54a", emissive: "#7a4d00", emissiveIntensity: 0.5 }));
    this.cab.position.set(0, 2, 0);
    this.scene.add(shaft, this.cab);
  }

  label(text, color) {
    const d = document.createElement("div");
    d.className = "label3d";
    d.textContent = text;
    d.style.setProperty("--c", color);
    return new CSS2DObject(d);
  }

  // ------------------------------------------------------------------ figures
  photoSprite(id, color, letter) {
    const c = document.createElement("canvas");
    c.width = c.height = 128;
    const x = c.getContext("2d");
    const draw = (img) => {
      x.clearRect(0, 0, 128, 128);
      x.save(); x.beginPath(); x.arc(64, 64, 58, 0, Math.PI * 2); x.closePath(); x.clip();
      if (img) x.drawImage(img, 0, 0, 128, 128);
      else { x.fillStyle = color; x.fillRect(0, 0, 128, 128); x.fillStyle = "#fff"; x.font = "800 64px Figtree, sans-serif"; x.textAlign = "center"; x.textBaseline = "middle"; x.fillText(letter, 64, 68); }
      x.restore();
      x.lineWidth = 8; x.strokeStyle = color; x.beginPath(); x.arc(64, 64, 58, 0, Math.PI * 2); x.stroke();
      tex.needsUpdate = true;
    };
    const tex = new THREE.CanvasTexture(c);
    tex.colorSpace = THREE.SRGBColorSpace;
    draw(null);
    const img = new Image();
    img.onload = () => draw(img);
    img.src = `/static/assets/avatars/${id}.png`;
    const sp = new THREE.Sprite(new THREE.SpriteMaterial({ map: tex, transparent: true, depthTest: false }));
    sp.scale.set(3.4, 3.4, 1);
    sp.renderOrder = 10;
    return sp;
  }

  figure(color, scale = 1) {
    const g = new THREE.Group();
    const mat = new THREE.MeshStandardMaterial({ color, roughness: 0.5 });
    const body = new THREE.Mesh(new THREE.CapsuleGeometry(0.55 * scale, 1.3 * scale, 4, 12), mat);
    body.position.y = 1.2 * scale;
    const head = new THREE.Mesh(new THREE.SphereGeometry(0.48 * scale, 16, 12), new THREE.MeshStandardMaterial({ color: "#c98d63", roughness: 0.7 }));
    head.position.y = 2.55 * scale;
    g.add(body, head);
    return g;
  }

  buildAgents() {
    const desk = new THREE.Mesh(new THREE.CylinderGeometry(5, 5, 1.2, 40, 1, false, 0, Math.PI * 1.4),
      new THREE.MeshStandardMaterial({ color: "#2b3070", emissive: "#1a1f66", emissiveIntensity: 0.6 }));
    desk.position.set(22, 0.6, 0); desk.scale.set(1.8, 1, 1);
    this.scene.add(desk);
        const spots = { planner: [14, -3], critic: [30, -3], ops: [22, 3.5], concierge: [60, 2], navigator: [60, -2] };
    for (const [id, a] of Object.entries(AGENTS)) {
      if (id === "shopper") continue;
      const fig = this.figure(a.color, 1.15);
      const sp = this.photoSprite(id, a.color, a.name[0]);
      sp.position.y = 4.6;
      fig.add(sp);
      const lab = this.label(a.name, a.color);
      lab.position.y = 6.7;
      fig.add(lab);
      const [x, z] = spots[id];
      fig.position.set(x, 0.6, z);
      this.scene.add(fig);
      this.figures[id] = fig;
    }
  }

  buildFamily() {
    this.family = new THREE.Group();
    const members = [["#c0399f", 1.0], ["#3a6ea5", 1.05], ["#e8e0d0", 0.95], ["#f07a3a", 0.7], ["#7fd1ae", 0.62]];
    const offsets = [[0, 0], [1.4, 0.8], [-1.3, 0.9], [0.6, -1.3], [-0.8, -1.4]];
    members.forEach(([c, s], i) => {
      const f = this.figure(c, s);
      f.position.set(offsets[i][0], 0, offsets[i][1]);
      this.family.add(f);
    });
    const sp = this.photoSprite("shopper", "#c0399f", "F");
    sp.position.y = 5;
    this.family.add(sp);
    const lab = this.label("The family", "#c0399f");
    lab.position.y = 7;
    this.family.add(lab);
    this.family.position.set(FOOT.x + 6, 0.6, 0);
    this.scene.add(this.family);
    this.figures.shopper = this.family;
  }

  buildCrowd() {
    const cols = ["#d9d4c7", "#5d6bd8", "#b8476b", "#3f8f6a", "#e3b04b", "#7a7f99"];
    for (let i = 0; i < 140; i++) {
      const f = i % 4;
      const m = new THREE.Mesh(new THREE.CapsuleGeometry(0.4, 0.9, 3, 6), new THREE.MeshStandardMaterial({ color: cols[i % cols.length] }));
      const p = this.randomWalkPoint(f);
      m.position.set(p.x, f * FH + 1.1, p.z);
      m.userData = { floor: f, target: this.randomWalkPoint(f), speed: 2 + Math.random() * 3, idx: i };
      this.floorGroups[f].add(m);
      this.npcs.push(m);
    }
    this.setCrowd({ F0: 0.45, F1: 0.45, F2: 0.45, F3: 0.45, food_court: 0.55 });
  }

  randomWalkPoint(f) {
    const side = Math.random() < 0.5 ? 1 : -1;
    if (f === 3 && Math.random() < 0.35) return { x: 78 + Math.random() * 16, z: (Math.random() - 0.5) * 50 };
    return { x: (Math.random() - 0.5) * 140, z: side * (9 + Math.random() * 3.5) };
  }

  setCrowd(crowd) {
    this.npcs.forEach((n) => {
      const f = n.userData.floor;
      let level = crowd[`F${f}`] ?? 0.4;
      if (f === 3) level = Math.max(level, crowd.food_court ?? 0);
      n.visible = (n.userData.idx / 140) * 1.6 < level + 0.15;
    });
  }

  // ------------------------------------------------------------------ dynamics
  setPower(snapshot) {
    const outage = snapshot.power !== "grid";
    this.lightsNormal.forEach(([l, v]) => (l.intensity = outage ? v * 0.45 : v));
    for (const id of ["E1", "E2"]) {
      const ok = snapshot.escalators[id];
      this.escalators[id].forEach((m) => { m.material.color.set(ok ? "#c9ccd6" : "#ff5a5a"); m.material.emissive.set(ok ? "#000000" : "#550000"); });
    }
    for (const [sid, sm] of Object.entries(this.shopMeshes)) {
      const closed = snapshot.closed && snapshot.closed[sid];
      sm.front.material.emissiveIntensity = closed ? 0.05 : 0.55;
      const sale = snapshot.discounts && snapshot.discounts[sid];
      if (sale && !sm.saleTag) {
        const d = document.createElement("div"); d.className = "sale-tag"; d.textContent = `${sale.pct}% OFF`;
        sm.saleTag = new CSS2DObject(d);
        sm.saleTag.position.copy(sm.sign.position).add(new THREE.Vector3(0, 2.6, 0));
        this.floorGroups[sm.shop.floor].add(sm.saleTag);
      } else if (!sale && sm.saleTag) {
        sm.saleTag.removeFromParent(); sm.saleTag.element.remove(); sm.saleTag = null;
      }
    }
    if (snapshot.crowd) this.setCrowd(snapshot.crowd);
  }

  highlightShop(id, on = true) {
    const sm = this.shopMeshes[id];
    if (!sm) return;
    sm.label.element.style.opacity = on ? "1" : "0";
    sm.front.material.emissiveIntensity = on ? 1.4 : 0.55;
  }

  showRoute(waypoints, stops) {
    if (this.routeObj) { this.routeObj.removeFromParent(); this.routeObj.geometry.dispose(); }
    Object.values(this.shopMeshes).forEach((s) => (s.label.element.style.opacity = "0"));
    (stops || []).forEach((s) => this.highlightShop(s.id, true));
    if (!waypoints || waypoints.length < 2) return;
    const path = new THREE.CurvePath();
    for (let i = 1; i < waypoints.length; i++) {
      const a = new THREE.Vector3(...waypoints[i - 1]).add(new THREE.Vector3(0, 0.9, 0));
      const b = new THREE.Vector3(...waypoints[i]).add(new THREE.Vector3(0, 0.9, 0));
      if (a.distanceTo(b) > 0.01) path.add(new THREE.LineCurve3(a, b));
    }
    const geo = new THREE.TubeGeometry(path, Math.max(64, waypoints.length * 12), 0.28, 6, false);
    this.routeObj = new THREE.Mesh(geo, new THREE.MeshBasicMaterial({ color: "#f0b54a", transparent: true, opacity: 0.85 }));
    this.scene.add(this.routeObj);
  }

  moveFamily(waypoints, durationMs) {
    if (!waypoints || !waypoints.length) return;
    const pts = waypoints.map((p) => new THREE.Vector3(p[0], p[1] + 0.6, p[2]));
    const lens = [0];
    for (let i = 1; i < pts.length; i++) lens.push(lens[i - 1] + pts[i].distanceTo(pts[i - 1]));
    this.anim = { pts, lens, total: lens[lens.length - 1] || 1, t0: performance.now(), dur: Math.max(400, durationMs) };
  }

  teleportFamily(pos) {
    this.family.position.set(pos[0] + 5, pos[1] + 0.6, pos[2]);
    this.anim = null;
  }

  agentPos(name) {
    if (name.startsWith("store:")) {
      const sm = this.shopMeshes[name.slice(6)];
      return sm ? sm.door.clone().add(new THREE.Vector3(0, 3, 0)) : new THREE.Vector3();
    }
    const f = this.figures[name];
    return f ? f.getWorldPosition(new THREE.Vector3()).add(new THREE.Vector3(0, 3.2, 0)) : new THREE.Vector3(22, 3, 0);
  }

  beam(from, to, kind) {
    const colors = { direct: "#8fb6ff", broadcast: "#f0b54a", request: "#ff9bc3", response: "#b8e08a" };
    const a = this.agentPos(from);
    if (to === "*") {
      const ring = new THREE.Mesh(new THREE.RingGeometry(0.8, 1.3, 48), new THREE.MeshBasicMaterial({ color: colors.broadcast, transparent: true, side: THREE.DoubleSide }));
      ring.rotation.x = -Math.PI / 2; ring.position.copy(a);
      this.scene.add(ring);
      this.beams.push({ obj: ring, t0: performance.now(), life: 1600, ring: true });
      return;
    }
    const b = this.agentPos(to);
    const mid = a.clone().add(b).multiplyScalar(0.5); mid.y += 6 + a.distanceTo(b) * 0.15;
    const curve = new THREE.QuadraticBezierCurve3(a, mid, b);
    const geo = new THREE.TubeGeometry(curve, 40, 0.18, 5, false);
    const obj = new THREE.Mesh(geo, new THREE.MeshBasicMaterial({ color: colors[kind] || "#fff", transparent: true, opacity: 0.95 }));
    const dot = new THREE.Mesh(new THREE.SphereGeometry(0.55, 12, 10), new THREE.MeshBasicMaterial({ color: colors[kind] || "#fff" }));
    this.scene.add(obj, dot);
    this.beams.push({ obj, dot, curve, t0: performance.now(), life: 1500 });
  }

  bubble(name, text, ms = 3800) {
    const fig = this.figures[name];
    if (!fig) return;
    if (fig.userData.bubble) { fig.userData.bubble.removeFromParent(); fig.userData.bubble.element.remove(); }
    const d = document.createElement("div"); d.className = "bubble"; d.textContent = text.length > 140 ? text.slice(0, 137) + "..." : text;
    const o = new CSS2DObject(d); o.position.y = 9.5;
    fig.add(o); fig.userData.bubble = o;
    setTimeout(() => { if (fig.userData.bubble === o) { o.removeFromParent(); d.remove(); fig.userData.bubble = null; } }, ms);
  }

  // ------------------------------------------------------------------ view
  showFloor(f) {
    this.floorGroups.forEach((g, i) => (g.visible = f === "all" || i <= Number(f)));
    this.roof.visible = f === "all";
    const y = f === "all" ? 8 : Number(f) * FH;
    this.controls.target.set(0, y, 0);
    // hide CSS labels of hidden floors
    this.floorGroups.forEach((g) => g.traverse((o) => { if (o.isCSS2DObject) o.element.style.display = g.visible ? "" : "none"; }));
  }

  setView(mode) {
    this.followFamily = mode === "follow";
    if (!this.followFamily) { this.camera.position.set(70, 85, -150); this.controls.target.set(0, 8, 0); }
  }

  tick() {
    const dt = Math.min(0.05, this.clock.getDelta());
    const now = performance.now();
    const t = now / 1000;
    if (this.anim) {
      const a = this.anim;
      const k = Math.min(1, (now - a.t0) / a.dur);
      const d = k * a.total;
      let i = 1;
      while (i < a.lens.length - 1 && a.lens[i] < d) i++;
      const seg = a.lens[i] - a.lens[i - 1] || 1;
      const p = a.pts[i - 1].clone().lerp(a.pts[i], Math.min(1, (d - a.lens[i - 1]) / seg));
      const prev = this.family.position.clone();
      this.family.position.copy(p);
      const dir = p.clone().sub(prev);
      if (dir.lengthSq() > 1e-4) this.family.rotation.y = Math.atan2(dir.x, dir.z);
      if (k >= 1) this.anim = null;
    }
    // concierge & navigator walk beside the family
    const fp = this.family.position;
    for (const [id, off] of [["concierge", [3, 2.6]], ["navigator", [-2.5, -2.8]]]) {
      const f = this.figures[id];
      if (!f) continue;
      const target = new THREE.Vector3(fp.x + off[0], fp.y, fp.z + off[1]);
      f.position.lerp(target, 1 - Math.pow(0.02, dt));
    }
    // ambient crowd
    for (const n of this.npcs) {
      if (!n.visible) continue;
      const u = n.userData;
      const dx = u.target.x - n.position.x, dz = u.target.z - n.position.z;
      const dist = Math.hypot(dx, dz);
      if (dist < 0.5) u.target = this.randomWalkPoint(u.floor);
      else { n.position.x += (dx / dist) * u.speed * dt; n.position.z += (dz / dist) * u.speed * dt; }
    }
    // beams
    this.beams = this.beams.filter((b) => {
      const k = (now - b.t0) / b.life;
      if (k >= 1) { b.obj.removeFromParent(); b.obj.geometry.dispose(); if (b.dot) b.dot.removeFromParent(); return false; }
      if (b.ring) { const s = 1 + k * 40; b.obj.scale.set(s, s, s); b.obj.material.opacity = 1 - k; }
      else { b.obj.material.opacity = 1 - k * k; b.dot.position.copy(b.curve.getPoint(Math.min(1, k * 1.6))); }
      return true;
    });
    // lift + crescent + fairy lights
    if (this.cab) this.cab.position.y = 2 + (Math.sin(t * 0.35) * 0.5 + 0.5) * 21;
    if (this.crescent) this.crescent.rotation.y = t * 0.4;
    this.scene.traverse((o) => { if (o.userData.twinkle) o.material.opacity = 0.7 + 0.3 * Math.sin(t * 3 + o.id); });
    if (this.followFamily) {
      const desired = fp.clone().add(new THREE.Vector3(26, 28, 34));
      this.camera.position.lerp(desired, 1 - Math.pow(0.05, dt));
      this.controls.target.lerp(fp, 1 - Math.pow(0.02, dt));
    }
    this.controls.update();
    this.renderer.render(this.scene, this.camera);
    this.labels.render(this.scene, this.camera);
  }

  start() {
    const loop = () => { this.tick(); requestAnimationFrame(loop); };
    loop();
  }
}
