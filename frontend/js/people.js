// 3D look-alike people. Each team member has a textured 3D model reconstructed from their photo
// with the open-source TRELLIS image-to-3D model (assets/models/<id>.glb). The photos themselves are
// never shipped or shown. Static meshes are auto-rigged here at load time: a humanoid skeleton is
// fitted to the mesh (crotch, knees, shoulders, elbows, neck found from vertex slices) and every
// vertex gets smooth skin weights, so the same procedural walk / idle / talk cycle drives them all.
// When a model is missing, the procedural avatar from avatars.js is used instead.
import * as THREE from "three";
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";
import { PEOPLE, buildAvatar, animateAvatar } from "./avatars.js";

const loader = new GLTFLoader();
const smooth = (a, b, x) => { const t = Math.min(1, Math.max(0, (x - a) / (b - a))); return t * t * (3 - 2 * t); };

// ------------------------------------------------------------------ skeleton fitting
function fitSkeleton(pos, H) {
  const n = pos.count, ys = new Float32Array(n), xs = new Float32Array(n), zs = new Float32Array(n);
  for (let i = 0; i < n; i++) { xs[i] = pos.getX(i); ys[i] = pos.getY(i); zs[i] = pos.getZ(i); }
  const slab = (y0, y1) => { const out = []; for (let i = 0; i < n; i++) if (ys[i] >= y0 && ys[i] < y1) out.push(i); return out; };
  const median = (arr) => { if (!arr.length) return 0; const s = [...arr].sort((a, b) => a - b); return s[s.length >> 1]; };

  // crotch: lowest slice (above the shins) that has geometry on the centre line
  let crotch = 0.46 * H;
  for (let y = 0.2 * H; y < 0.56 * H; y += 0.01 * H) {
    const idx = slab(y, y + 0.012 * H);
    if (idx.some((i) => Math.abs(xs[i]) < 0.012 * H)) { crotch = y; break; }
  }
  crotch = Math.min(0.52 * H, Math.max(0.38 * H, crotch));
  const knee = crotch * 0.55;
  const legIdx = slab(0.22 * H, 0.3 * H);
  const legX = Math.max(0.035 * H, median(legIdx.map((i) => Math.abs(xs[i]))));
  const legZ = median(legIdx.map((i) => zs[i]));

  // torso half-width vs arm: find the empty gap between body and arm in chest/waist slices
  const gaps = [];
  for (let y = 0.56 * H; y < 0.74 * H; y += 0.02 * H) {
    for (const side of [1, -1]) {
      const bins = new Uint8Array(80), bw = 0.004 * H;
      for (const i of slab(y, y + 0.02 * H)) { const d = xs[i] * side; if (d > 0) { const b = Math.floor(d / bw); if (b < 80) bins[b] = 1; } }
      let seen = false;
      for (let b = Math.floor(0.07 * H / bw); b < 78; b++) {
        if (bins[b]) seen = true;
        else if (seen && !bins[b + 1]) { gaps.push(b * bw); break; }
      }
    }
  }
  const armInner = gaps.length >= 3 ? median(gaps) : 0.115 * H;
  const shY = 0.8 * H;
  const shIdx = slab(0.76 * H, 0.8 * H);
  const shX = Math.max(0.09 * H, 0.78 * Math.max(...shIdx.map((i) => Math.abs(xs[i])), 0.12 * H));
  const shZ = median(shIdx.map((i) => zs[i]));
  return { crotch, knee, legX, legZ, armInner, shY, shX, shZ, elbowY: 0.62 * H, neckY: 0.855 * H, xs, ys, zs };
}

// bones: 0 root, 1 hips, 2 spine, 3 chest, 4 head, 5 L upper arm, 6 L forearm, 7 R upper arm, 8 R forearm,
//        9 L thigh, 10 L shin, 11 R thigh, 12 R shin      (L = +x)
function buildBones(f, H) {
  const B = Array.from({ length: 13 }, () => new THREE.Bone());
  const set = (i, parent, x, y, z) => { B[i].position.set(x, y, z); if (parent >= 0) B[parent].add(B[i]); };
  const hipY = f.crotch + 0.04 * H;
  set(0, -1, 0, 0, 0);
  set(1, 0, 0, hipY, f.legZ);
  set(2, 1, 0, 0.6 * H - hipY, 0);
  set(3, 2, 0, 0.14 * H, 0);
  set(4, 3, 0, f.neckY - 0.74 * H, 0);
  set(5, 3, f.shX, f.shY - 0.74 * H, f.shZ - f.legZ);
  set(6, 5, 0.01 * H, f.elbowY - f.shY, 0);
  set(7, 3, -f.shX, f.shY - 0.74 * H, f.shZ - f.legZ);
  set(8, 7, -0.01 * H, f.elbowY - f.shY, 0);
  set(9, 1, f.legX, f.crotch - hipY, 0);
  set(10, 9, 0, f.knee - f.crotch, 0);
  set(11, 1, -f.legX, f.crotch - hipY, 0);
  set(12, 11, 0, f.knee - f.crotch, 0);
  return B;
}

function skinWeights(f, H, n) {
  const idx = new Uint16Array(n * 4), wts = new Float32Array(n * 4);
  for (let i = 0; i < n; i++) {
    const x = f.xs[i], y = f.ys[i], ax = Math.abs(x);
    const w = new Map();
    const add = (b, v) => { if (v > 1e-4) w.set(b, (w.get(b) || 0) + v); };
    // arms: outside the torso gap, between hand and shoulder
    let arm = 0;
    if (y < 0.75 * H && y > 0.3 * H) arm = smooth(f.armInner - 0.006 * H, f.armInner + 0.01 * H, ax);
    else if (y >= 0.75 * H && y < 0.85 * H) arm = smooth(f.shX * 0.75, f.shX * 1.05, ax) * (1 - smooth(0.8 * H, 0.85 * H, y));
    // legs: below the crotch, split left/right with a soft centre (skirts / kameez stay between legs)
    const leg = y < f.crotch + 0.03 * H ? 1 - smooth(f.crotch - 0.05 * H, f.crotch + 0.03 * H, y) : 0;
    const rest = Math.max(0, 1 - arm - leg);
    if (arm > 0) {
      const fore = smooth(f.elbowY + 0.03 * H, f.elbowY - 0.03 * H, y);
      const [u, l] = x > 0 ? [5, 6] : [7, 8];
      add(u, arm * (1 - fore)); add(l, arm * fore);
    }
    if (leg > 0) {
      const left = smooth(-0.03 * H, 0.03 * H, x);
      const shin = smooth(f.knee + 0.035 * H, f.knee - 0.035 * H, y);
      add(9, leg * left * (1 - shin)); add(10, leg * left * shin);
      add(11, leg * (1 - left) * (1 - shin)); add(12, leg * (1 - left) * shin);
    }
    if (rest > 0) {
      const head = smooth(f.neckY - 0.025 * H, f.neckY + 0.02 * H, y);
      const chest = smooth(0.66 * H, 0.74 * H, y) * (1 - head);
      const spine = smooth(f.crotch + 0.04 * H, 0.62 * H, y) * (1 - head - chest);
      add(4, rest * head); add(3, rest * chest); add(2, rest * Math.max(0, spine));
      add(1, rest * Math.max(0, 1 - head - chest - Math.max(0, spine)));
    }
    const top = [...w.entries()].sort((a, b) => b[1] - a[1]).slice(0, 4);
    const sum = top.reduce((s, [, v]) => s + v, 0) || 1;
    top.forEach(([b, v], k) => { idx[i * 4 + k] = b; wts[i * 4 + k] = v / sum; });
    if (!top.length) { idx[i * 4] = 1; wts[i * 4] = 1; }
  }
  return { idx, wts };
}

// ------------------------------------------------------------------ public API
const cache = {};
async function loadModel(id) {
  if (!(id in cache)) cache[id] = loader.loadAsync(`/static/assets/models/${id}.glb`).catch(() => null);
  return cache[id];
}

/** Build a person: rigged GLB look-alike when available, procedural avatar otherwise.
 *  Returns { root, speed, talk, wave, update(dt, t), glb, H } */
export async function makePerson(id, height = 2.9) {
  const gltf = PEOPLE[id] && ["hamza", "abdullah", "rida", "rameen", "zeeshan"].includes(id) ? await loadModel(id) : null;
  if (!gltf) return proceduralPerson(id, height);
  let src = null;
  gltf.scene.updateMatrixWorld(true);
  gltf.scene.traverse((o) => { if (o.isMesh && !src) src = o; });
  if (!src) return proceduralPerson(id, height);
  const geo = src.geometry.clone();
  geo.applyMatrix4(src.matrixWorld);
  geo.computeBoundingBox();
  const b = geo.boundingBox, s = height / (b.max.y - b.min.y);
  geo.translate(-(b.min.x + b.max.x) / 2, -b.min.y, -(b.min.z + b.max.z) / 2);
  geo.scale(s, s, s);
  geo.computeVertexNormals();
  const H = height;
  const f = fitSkeleton(geo.attributes.position, H);
  const { idx, wts } = skinWeights(f, H, geo.attributes.position.count);
  geo.setAttribute("skinIndex", new THREE.Uint16BufferAttribute(idx, 4));
  geo.setAttribute("skinWeight", new THREE.Float32BufferAttribute(wts, 4));
  const mat = src.material.clone();
  mat.metalness = 0; mat.roughness = 0.82;
  if (mat.map) mat.map.colorSpace = THREE.SRGBColorSpace;
  const mesh = new THREE.SkinnedMesh(geo, mat);
  const bones = buildBones(f, H);
  mesh.add(bones[0]);
  mesh.updateMatrixWorld(true);
  mesh.bind(new THREE.Skeleton(bones));
  mesh.frustumCulled = false;
  const root = new THREE.Group();
  root.add(mesh);
  const p = { root, mesh, bones, speed: 0, talk: 0, wave: 0, phase: Math.random() * 6, glb: true, H, headY: f.neckY + 0.07 * H, hipY: bones[1].position.y };
  p.update = (dt, t) => animateRigged(p, dt, t);
  return p;
}

function proceduralPerson(id, height) {
  const rig = buildAvatar(PEOPLE[id] || PEOPLE.kid1);
  const k = height / 1.8;
  rig.root.scale.setScalar(k);
  const p = { root: new THREE.Group(), rig, glb: false, H: height, headY: 1.7 * (rig.H || 1) * k };
  p.root.add(rig.root);
  Object.defineProperty(p, "speed", { get: () => rig.speed * k, set: (v) => (rig.speed = v / k) });
  Object.defineProperty(p, "talk", { get: () => rig.talk, set: (v) => (rig.talk = v) });
  Object.defineProperty(p, "wave", { get: () => rig.wave, set: (v) => (rig.wave = v) });
  p.update = (dt, t) => animateAvatar(rig, dt, t);
  return p;
}

function animateRigged(p, dt, t) {
  const B = p.bones, v = p.speed / p.H * 1.8;          // normalised to a 1.8 m person
  const walking = v > 0.05, k = Math.min(1, v / 1.6);
  p.phase += dt * (walking ? 2.2 + v * 2.6 : 0);
  const ph = p.phase, sw = walking ? 0.42 * k + 0.1 : 0;
  for (const [thigh, shin, s] of [[9, 10, 1], [11, 12, -1]]) {
    B[thigh].rotation.x = -Math.sin(ph) * s * sw;
    B[shin].rotation.x = walking ? Math.max(0, Math.sin(ph + (s > 0 ? 0 : Math.PI))) * 0.75 * k : 0;
  }
  const armSw = walking ? sw * 0.45 : 0;
  B[5].rotation.x = Math.sin(ph) * armSw + (walking ? 0 : Math.sin(t * 1.3) * 0.015);
  B[7].rotation.x = -Math.sin(ph) * armSw + (walking ? 0 : Math.sin(t * 1.3 + 1) * 0.015);
  B[6].rotation.x = walking ? -0.15 * k : 0;
  B[8].rotation.x = walking ? -0.15 * k : 0;
  B[1].position.y = p.hipY + (walking ? Math.abs(Math.cos(ph)) * 0.025 * p.H * k : Math.sin(t * 2) * 0.002 * p.H);
  B[2].rotation.y = walking ? Math.sin(ph) * 0.06 * k : 0;
  B[3].rotation.x = walking ? 0.03 * k : Math.sin(t * 1.6) * 0.01;      // breathing
  if (p.talk > 0) {
    p.talk -= dt;
    B[4].rotation.x = Math.sin(t * 7) * 0.05; B[4].rotation.y = Math.sin(t * 2.1) * 0.14;
    if (!walking) { B[7].rotation.x = -0.35 + Math.sin(t * 4) * 0.12; B[8].rotation.x = -0.6; }
  } else { B[4].rotation.x *= 0.9; B[4].rotation.y *= 0.9; }
  if (p.wave > 0) {
    p.wave -= dt;
    B[5].rotation.z = 2.2; B[6].rotation.z = 0.4 + Math.sin(t * 10) * 0.35;
  } else { B[5].rotation.z *= 0.85; B[6].rotation.z *= 0.85; }
}

// ------------------------------------------------------------------ portraits rendered from the 3D model
let _pr = null;
export function portraitOf(person, size = 128) {
  if (!_pr) {
    _pr = { renderer: new THREE.WebGLRenderer({ antialias: true, alpha: true, preserveDrawingBuffer: true }), scene: new THREE.Scene(),
            camera: new THREE.PerspectiveCamera(22, 1, 0.05, 50) };
    _pr.renderer.setSize(size, size); _pr.renderer.outputColorSpace = THREE.SRGBColorSpace;
    _pr.scene.add(new THREE.HemisphereLight("#fff6e8", "#40446a", 2.2));
    const d = new THREE.DirectionalLight("#ffffff", 2.0); d.position.set(1, 2, 3); _pr.scene.add(d);
  }
  const parent = person.root.parent, pos = person.root.position.clone(), rot = person.root.rotation.y;
  person.root.position.set(0, 0, 0); person.root.rotation.y = 0;
  _pr.scene.add(person.root);
  person.root.updateMatrixWorld(true);
  const hy = person.headY, d = person.H * 0.42;
  _pr.camera.position.set(d * 0.18, hy + 0.02 * person.H, d); _pr.camera.lookAt(0, hy - 0.02 * person.H, 0);
  _pr.renderer.render(_pr.scene, _pr.camera);
  const url = _pr.renderer.domElement.toDataURL("image/png");
  _pr.scene.remove(person.root);
  if (parent) parent.add(person.root);
  person.root.position.copy(pos); person.root.rotation.y = rot;
  return url;
}
