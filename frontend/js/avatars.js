// Procedural, animated 3D look-alike avatars. No photos are used at runtime: each person is
// described by a "spec" (skin tone, hair, beard, glasses, outfit, build) taken from their
// reference photo, and built from primitives with a simple skeleton for walk / idle / talk / wave.
import * as THREE from "three";

const M = (color, opts = {}) => new THREE.MeshStandardMaterial({ color, roughness: 0.75, metalness: 0, ...opts });

function stripeTexture(base, line, vertical = true, n = 18) {
  const c = document.createElement("canvas"); c.width = c.height = 128;
  const g = c.getContext("2d"); g.fillStyle = base; g.fillRect(0, 0, 128, 128);
  g.fillStyle = line;
  for (let i = 0; i < n; i++) vertical ? g.fillRect(i * 128 / n, 0, 1.6, 128) : g.fillRect(0, i * 128 / n, 128, 1.6);
  const t = new THREE.CanvasTexture(c); t.wrapS = t.wrapT = THREE.RepeatWrapping; t.colorSpace = THREE.SRGBColorSpace; return t;
}
function laceTexture() {
  const c = document.createElement("canvas"); c.width = c.height = 128;
  const g = c.getContext("2d"); g.fillStyle = "#f4f1ea"; g.fillRect(0, 0, 128, 128);
  g.strokeStyle = "#d6d0c4"; g.lineWidth = 2;
  for (let y = 8; y < 128; y += 16) for (let x = 8; x < 128; x += 16) { g.beginPath(); g.arc(x + (y % 32 ? 8 : 0), y, 5, 0, Math.PI * 2); g.stroke(); }
  const t = new THREE.CanvasTexture(c); t.wrapS = t.wrapT = THREE.RepeatWrapping; t.repeat.set(2, 2); t.colorSpace = THREE.SRGBColorSpace; return t;
}
function printTexture() {          // white tee with a dark floral line print (Rameen)
  const c = document.createElement("canvas"); c.width = c.height = 128;
  const g = c.getContext("2d"); g.fillStyle = "#f2f0ec"; g.fillRect(0, 0, 128, 128);
  g.strokeStyle = "#3a3a3a"; g.lineWidth = 2;
  for (let i = 0; i < 14; i++) { g.beginPath(); g.arc(30 + (i * 37) % 70, 20 + (i * 23) % 90, 6 + (i % 3) * 3, 0, Math.PI * 1.6); g.stroke(); }
  const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; return t;
}

const capsule = (r, len, mat, seg = 10) => new THREE.Mesh(new THREE.CapsuleGeometry(r, len, 4, seg), mat);
const sphere = (r, mat, ws = 18, hs = 14, ...rest) => new THREE.Mesh(new THREE.SphereGeometry(r, ws, hs, ...rest), mat);
const box = (w, h, d, mat) => new THREE.Mesh(new THREE.BoxGeometry(w, h, d), mat);
const cyl = (rt, rb, h, mat, seg = 18, open = false) => new THREE.Mesh(new THREE.CylinderGeometry(rt, rb, h, seg, 1, open), mat);

// --------------------------------------------------------------------------- people
// Specs derived from the reference photos the team supplied (photos are not shipped).
export const PEOPLE = {
  hamza: {
    name: "Ch Hamza Younas", skin: "#d29579", hair: "#17110d", hairStyle: "quiff", beard: "full", build: 1.12, height: 1.0,
    top: { kind: "tee", color: "#1b1b1d" }, bottom: { kind: "trousers", color: "#d9cdb2", wide: 1.08 }, shoes: "#2b2724",
    extras: ["phone"], muscular: true,
  },
  abdullah: {
    name: "Muhammad Abdullah", skin: "#cf8f72", hair: "#15100c", hairStyle: "fringe", beard: "full", build: 0.96, height: 1.03,
    top: { kind: "shirt", color: "#b9d3ef", stripe: "#7fa6d6" }, bottom: { kind: "trousers", color: "#f3f1ea", wide: 1.1 },
    shoes: "#4a3b31", extras: ["watch"],
  },
  rida: {
    name: "Rida Fatima", skin: "#d99a76", hair: "#111", hairStyle: "hijab", hijab: "#121214", beard: "none", build: 0.88, height: 0.95,
    top: { kind: "vest_lace", color: "#151517" }, bottom: { kind: "trousers", color: "#151517" }, shoes: "#f5f5f2",
    extras: ["earrings", "handbag"],
  },
  rameen: {
    name: "Rameen Fatima", skin: "#dfa68e", hair: "#2a1a12", hairStyle: "curly", beard: "none", build: 0.9, height: 0.93,
    glasses: "#7a5a3a", top: { kind: "puffer", color: "#23262d" }, bottom: { kind: "trousers", color: "#141416", wide: 1.25 },
    shoes: "#f2f2ee", extras: ["backpack"],
  },
  zeeshan: {
    name: "Sir Zeeshan Hussain", skin: "#c08c70", hair: "#1a1512", hairStyle: "receding", beard: "stubble", build: 1.16, height: 1.0, belly: true,
    top: { kind: "kameez_blazer", color: "#1c1d22", kameez: "#e8dfcc" }, bottom: { kind: "shalwar", color: "#e3d9c4" },
    shoes: "#8a5330", extras: [],
  },
  // supporting cast (generic, not real people)
  guard: { name: "Mall Ops", skin: "#b07f5f", hair: "#111", hairStyle: "cap", cap: "#1f2b4a", beard: "moustache", build: 1.05, height: 1.0,
    top: { kind: "shirt", color: "#2d3d66" }, bottom: { kind: "trousers", color: "#1d2236" }, shoes: "#111", extras: ["radio"] },
  treasurer: { name: "Treasurer", skin: "#d2a07e", hair: "#20140e", hairStyle: "bun", beard: "none", build: 0.88, height: 0.95,
    top: { kind: "kameez", color: "#2f8f86" }, bottom: { kind: "shalwar", color: "#e9e2d0" }, shoes: "#6b4a33", dupatta: "#f0c76b", extras: [] },
  scout: { name: "Deal Scout", skin: "#c99373", hair: "#1a1410", hairStyle: "short", beard: "stubble", build: 0.95, height: 0.98,
    top: { kind: "hoodie", color: "#d65a93" }, bottom: { kind: "trousers", color: "#2d3550" }, shoes: "#f0f0f0", extras: ["phone"] },
  wife: { name: "Family", skin: "#d8a782", hair: "#1a110c", hairStyle: "long", beard: "none", build: 0.86, height: 0.94,
    top: { kind: "kameez", color: "#c95b84" }, bottom: { kind: "shalwar", color: "#f1d9e2" }, shoes: "#c9a14a", dupatta: "#f4c3d6", extras: [] },
  ammi: { name: "Family", skin: "#c99572", hair: "#5a5452", hairStyle: "hijab", hijab: "#efe9df", beard: "none", build: 0.98, height: 0.9,
    top: { kind: "kameez", color: "#6f7fa8" }, bottom: { kind: "shalwar", color: "#e6e2da" }, shoes: "#4b3a2e", extras: [] },
  kid1: { name: "Family", skin: "#d9a984", hair: "#1a120d", hairStyle: "short", beard: "none", build: 0.8, height: 0.62,
    top: { kind: "tee", color: "#f0b54a" }, bottom: { kind: "trousers", color: "#3f5f8f" }, shoes: "#e44", extras: [] },
  kid2: { name: "Family", skin: "#dcae8a", hair: "#21150f", hairStyle: "long", beard: "none", build: 0.78, height: 0.58,
    top: { kind: "kameez", color: "#7da04a" }, bottom: { kind: "shalwar", color: "#f2efe4" }, shoes: "#d23c77", extras: [] },
};

// --------------------------------------------------------------------------- builder
export function buildAvatar(spec) {
  const root = new THREE.Group();
  const body = new THREE.Group(); root.add(body);
  const H = spec.height || 1, W = spec.build || 1;
  body.scale.set(H, H, H);
  const skin = M(spec.skin, { roughness: 0.6 });
  const hairM = M(spec.hair, { roughness: 0.9 });
  const top = spec.top, bot = spec.bottom;
  let topM = M(top.color);
  if (top.kind === "shirt" && top.stripe) topM = M("#ffffff", { map: stripeTexture(top.color, top.stripe) });
  const botM = M(bot.color);
  const shoeM = M(spec.shoes, { roughness: 0.5 });

  const hips = new THREE.Group(); hips.position.y = 0.98; body.add(hips);
  const torso = new THREE.Group(); hips.add(torso);

  // torso
  const chestW = 0.19 * W;
  const chest = capsule(chestW, 0.28, topM, 14); chest.scale.set(1, 1, 0.62); chest.position.y = 0.28; chest.castShadow = true; torso.add(chest);
  const pelvis = capsule(0.15 * Math.max(0.95, W * 0.95), 0.08, botM); pelvis.scale.set(1, 1, 0.66); pelvis.position.y = 0.0; torso.add(pelvis);
  if (spec.belly) { const belly = sphere(0.17 * W, topM); belly.scale.set(1, 0.9, 0.72); belly.position.set(0, 0.2, 0.03); torso.add(belly); }

  // outfit details on the torso
  if (top.kind === "puffer") {
    chest.scale.set(1.12, 1.02, 0.78);
    for (let i = 0; i < 5; i++) { const r = new THREE.Mesh(new THREE.TorusGeometry(chestW * 1.08, 0.018, 6, 24), topM);
      r.rotation.x = Math.PI / 2; r.scale.set(1, 0.7, 1); r.position.y = 0.16 + i * 0.075; torso.add(r); }
    const tee = new THREE.Mesh(new THREE.PlaneGeometry(0.11, 0.34), M("#fff", { map: printTexture() }));
    tee.position.set(0, 0.32, chestW * 0.82); torso.add(tee);
    const hem = cyl(chestW * 1.1, chestW * 1.12, 0.12, topM); hem.scale.z = 0.75; hem.position.y = 0.07; torso.add(hem);
  }
  if (top.kind === "vest_lace") {           // black long vest over white lace (Rida)
    const lace = M("#fff", { map: laceTexture() });
    chest.material = lace;
    const vest = capsule(chestW * 1.04, 0.3, topM, 14); vest.scale.set(1, 1, 0.66); vest.position.y = 0.31; torso.add(vest);
    const skirt = cyl(0.2, 0.27, 0.5, topM, 20, true); skirt.scale.z = 0.72; skirt.position.y = -0.18; torso.add(skirt);
    for (let i = 0; i < 4; i++) { const b = sphere(0.012, M("#e9e4d8", { metalness: 0.6, roughness: 0.3 })); b.position.set(0, 0.42 - i * 0.1, chestW * 0.67); torso.add(b); }
  }
  if (top.kind === "kameez" || top.kind === "kameez_blazer") {
    const km = M(top.kameez || top.color);
    const skirt = cyl(0.19 * W, 0.26 * W, 0.62, km, 22, true); skirt.scale.z = 0.72; skirt.position.y = -0.26; torso.add(skirt);
    if (top.kind === "kameez_blazer") {
      chest.material = km;
      const blazer = M(top.color, { roughness: 0.55 });
      const L = box(0.15 * W, 0.5, 0.25 * W, blazer); L.position.set(-0.11 * W, 0.3, 0); torso.add(L);
      const R = L.clone(); R.position.x = 0.11 * W; torso.add(R);
      const back = box(0.36 * W, 0.5, 0.06, blazer); back.position.set(0, 0.3, -0.1 * W); torso.add(back);
      const coatTail = cyl(0.22 * W, 0.25 * W, 0.16, blazer, 20, true); coatTail.scale.z = 0.7; coatTail.position.y = 0.0; torso.add(coatTail);
      const collar = cyl(0.055, 0.06, 0.05, km); collar.position.y = 0.6; torso.add(collar);
      for (let i = 0; i < 3; i++) { const b = sphere(0.008, M("#d8d0bd")); b.position.set(0, 0.52 - i * 0.07, chestW * 0.64); torso.add(b); }
    }
  }
  if (spec.dupatta) {
    const d = new THREE.Mesh(new THREE.TorusGeometry(0.17 * W, 0.035, 8, 22, Math.PI * 1.2), M(spec.dupatta, { side: THREE.DoubleSide }));
    d.rotation.set(Math.PI / 2.3, 0, Math.PI * 0.9); d.position.set(0, 0.5, 0.02); torso.add(d);
  }
  if (top.kind === "hoodie") { const hood = sphere(0.14, topM, 14, 10, 0, Math.PI * 2, 0, Math.PI / 2); hood.rotation.x = -2.2; hood.position.set(0, 0.56, -0.1); torso.add(hood); }
  if (top.kind === "shirt") { const col = cyl(0.062, 0.075, 0.05, topM); col.position.set(0, 0.6, 0.0); torso.add(col); }

  // neck + head
  const neck = cyl(0.048 * Math.max(1, W * 0.95), 0.055 * Math.max(1, W * 0.95), 0.12, skin); neck.position.y = 0.62; torso.add(neck);
  const head = new THREE.Group(); head.position.y = 0.765; torso.add(head);
  const skull = sphere(0.118, skin, 24, 18); skull.scale.set(0.9, 1.06, 0.98); skull.castShadow = true; head.add(skull);
  const jaw = sphere(0.1, skin, 18, 12); jaw.scale.set(0.86, 0.75, 0.9); jaw.position.set(0, -0.05, 0.012); head.add(jaw);
  if (spec.face) {          // painted likeness (derived from the reference photo) wrapped on the 3D head
    const tex = new THREE.TextureLoader().load(`/static/assets/faces/${spec.face}.png`);
    tex.colorSpace = THREE.SRGBColorSpace; tex.anisotropy = 4;
    const patch = new THREE.Mesh(new THREE.SphereGeometry(0.1195, 32, 24, Math.PI / 2 - 0.98, 1.96, Math.PI * 0.2, Math.PI * 0.64),
      new THREE.MeshStandardMaterial({ map: tex, transparent: true, roughness: 0.7, alphaTest: 0.03 }));
    patch.scale.copy(skull.scale); patch.position.copy(skull.position); head.add(patch);
    head.scale.setScalar(1.16);
  }
  const ears = [-1, 1].map((s) => { const e = sphere(0.025, skin, 8, 8); e.scale.set(0.5, 1, 0.8); e.position.set(s * 0.104, 0, 0); head.add(e); return e; });
  // face
  const white = M("#f7f4ef", { roughness: 0.3 }), iris = M("#2b1d14", { roughness: 0.2 });
  if (!spec.face) [-1, 1].forEach((s) => {
    const eye = sphere(0.0135, white, 10, 8); eye.scale.set(1.1, 0.62, 0.5); eye.position.set(s * 0.039, 0.015, 0.103); head.add(eye);
    const p = sphere(0.0072, iris, 8, 6); p.position.set(s * 0.039, 0.014, 0.1105); head.add(p);
    const brow = box(0.04, 0.009 + (spec.beard === "full" ? 0.004 : 0), 0.01, hairM); brow.position.set(s * 0.04, 0.042, 0.106); brow.rotation.z = -s * 0.08; head.add(brow);
  });
  const nose = spec.face ? new THREE.Group() : new THREE.Mesh(new THREE.ConeGeometry(0.014, 0.045, 8), skin); nose.position.set(0, -0.005, 0.118); nose.rotation.x = 0.35; head.add(nose);
  const lips = box(0.04, 0.009, 0.01, M(spec.beard === "none" ? "#a5524f" : "#7a4038")); lips.position.set(0, -0.05, 0.113); lips.visible = !spec.face; head.add(lips);
  const mouth = lips;

  // hair styles
  const addHair = (mesh) => { mesh.material = hairM; mesh.castShadow = true; head.add(mesh); return mesh; };
  switch (spec.hairStyle) {
    case "quiff": {          // voluminous swept-back hair (Hamza)
      const cap = addHair(sphere(0.126, hairM, 20, 12, 0, Math.PI * 2, 0, Math.PI / 2.1)); cap.scale.set(0.95, 1.05, 1.05); cap.position.set(0, 0.025, -0.008);
      const quiff = addHair(sphere(0.085, hairM, 16, 10)); quiff.scale.set(1.25, 0.75, 1.1); quiff.position.set(0, 0.11, 0.035);
      const back = addHair(sphere(0.122, hairM, 18, 12, Math.PI / 2 + 1.1, Math.PI * 2 - 2.2, Math.PI * 0.3, Math.PI * 0.32)); back.scale.set(0.96, 1.04, 1.02);
      break;
    }
    case "fringe": {         // side-swept fringe (Abdullah)
      const cap = addHair(sphere(0.124, hairM, 20, 12, 0, Math.PI * 2, 0, Math.PI / 2)); cap.scale.set(0.95, 1.05, 1.02); cap.position.y = 0.02;
      const fr = addHair(sphere(0.07, hairM, 14, 8)); fr.scale.set(1.5, 0.55, 0.7); fr.position.set(-0.015, 0.085, 0.07); fr.rotation.z = 0.25;
      break;
    }
    case "curly": {          // shoulder-length dark curls (Rameen)
      const cap = addHair(sphere(0.13, hairM, 18, 12, 0, Math.PI * 2, 0, Math.PI / 1.9)); cap.scale.set(1, 1.06, 1.04); cap.position.y = 0.02;
      for (let i = 0; i < 64; i++) {           // curls fall around the sides/back to the shoulders
        const a = -1.25 * Math.PI / 2 + (i % 16) / 15 * 1.25 * Math.PI, row = Math.floor(i / 16);
        const ang = a + Math.PI;                   // centred on the back of the head
        const r = 0.118 + row * 0.012 + ((i * 7) % 5) * 0.003;
        const c = addHair(sphere(0.026 + ((i * 3) % 4) * 0.004, hairM, 8, 6));
        c.position.set(Math.sin(ang) * r, 0.05 - row * 0.065 - ((i * 5) % 3) * 0.01, Math.cos(ang) * r * 0.95 - 0.015);
      }
      const bang = addHair(sphere(0.06, hairM, 12, 8)); bang.scale.set(1.7, 0.5, 0.7); bang.position.set(0.02, 0.085, 0.075); bang.rotation.z = -0.2;
      break;
    }
    case "receding": {       // short, thinning on top (Sir Zeeshan)
      const back = addHair(sphere(0.121, hairM, 18, 12, Math.PI / 2 + 1.0, Math.PI * 2 - 2.0, Math.PI * 0.12, Math.PI * 0.42)); back.scale.set(0.93, 1.06, 1.0);
      const top_ = addHair(sphere(0.12, hairM, 16, 8, 0, Math.PI * 2, 0, Math.PI * 0.16)); top_.scale.set(0.9, 1.05, 0.9); top_.position.set(0, 0.006, -0.03);
      break;
    }
    case "hijab": {
      const hm = M(spec.hijab, { roughness: 0.85, side: THREE.DoubleSide });
      const crown = sphere(0.134, hm, 24, 12, 0, Math.PI * 2, 0, Math.PI * 0.3); crown.scale.set(0.95, 1.08, 1.05); crown.position.y = 0.012; head.add(crown);
      const wrap = sphere(0.136, hm, 24, 16, Math.PI / 2 + 0.75, Math.PI * 2 - 1.5, Math.PI * 0.2, Math.PI * 0.68); wrap.scale.set(0.95, 1.08, 1.05); wrap.position.y = 0.01; head.add(wrap);
      const chin = new THREE.Mesh(new THREE.TorusGeometry(0.1, 0.03, 8, 24, Math.PI), hm); chin.rotation.set(Math.PI / 2 + 0.35, 0, 0); chin.position.set(0, -0.1, 0.0); head.add(chin);
      const drape = cyl(0.13, 0.27 * W, 0.3, hm, 24, true); drape.position.set(0, -0.27, -0.01); drape.scale.z = 0.8; head.add(drape);
      const tail = box(0.1, 0.5, 0.02, hm); tail.position.set(0.17 * W, -0.45, 0.1); tail.rotation.z = 0.12; head.add(tail);
      hairM.color.set(spec.hijab);
      break;
    }
    case "cap": {
      const capM = M(spec.cap);
      const c = sphere(0.128, capM, 18, 10, 0, Math.PI * 2, 0, Math.PI / 2); c.position.y = 0.035; head.add(c);
      const brim = cyl(0.09, 0.09, 0.012, capM); brim.scale.z = 0.7; brim.position.set(0, 0.04, 0.11); head.add(brim);
      break;
    }
    case "bun": {
      const cap = addHair(sphere(0.124, hairM, 18, 12, 0, Math.PI * 2, 0, Math.PI / 1.9)); cap.position.y = 0.02;
      const bun = addHair(sphere(0.05, hairM)); bun.position.set(0, 0.06, -0.12);
      break;
    }
    case "long": {
      const cap = addHair(sphere(0.125, hairM, 18, 12, 0, Math.PI * 2, 0, Math.PI / 1.9)); cap.position.y = 0.02;
      const fall = addHair(box(0.2, 0.32, 0.06, hairM)); fall.position.set(0, -0.13, -0.09);
      break;
    }
    default: {
      const cap = addHair(sphere(0.123, hairM, 18, 12, 0, Math.PI * 2, 0, Math.PI / 2.2)); cap.position.y = 0.02;
    }
  }
  // beards
  if (!spec.face && (spec.beard === "full" || spec.beard === "stubble")) {
    const bm = spec.beard === "full" ? hairM : M(spec.hair, { transparent: true, opacity: 0.35 });
    const b = sphere(0.104, bm, 22, 12, 0, Math.PI, Math.PI * 0.58, Math.PI * 0.34);
    b.rotation.y = -Math.PI / 2; b.scale.set(0.9, 1.0, 1.0); b.position.set(0, -0.012, 0.012); head.add(b);
    if (spec.beard === "full") {
      const chin = sphere(0.05, hairM, 12, 8); chin.scale.set(1.35, 0.8, 0.9); chin.position.set(0, -0.098, 0.05); head.add(chin);
      [-1, 1].forEach((s) => { const sb = box(0.014, 0.07, 0.04, hairM); sb.position.set(s * 0.1, -0.01, 0.02); head.add(sb); });
      const mous = new THREE.Mesh(new THREE.TorusGeometry(0.026, 0.006, 6, 14, Math.PI), hairM); mous.position.set(0, -0.048, 0.112); head.add(mous);
    }
  }
  if (spec.beard === "moustache") { const m = box(0.06, 0.014, 0.02, hairM); m.position.set(0, -0.034, 0.108); head.add(m); }
  if (spec.glasses && !spec.face) {
    const gm = M(spec.glasses, { metalness: 0.6, roughness: 0.3 });
    [-1, 1].forEach((s) => { const r = new THREE.Mesh(new THREE.TorusGeometry(0.024, 0.0035, 6, 18), gm); r.position.set(s * 0.04, 0.014, 0.118); head.add(r);
      const arm = box(0.004, 0.004, 0.1, gm); arm.position.set(s * 0.067, 0.016, 0.07); head.add(arm); });
    const br = box(0.03, 0.004, 0.004, gm); br.position.set(0, 0.018, 0.12); head.add(br);
  }
  if (spec.extras.includes("earrings")) [-1, 1].forEach((s) => { const e = new THREE.Mesh(new THREE.TorusGeometry(0.012, 0.003, 6, 12), M("#d4a62a", { metalness: 0.9, roughness: 0.25 })); e.position.set(s * 0.1, -0.04, 0.03); head.add(e); });

  // arms
  const longSleeve = ["shirt", "puffer", "vest_lace", "kameez", "kameez_blazer", "hoodie"].includes(top.kind);
  const sleeveM = top.kind === "vest_lace" ? M("#fff", { map: laceTexture() }) : top.kind === "kameez_blazer" ? M(top.color, { roughness: 0.55 }) : topM;
  const armThick = (top.kind === "puffer" ? 0.06 : 0.047) * (W > 1.05 ? W * 1.05 : 1);
  const arms = [-1, 1].map((s) => {
    const sh = new THREE.Group(); sh.position.set(s * (chestW + 0.035), 0.52, 0); torso.add(sh);
    const upper = capsule(armThick, 0.2, sleeveM); upper.position.y = -0.14; upper.castShadow = true; sh.add(upper);
    if (!longSleeve) { const sl = capsule(armThick * 1.28, 0.06, topM); sl.position.y = -0.06; sh.add(sl); upper.material = skin; }
    const elbow = new THREE.Group(); elbow.position.y = -0.29; sh.add(elbow);
    const fore = capsule(armThick * 0.88, 0.2, longSleeve ? sleeveM : skin); fore.position.y = -0.12; elbow.add(fore);
    if (top.kind === "vest_lace") { const cuff = cyl(armThick * 1.3, armThick * 0.9, 0.08, sleeveM); cuff.position.y = -0.21; elbow.add(cuff); }
    const hand = sphere(0.04, skin, 10, 8); hand.scale.set(0.8, 1.1, 0.6); hand.position.y = -0.27; elbow.add(hand);
    sh.rotation.z = s * 0.06;
    return { sh, elbow, hand };
  });
  if (spec.extras.includes("watch")) { const w = cyl(0.045, 0.045, 0.025, M("#222", { metalness: 0.7 })); w.position.y = -0.22; arms[0].elbow.add(w); }
  if (spec.extras.includes("phone")) { const p = box(0.04, 0.08, 0.008, M("#c8c8c8", { metalness: 0.7, roughness: 0.25 })); p.position.set(0, -0.3, 0.03); arms[1].elbow.add(p); }
  if (spec.extras.includes("radio")) { const p = box(0.035, 0.09, 0.025, M("#111")); p.position.set(0.17 * W, 0.42, 0.11); torso.add(p); }
  if (spec.extras.includes("handbag")) {
    const bag = new THREE.Group(); const bm = M("#141416", { roughness: 0.4 });
    const b = box(0.17, 0.11, 0.06, bm); bag.add(b);
    const flap = box(0.17, 0.06, 0.065, bm); flap.position.y = 0.03; bag.add(flap);
    const clasp = new THREE.Mesh(new THREE.TorusGeometry(0.015, 0.004, 6, 12), M("#c9c9c9", { metalness: 0.9, roughness: 0.2 })); clasp.position.set(0, 0.02, 0.035); bag.add(clasp);
    const strap = new THREE.Mesh(new THREE.TorusGeometry(0.15, 0.005, 4, 20, Math.PI), M("#2b1d14")); strap.position.y = 0.04; bag.add(strap);
    bag.position.set(0, -0.36, 0.06); arms[0].elbow.add(bag);
  }
  if (spec.extras.includes("backpack")) { const bp = capsule(0.13, 0.18, M("#111214")); bp.scale.set(1, 1, 0.55); bp.position.set(0, 0.32, -0.17); torso.add(bp); }

  // legs
  const shalwar = bot.kind === "shalwar";
  const legR = (shalwar ? 0.085 : 0.066) * Math.max(1, (bot.wide || 1) * 0.95) * (W > 1.05 ? 1.05 : 1);
  const legs = [-1, 1].map((s) => {
    const hip = new THREE.Group(); hip.position.set(s * 0.095 * Math.max(1, W * 0.95), 0, 0); hips.add(hip);
    const thigh = capsule(legR, 0.32, botM); thigh.position.y = -0.24; thigh.castShadow = true; hip.add(thigh);
    const knee = new THREE.Group(); knee.position.y = -0.47; hip.add(knee);
    const shin = capsule(legR * (bot.wide ? 1.05 : 0.88), 0.3, botM); shin.position.y = -0.2; knee.add(shin);
    if (shalwar) { const cuff = cyl(0.045, 0.06, 0.05, botM); cuff.position.y = -0.4; knee.add(cuff); }
    const ankle = new THREE.Group(); ankle.position.y = -0.46; knee.add(ankle);
    const foot = box(0.085, 0.055, 0.21, shoeM); foot.position.set(0, -0.02, 0.045); foot.castShadow = true; ankle.add(foot);
    if (spec.shoes === "#8a5330") { const strap = box(0.09, 0.02, 0.05, M("#6b3c20")); strap.position.set(0, 0.012, 0.08); ankle.add(strap); }
    return { hip, knee, ankle };
  });

  root.traverse((o) => { if (o.isMesh) o.castShadow = true; });
  const rig = { root, body, hips, torso, head, arms, legs, mouth, phase: Math.random() * 6, talk: 0, wave: 0, speed: 0, H };
  return rig;
}

// --------------------------------------------------------------------------- animation
export function animateAvatar(rig, dt, t) {
  const v = rig.speed;                         // world units / s
  const walking = v > 0.05;
  const k = Math.min(1, v / 1.6);
  rig.phase += dt * (walking ? 2.2 + v * 2.6 : 0);
  const p = rig.phase;
  const sw = walking ? 0.55 * k + 0.12 : 0;
  rig.legs.forEach((l, i) => {
    const s = i ? -1 : 1;
    const a = Math.sin(p) * s;
    l.hip.rotation.x = a * sw;
    l.knee.rotation.x = walking ? Math.max(0, -Math.sin(p + (i ? Math.PI : 0)) ) * 0.9 * k + 0.05 : 0;
    l.ankle.rotation.x = walking ? -l.hip.rotation.x * 0.3 : 0;
  });
  rig.arms.forEach((a, i) => {
    const s = i ? 1 : -1;
    a.sh.rotation.x = walking ? Math.sin(p) * s * sw * 0.9 : Math.sin(t * 1.3 + i) * 0.03;
    a.elbow.rotation.x = walking ? -0.35 - 0.2 * k : -0.12;
  });
  rig.hips.position.y = 0.98 + (walking ? Math.abs(Math.cos(p)) * 0.035 * k : Math.sin(t * 2) * 0.004);
  rig.torso.rotation.y = walking ? Math.sin(p) * 0.08 * k : 0;
  rig.torso.rotation.x = walking ? 0.05 * k : 0;
  // talking: head nods, mouth moves, right hand gestures
  if (rig.talk > 0) {
    rig.talk -= dt;
    rig.head.rotation.x = Math.sin(t * 7) * 0.06;
    rig.head.rotation.y = Math.sin(t * 2.1) * 0.15;
    rig.mouth.scale.y = 1 + Math.abs(Math.sin(t * 16)) * 2.6;
    if (!walking) { rig.arms[1].sh.rotation.x = -0.5 + Math.sin(t * 4) * 0.15; rig.arms[1].elbow.rotation.x = -0.9; rig.arms[1].sh.rotation.z = 0.15; }
  } else {
    rig.head.rotation.x *= 0.9; rig.head.rotation.y *= 0.9; rig.mouth.scale.y = 1; rig.arms[1].sh.rotation.z = 0.06;
  }
  if (rig.wave > 0) {
    rig.wave -= dt;
    rig.arms[0].sh.rotation.z = -2.5; rig.arms[0].sh.rotation.x = 0; rig.arms[0].elbow.rotation.x = 0;
    rig.arms[0].elbow.rotation.z = Math.sin(t * 10) * 0.5;
  } else { rig.arms[0].sh.rotation.z = -0.06; rig.arms[0].elbow.rotation.z = 0; }
}

// --------------------------------------------------------------------------- portraits (rendered from the 3D model)
let _pr = null;
export function renderPortrait(spec, size = 160) {
  if (!_pr) {
    _pr = { renderer: new THREE.WebGLRenderer({ antialias: true, alpha: true, preserveDrawingBuffer: true }), scene: new THREE.Scene(),
            camera: new THREE.PerspectiveCamera(24, 1, 0.05, 20) };
    _pr.renderer.setSize(size, size); _pr.renderer.outputColorSpace = THREE.SRGBColorSpace;
    _pr.scene.add(new THREE.HemisphereLight("#fff6e8", "#40446a", 1.6));
    const d = new THREE.DirectionalLight("#ffffff", 2.2); d.position.set(1, 2, 3); _pr.scene.add(d);
  }
  const rig = buildAvatar(spec);
  _pr.scene.add(rig.root);
  const headY = (0.98 + 0.79) * rig.H;
  _pr.camera.position.set(0.25, headY + 0.08, 1.25); _pr.camera.lookAt(0, headY - 0.02, 0);
  _pr.renderer.render(_pr.scene, _pr.camera);
  const url = _pr.renderer.domElement.toDataURL("image/png");
  _pr.scene.remove(rig.root);
  rig.root.traverse((o) => { if (o.isMesh) { o.geometry.dispose(); } });
  return url;
}
