// The crash in 3D. Built into ../crash-3d.js by `npm run build:3d` (unstructured-alpha-web), so the
// app and the landing load one file and nothing from a CDN.
//
// City view: every holding is a glass tower. Its footprint is the money put in (a treemap) and its
// height is what each dollar is still worth, so the glass standing IS the money left. What broke
// off lies on the floor, and rewinding the crash puts it back.
// Five view: the whole account through all five crashes, one glass sheet each, with the reader's
// limit as a level pane. Any sheet that dips under the pane broke the limit.

import {
  BoxGeometry, BufferAttribute, BufferGeometry, Color, DoubleSide, Euler, Group, InstancedBufferAttribute,
  InstancedMesh, Matrix4, Mesh, MeshBasicMaterial, PerspectiveCamera, PlaneGeometry, Quaternion, Raycaster, Scene, ShaderMaterial,
  Vector2, Vector3, WebGLRenderer, CanvasTexture, LinearFilter, ACESFilmicToneMapping,
} from 'three';
import { EffectComposer } from 'three/examples/jsm/postprocessing/EffectComposer.js';
import { RenderPass } from 'three/examples/jsm/postprocessing/RenderPass.js';
import { UnrealBloomPass } from 'three/examples/jsm/postprocessing/UnrealBloomPass.js';
import { OutputPass } from 'three/examples/jsm/postprocessing/OutputPass.js';
import { FLOOR_F, FOG, GLASS, GOLD, HEAT, ICE, TOWER_F, TOWER_V, clamp, mix, spring, treemap } from './glass.js';

export { treemap };

const W = 5.3, D = 3.2, H = 2.75, GAP = 0.13, D5 = 5.4;
const SHARD_V = `
  attribute vec3 aTint; attribute float aFade; varying vec3 vN; varying vec3 vV; varying vec3 vT; varying float vF;
  void main(){ vec4 w=modelMatrix*instanceMatrix*vec4(position,1.); vN=normalize(mat3(modelMatrix)*mat3(instanceMatrix)*normal);
    vV=normalize(cameraPosition-w.xyz); vT=aTint; vF=aFade; gl_Position=projectionMatrix*viewMatrix*w; }`;
const SHARD_F = `
  ${GLASS}
  varying vec3 vN; varying vec3 vV; varying vec3 vT; varying float vF;
  void main(){ vec4 g=glass(normalize(vN),vV,vT,.12,.5,.3); gl_FragColor=vec4(g.rgb*1.15,min(.95,g.a+.18)*vF);
    #include <tonemapping_fragment>
    #include <colorspace_fragment>
  }`;

const SHEET_V = `
  attribute float aLevel; varying float vL; varying vec3 vP; varying vec3 vN; varying vec3 vV; uniform float uH;
  void main(){ vL=aLevel; vP=position; vN=normal; vec4 w=modelMatrix*vec4(position,1.); vV=normalize(cameraPosition-w.xyz); gl_Position=projectionMatrix*viewMatrix*w; }`;
const SHEET_F = `
  ${GLASS}
  uniform vec3 uTint; uniform vec3 uHeat; uniform float uLimit; uniform float uFade; uniform float uH;
  varying float vL; varying vec3 vP; varying vec3 vN; varying vec3 vV;
  void main(){
    float over=smoothstep(.012,-.02,vL-uLimit);
    vec3 t=mix(uTint,uHeat,over);
    float top=vL*uH-vP.y;
    float edge=smoothstep(.035,0.,top)+.35*smoothstep(.02,0.,vP.y);
    float lift=exp(-top*2.2);
    vec4 g=glass(normalize(vN),vV,t,clamp(edge,0.,1.)*.62,lift*.55,0.);
    gl_FragColor=vec4(g.rgb,clamp(g.a*.8+over*lift*.25,0.,.95)*uFade);
    #include <tonemapping_fragment>
    #include <colorspace_fragment>
  }`;

export function createScene(host, opts = {}) {
  const small = host.clientWidth < 640, still = !!opts.still;
  const renderer = new WebGLRenderer({ antialias: true, powerPreference: 'high-performance', failIfMajorPerformanceCaveat: false });
  renderer.toneMapping = ACESFilmicToneMapping; renderer.toneMappingExposure = 1.25;
  let ratio = Math.min(window.devicePixelRatio || 1, small ? 1.5 : 1.75);
  renderer.setPixelRatio(ratio);
  const canvas = renderer.domElement; canvas.setAttribute('aria-hidden', 'true'); host.append(canvas);
  const labels = document.createElement('div'); labels.className = 'cs-labels'; labels.setAttribute('aria-hidden', 'true'); host.append(labels);

  const scene = new Scene(); scene.background = new Color('#05070c');
  const cam = new PerspectiveCamera(30, 1, 0.1, 80);
  const city = new Group(), five = new Group(); scene.add(city, five);
  const uTime = { value: 0 };

  const floorU = { uGlow: { value: ICE }, uHeat: { value: 0 } };
  const floor = new Mesh(new PlaneGeometry(22, 22), new ShaderMaterial({
    uniforms: floorU, transparent: true, depthWrite: false,
    vertexShader: 'varying vec2 vUv; void main(){vUv=uv;gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);}', fragmentShader: FLOOR_F }));
  floor.rotation.x = -Math.PI / 2; floor.position.y = -0.004; floor.renderOrder = -2; scene.add(floor);

  // ── towers ──
  const box = new BoxGeometry(1, 1, 1);
  const towers = new Map();
  const label = (cls) => { const e = document.createElement('div'); e.className = `cs-tag ${cls || ''}`; e.append(document.createElement('b'), document.createElement('i')); labels.append(e); return e; };
  function tower(key) {
    const u = { uTime, uTint: { value: ICE.clone() }, uSize: { value: new Vector3(1, 1, 1) }, uFade: { value: 1 }, uHot: { value: 0 }, uHover: { value: 0 } };
    const m = new ShaderMaterial({ uniforms: u, vertexShader: TOWER_V, fragmentShader: TOWER_F, transparent: true, depthWrite: false, side: DoubleSide });
    const mu = { ...u, uFade: { value: 0.2 } };
    const mm = new ShaderMaterial({ uniforms: mu, vertexShader: TOWER_V, fragmentShader: TOWER_F, transparent: true, depthWrite: false, side: DoubleSide });
    const mesh = new Mesh(box, m), mirror = new Mesh(box, mm); mesh.userData.key = key; mirror.renderOrder = -1;
    city.add(mesh, mirror);
    return { key, mesh, mirror, u, mu, tag: label(), x: 0, z: 0, w: 0.01, d: 0.01, h: 0, tx: 0, tz: 0, tw: 0, td: 0, th: 0, v: 0, v0: 0, born: clock, delay: 0, hot: 0, gone: false, fresh: true };
  }

  // ── shards ──
  const N = still ? 260 : small ? 420 : 900;
  const tri = new BufferGeometry();
  { // an uneven splinter: a thin triangular prism
    const a = [[-0.5, -0.32], [0.62, -0.18], [-0.12, 0.58]], t = 0.09, v = [], f = (p, y) => [p[0], y, p[1]];
    v.push(...f(a[0], t), ...f(a[2], t), ...f(a[1], t), ...f(a[0], -t), ...f(a[1], -t), ...f(a[2], -t));
    for (let i = 0; i < 3; i++) { const p = a[i], q = a[(i + 1) % 3]; v.push(...f(p, -t), ...f(p, t), ...f(q, t), ...f(p, -t), ...f(q, t), ...f(q, -t)); }
    tri.setAttribute('position', new BufferAttribute(new Float32Array(v), 3)); tri.computeVertexNormals();
  }
  const tints = new InstancedBufferAttribute(new Float32Array(N * 3), 3), fades = new InstancedBufferAttribute(new Float32Array(N), 1);
  tri.setAttribute('aTint', tints); tri.setAttribute('aFade', fades);
  const shards = new InstancedMesh(tri, new ShaderMaterial({ uniforms: { uTime }, vertexShader: SHARD_V, fragmentShader: SHARD_F, transparent: true, depthWrite: false, side: DoubleSide }), N);
  shards.frustumCulled = false; city.add(shards);
  let seed = 7; const rnd = () => { seed = (seed * 16807) % 2147483647; return seed / 2147483647; };
  const S = Array.from({ length: N }, () => ({ key: null, k: 0, lx: rnd() - 0.5, lz: rnd() - 0.5, ly: rnd(), s: 0.06 + 0.15 * rnd() ** 2,
    st: 0, p: new Vector3(), v: new Vector3(), q: new Quaternion().setFromEuler(new Euler(rnd() * 6, rnd() * 6, rnd() * 6)), w: new Vector3(rnd() - 0.5, rnd() - 0.5, rnd() - 0.5), f: 0 }));
  function deal() {                     // each holding gets splinters in proportion to the money in it
    const ts = [...towers.values()].filter((t) => !t.gone && !t.cash && t.v0 > 0), sum = ts.reduce((a, t) => a + t.v0, 0) || 1; let i = 0;
    ts.forEach((t, n) => { const c = n === ts.length - 1 ? N - i : Math.floor((N * t.v0) / sum); for (let k = 0; k < c && i < N; k++, i++) { if (S[i].key !== t.key) { S[i].key = t.key; S[i].st = 0; S[i].f = 0; } S[i].k = (k + 0.5) / c; } });
    for (; i < N; i++) S[i].key = null;
  }

  // ── the market line: a level frame around the block ──
  const lineMat = new MeshBasicMaterial({ color: '#ff5a2b', transparent: true, opacity: 0.95, toneMapped: false });
  const market = new Group();
  [[W + 0.7, 0.014, 0, D / 2 + 0.35], [W + 0.7, 0.014, 0, -D / 2 - 0.35], [0.014, D + 0.7, W / 2 + 0.35, 0], [0.014, D + 0.7, -W / 2 - 0.35, 0]].forEach(([w, d, x, z]) => {
    const m = new Mesh(box, lineMat); m.scale.set(w, 0.014, d); m.position.set(x, 0, z); market.add(m); });
  city.add(market); const marketTag = label('is-market'); let marketY = H, marketTo = H;

  // ── the five sheets and the limit pane ──
  const M = 72, sheets = [];
  const pane = new Mesh(box, new ShaderMaterial({ transparent: true, depthWrite: false, side: DoubleSide, vertexShader: TOWER_V, fragmentShader: TOWER_F,
    uniforms: { uTime, uTint: { value: GOLD.clone() }, uSize: { value: new Vector3(W + 0.8, 0.02, D5 + 0.7) }, uFade: { value: 0.75 }, uHot: { value: 0 }, uHover: { value: 0 } } }));
  pane.scale.set(W + 0.8, 0.02, D5 + 0.7); five.add(pane); const paneTag = label('is-limit'); let paneY = H, paneTo = H * 0.75;
  for (let i = 0; i < 5; i++) {
    const g = new BoxGeometry(W, 1, 0.34, M - 1, 1, 1); g.setAttribute('aLevel', new BufferAttribute(new Float32Array(g.attributes.position.count), 1));
    const u = { uTime, uTint: { value: ICE.clone() }, uHeat: { value: HEAT.clone() }, uLimit: { value: 0 }, uFade: { value: 1 }, uH: { value: H } };
    const m = new Mesh(g, new ShaderMaterial({ uniforms: u, vertexShader: SHEET_V, fragmentShader: SHEET_F, transparent: true, depthWrite: false, side: DoubleSide }));
    m.position.z = -D5 / 2 + 0.3 + (i * (D5 - 0.6)) / 4; m.frustumCulled = false; five.add(m);
    const isTop = Array.from(g.attributes.position.array).filter((_, j) => j % 3 === 1).map((y) => y > 0);
    sheets.push({ m, u, g, isTop, cur: new Float32Array(M).fill(0), to: new Float32Array(M).fill(1), tag: label('is-year'), low: 0 });
  }

  // ── the headline, letter by letter, standing behind the glass exactly where the page set it ──
  const words = new Group(), FAR = 23; cam.add(words); scene.add(cam); let letters = [];
  function headline() {
    const el = opts.title; if (!el) return;
    letters.forEach((l) => { words.remove(l.m); l.m.material.map.dispose(); l.m.material.dispose(); l.m.geometry.dispose(); }); letters = [];
    const box0 = canvas.getBoundingClientRect(), css = getComputedStyle(el), px = parseFloat(css.fontSize), k = (2 * FAR * Math.tan((cam.fov * Math.PI) / 360)) / ch, s = opts.shift ? opts.shift(cw, ch) : [0, 0];
    const walk = document.createTreeWalker(el, NodeFilter.SHOW_TEXT); let node;
    while ((node = walk.nextNode())) for (let i = 0; i < node.length; i++) {
      if (!node.data[i].trim()) continue;
      const rg = document.createRange(); rg.setStart(node, i); rg.setEnd(node, i + 1); const r = rg.getBoundingClientRect(); if (!r.width) continue;
      const pad = px * 0.12, w = r.width + pad * 2, h = px * 1.4, q = Math.min(2, 2048 / Math.max(w, h)), c = document.createElement('canvas'); c.width = Math.ceil(w * q); c.height = Math.ceil(h * q);
      const g = c.getContext('2d'); g.scale(q, q); g.font = `${css.fontWeight} expanded ${px}px Archivo, Arial, sans-serif`; g.fillStyle = '#fff'; g.textBaseline = 'middle'; g.fillText(node.data[i], pad, h / 2);
      const tex = new CanvasTexture(c); tex.minFilter = LinearFilter; tex.generateMipmaps = false;
      const m = new Mesh(new PlaneGeometry(w * k, h * k), new MeshBasicMaterial({ map: tex, transparent: true, depthWrite: false, color: '#e8f3fb', toneMapped: false }));
      const x = (r.left + r.width / 2 - box0.left - cw / 2 - s[0] * cw) * k, y = -(r.top + r.height / 2 - box0.top - ch / 2 - s[1] * ch) * k;
      m.position.set(x, y, -FAR); m.renderOrder = -5; words.add(m);
      const n = letters.length, a = Math.sin(n * 12.9898) * 43758.5453, b = Math.sin(n * 78.233) * 12543.117;
      letters.push({ m, x, y, r1: (a - Math.floor(a)) * 2 - 1, r2: b - Math.floor(b), px: px * k, f: 0 });
    }
  }
  const LIT = new Color('#d3e2ee'), BURNT = new Color('#f2481c'); let knock = 0;

  // ── camera, pointer ──
  let view = 'city', blend = 0, az = 0.5, el = 0.42, azV = 0, taz = 0.5, tel = 0.42, shake = 0, px = 0, py = 0, spx = 0, spy = 0, drag = null, touched = 0, hover = null, clock = 0, limitY = 0, zoomNow = opts.zoom || 1, zoomTo = zoomNow, sideTo = 0, side = 0;
  const ray = new Raycaster(), ptr = new Vector2(9, 9), tmp = new Vector3();
  canvas.style.touchAction = 'pan-y'; canvas.style.cursor = 'grab';
  const onDown = (e) => { drag = { x: e.clientX, y: e.clientY }; touched = clock; canvas.style.cursor = 'grabbing'; };
  const onMove = (e) => {
    const r = canvas.getBoundingClientRect(); px = clamp((e.clientX - r.left) / r.width) * 2 - 1; py = clamp((e.clientY - r.top) / r.height) * 2 - 1; ptr.set(px, -py);
    if (drag) { azV = -(e.clientX - drag.x) * 0.0052; taz += azV; tel = clamp(tel + (e.pointerType === 'mouse' ? (e.clientY - drag.y) * 0.003 : 0), 0.12, 1.15); drag = { x: e.clientX, y: e.clientY }; touched = clock; }
  };
  const onUp = () => { drag = null; canvas.style.cursor = 'grab'; };
  const onOut = () => { ptr.set(9, 9); };
  canvas.addEventListener('pointerdown', onDown); window.addEventListener('pointermove', onMove, { passive: true }); window.addEventListener('pointerup', onUp); window.addEventListener('pointercancel', onUp); canvas.addEventListener('pointerleave', onOut);

  const composer = new EffectComposer(renderer); composer.addPass(new RenderPass(scene, cam));
  const bloom = new UnrealBloomPass(new Vector2(256, 256), 0.5, 0.7, 0.92); composer.addPass(bloom); composer.addPass(new OutputPass());
  let glow = true, slow = 0, frames = 0, cw = 1, ch = 1, last = 0;
  function size() {
    cw = Math.max(1, host.clientWidth); ch = Math.max(1, host.clientHeight);
    renderer.setPixelRatio(ratio); renderer.setSize(cw, ch, false); composer.setPixelRatio(ratio); composer.setSize(cw, ch); bloom.setSize(cw * ratio * 0.5, ch * ratio * 0.5);        // glow is blur: half size looks the same and costs a quarter
    cam.aspect = cw / ch; const s = opts.shift ? opts.shift(cw, ch) : [0, 0];
    if (s[0] || s[1]) cam.setViewOffset(cw, ch, -s[0] * cw, -s[1] * ch, cw, ch); else cam.clearViewOffset();
    cam.updateProjectionMatrix(); headline();
  }
  const ro = new ResizeObserver(() => { size(); if (still) frame(performance.now(), true); }); ro.observe(host);

  let taken = [];                          // a label never sits on another: the first one placed keeps the spot
  function place(tag, x, y, z, show, keep) {
    tmp.set(x, y, z).project(cam); const ok = show && tmp.z < 1;
    tag.style.opacity = ok ? 1 : 0; if (!ok) return;
    const X = ((tmp.x + 1) / 2) * cw, Y = ((1 - tmp.y) / 2) * ch;
    const hw = tag.offsetWidth / 2, r = [X - hw, Y - tag.offsetHeight, X + hw, Y];
    if (!keep && taken.some((o) => r[0] < o[2] && r[2] > o[0] && r[1] < o[3] - 4 && r[3] - 4 > o[1])) { tag.style.opacity = 0; return; }
    taken.push(r);
    tag.style.transform = `translate(-50%,-100%) translate(${X.toFixed(1)}px,${Y.toFixed(1)}px)`;
  }

  const m4 = new Matrix4(), dq = new Quaternion(), sc = new Vector3(), home = new Vector3();
  function stepShards(dt) {
    for (let i = 0; i < N; i++) {
      const s = S[i], t = s.key && towers.get(s.key);
      let want = 0;
      if (t && !t.gone && s.k <= (t.v0 ? t.v / t.v0 : 0) + 1e-6) want = s.ly > t.h ? 1 : 0;
      if (t) home.set(t.x + s.lx * t.w, s.ly * H, t.z + s.lz * t.d);
      if (want && s.st !== 1) {
        if (s.st === 0) s.p.copy(home);
        s.st = 1; s.f = 1; const out = 0.5 + rnd() * 1.5;
        s.v.set((s.lx * 2.2 + (rnd() - 0.5)) * out, 0.6 + rnd() * 1.9, (s.lz * 2.2 + (rnd() - 0.5)) * out); s.w.set(rnd() - 0.5, rnd() - 0.5, rnd() - 0.5).multiplyScalar(14);
      } else if (!want && s.st === 1) s.st = 2;
      if (s.st === 1) {
        s.v.y -= 7.5 * dt; s.p.addScaledVector(s.v, dt);
        if (s.p.y < 0.03) { s.p.y = 0.03; if (s.v.y < -0.6) { s.v.y *= -0.28; s.v.x *= 0.55; s.v.z *= 0.55; s.w.multiplyScalar(0.45); } else { s.v.set(s.v.x * 0.86, 0, s.v.z * 0.86); s.w.multiplyScalar(0.8); } }
        s.f += (0.62 - s.f) * dt * 0.7;
        const a = s.w.length() * dt; if (a > 1e-4) { dq.setFromAxisAngle(tmp.copy(s.w).normalize(), a); s.q.premultiply(dq); }
      } else if (s.st === 2) {
        if (t && !t.gone) s.p.lerp(home, 1 - Math.exp(-9 * dt));
        s.f -= dt * 2.6; if (s.f <= 0) { s.f = 0; s.st = 0; }
      }
      const k = s.st === 0 ? 0 : s.s * (s.st === 2 ? clamp(s.f * 2) : 1);
      m4.compose(s.p, s.q, sc.setScalar(k)); shards.setMatrixAt(i, m4);
      if (t) t.u.uTint.value.toArray(tints.array, i * 3); fades.array[i] = s.f;
    }
    shards.instanceMatrix.needsUpdate = true; tints.needsUpdate = true; fades.needsUpdate = true;
  }

  function frame(now, once, blind) {
    const dt = once ? 1 / 30 : Math.min(0.05, (now - last) / 1000 || 0.016); last = now; clock += dt; uTime.value = clock;
    const ease = (r) => (still ? 1 : 1 - Math.exp(-r * dt));
    blend = mix(blend, view === 'five' ? 1 : 0, ease(4.5));
    const showCity = blend < 0.98, showFive = blend > 0.02; city.visible = showCity; five.visible = showFive;

    let heat = 0, sumV = 0; taken = [];
    for (const t of [...towers.values()]) {
      t.x = mix(t.x, t.tx, ease(7)); t.z = mix(t.z, t.tz, ease(7)); t.w = mix(t.w, t.tw, ease(7)); t.d = mix(t.d, t.td, ease(7));
      const was = t.h, rise = still ? 1 : spring(clamp((clock - t.born - t.delay) / 1.5, 0, 1));
      t.h = mix(t.h, t.th, ease(16)); const fell = Math.max(0, was - t.h) / Math.max(dt, 0.001);
      t.hot = mix(t.hot, clamp(fell * 1.6), ease(fell > 0.05 ? 14 : 1.6)); if (!t.cash && t.v > 0) shake = Math.max(shake, clamp(fell * 0.05 * Math.min(1, t.w * t.d * 0.4), 0, 0.05));
      if (t.gone && t.w < 0.03) { city.remove(t.mesh, t.mirror); t.mesh.material.dispose(); t.mirror.material.dispose(); t.tag.remove(); towers.delete(t.key); continue; }
      const h = Math.max(0.012, t.h * H * rise), w = Math.max(0.01, t.w - GAP), d = Math.max(0.01, t.d - GAP), out = 1 - blend;
      t.u.uSize.value.set(w, h, d); t.mesh.scale.set(w, h, d); t.mesh.position.set(t.x, h / 2, t.z); t.mirror.scale.set(w, -h, d); t.mirror.position.set(t.x, -h / 2, t.z);
      const lossy = clamp((1 - t.h) / 0.68); heat += lossy * t.v; sumV += t.v;
      const c = t.u.uTint.value; if (t.cash) c.copy(GOLD); else if (t.none) c.copy(FOG); else c.copy(ICE).lerp(HEAT, Math.min(1, lossy ** 0.6 * 1.12));
      t.u.uFade.value = out; t.mu.uFade.value = 0.2 * out; t.u.uHot.value = t.hot; t.u.uHover.value = mix(t.u.uHover.value, hover === t.key ? 1 : 0, ease(10));
      t.mesh.renderOrder = 1 + Math.round(20 - t.mesh.position.distanceTo(cam.position));
      const wide = Math.min(t.w, t.d) > (small ? 1.15 : 0.5) || hover === t.key;
      place(t.tag, t.x, h + 0.08, t.z, out > 0.6 && wide && !t.gone && rise > 0.5, hover === t.key);
    }
    floorU.uHeat.value = mix(floorU.uHeat.value, sumV ? clamp((heat / sumV) * 1.1) : 0, ease(3));
    marketY = mix(marketY, marketTo, ease(16)); market.position.y = marketY; lineMat.opacity = 0.95 * (1 - blend); market.visible = marketTo > 0 && opts.market !== false;
    place(marketTag, W / 2 + 0.35, marketY + 0.03, D / 2 + 0.35, market.visible && blend < 0.4);
    if (showCity) stepShards(dt); shards.visible = blend < 0.5;

    if (showFive) {
      paneY = mix(paneY, paneTo, ease(9)); pane.position.y = paneY; pane.material.uniforms.uFade.value = 0.45 * blend; limitY = paneY / H;
      place(paneTag, -W / 2 - 0.4, paneY + 0.03, D5 / 2 + 0.35, blend > 0.6);
      sheets.forEach((s) => {
        const pos = s.g.attributes.position, lev = s.g.attributes.aLevel; let low = 9, li = 0;
        for (let i = 0; i < M; i++) { s.cur[i] = mix(s.cur[i], s.to[i] * blend, ease(5)); if (s.cur[i] < low) { low = s.cur[i]; li = i; } }
        for (let j = 0; j < pos.count; j++) { const i = Math.round(((pos.getX(j) + W / 2) / W) * (M - 1)), y = s.cur[i]; pos.setY(j, s.isTop[j] ? y * H : 0); lev.setX(j, y); }
        pos.needsUpdate = true; lev.needsUpdate = true; s.u.uLimit.value = limitY; s.u.uFade.value = s.on ? blend : 0; s.m.visible = !!s.on;
        s.m.renderOrder = 30 - Math.round(s.m.position.distanceTo(cam.position) * 2);
        place(s.tag, -W / 2 + (li / (M - 1)) * W, low * H + 0.05, s.m.position.z, blend > 0.6 && s.on);
        s.tag.classList.toggle('is-over', low < limitY - 0.004);
      });
    }

    if (!showFive) { paneTag.style.opacity = 0; sheets.forEach((s) => { s.tag.style.opacity = 0; }); }
    letters.forEach((l) => {                             // the crash knocks the words about; the trades set them straight
      const on = clamp(knock * 1.7 - l.r2 * 0.7); l.f = mix(l.f, on, ease(on > l.f ? 7 : 3)); const f = l.f, bob = Math.sin(clock * 0.8 + l.x) * 0.012 * l.px;
      l.m.position.set(l.x + l.r1 * 0.1 * f * l.px - spx * 0.05 * l.px, l.y - (0.05 + 0.3 * l.r2) * f * l.px + bob + spy * 0.04 * l.px, -FAR); l.m.rotation.z = l.r1 * 0.3 * f;
      l.m.material.color.copy(LIT).lerp(BURNT, f * 0.9); l.m.material.opacity = 1 - blend;
    });
    if (Math.abs(azV) > 1e-4 && !drag) { taz += azV; azV *= 0.93; }
    const idle = still || drag || clock - touched < 4 ? 0 : 1;
    const sway = Math.sin(clock * 0.22) * 0.2 * idle * (touched ? 0.4 : 1);
    spx = mix(spx, px, ease(3)); spy = mix(spy, py, ease(3));
    az = mix(az, taz + 0.42 * blend + sway + spx * 0.1, ease(5)); el = mix(el, tel + spy * 0.05 + 0, ease(5));
    zoomNow = mix(zoomNow, zoomTo, ease(3));
    const fit = zoomNow * Math.max(1, 1.12 / cam.aspect) * (12.4 + 1.6 * blend); shake *= Math.exp(-7 * dt);
    cam.position.set(Math.sin(az) * Math.cos(el) * fit + (Math.random() - 0.5) * shake, Math.sin(el) * fit + 1.05 + (Math.random() - 0.5) * shake, Math.cos(az) * Math.cos(el) * fit);
    cam.lookAt(0, 1.05, 0); side = mix(side, sideTo, ease(3)); cam.translateX(-side);

    if (!drag && ptr.x < 2 && blend < 0.3) { ray.setFromCamera(ptr, cam); const hit = ray.intersectObjects([...towers.values()].map((t) => t.mesh), false)[0]; hover = hit ? hit.object.userData.key : null; } else hover = null;
    if (blind) return;
    if (glow) composer.render(dt); else renderer.render(scene, cam);

    // Slow machine: drop the glow, then the resolution, before dropping frames.
    if (!once && !opts.lock) { frames++; if (dt > 0.042) slow++; if (frames === 50) { if (slow > 28) { if (glow) glow = false; else if (ratio > 0.8) { ratio = Math.max(0.75, ratio * 0.7); size(); } } frames = slow = 0; } }
  }

  let raf = 0, visible = true;
  const loop = (t) => { raf = 0; if (!visible || document.hidden) return; frame(t); raf = requestAnimationFrame(loop); };
  const wake = () => { if (still) { for (let i = 0; i < 70; i++) stepShards(1 / 30); frame(performance.now(), true); return; } if (!raf && visible && !document.hidden) { last = performance.now(); raf = requestAnimationFrame(loop); } };
  const io = new IntersectionObserver(([e]) => { visible = e.isIntersecting; if (visible) wake(); }, { rootMargin: '80px' }); io.observe(host);
  document.addEventListener('visibilitychange', wake);
  const lostCtx = (e) => { e.preventDefault(); cancelAnimationFrame(raf); if (opts.onLost) opts.onLost(); };
  canvas.addEventListener('webglcontextlost', lostCtx);
  size(); if (opts.title && document.fonts) document.fonts.load('850 100px Archivo').then(() => { headline(); wake(); }).catch(() => {});

  return {
    /** rows: [{t, v, v0, h|null, cash, note}], market: ratio|null */
    city(rows, mk) {
      const map = treemap(rows.map((r) => ({ key: r.cash ? '$cash' : r.t, v: r.v })), W, D); const seen = new Set(); let fresh = false;
      rows.forEach((r, i) => {
        const k = r.cash ? '$cash' : r.t, a = map[k]; if (!a) return; seen.add(k);
        let t = towers.get(k);
        if (!t) { t = tower(k); towers.set(k, t); t.x = a.x; t.z = a.z; if (clock < 1) { t.w = a.w; t.d = a.d; } t.delay = clock < 1 ? 0.12 + i * 0.09 : 0; t.h = r.cash || r.h == null ? 1 : clamp(r.h, 0, 1.45); fresh = true; }
        if (t.v0 !== r.v0) { t.v0 = r.v0; fresh = true; }
        t.gone = false; t.cash = !!r.cash; t.none = r.h == null; t.v = r.v; t.tx = a.x; t.tz = a.z; t.tw = a.w; t.td = a.d; t.th = r.h == null ? 1 : clamp(r.h, 0, 1.45);
        t.tag.className = `cs-tag${r.cash ? ' is-cash' : ''}${r.h != null && r.h < 0.6 ? ' is-hot' : ''}`; t.tag.children[0].textContent = r.t; t.tag.children[1].textContent = r.note || '';
      });
      for (const t of towers.values()) if (!seen.has(t.key)) { t.gone = true; t.tw = t.td = 0; t.v = 0; }
      if (fresh) deal();
      marketTo = mk == null ? 0 : mk * H; marketTag.children[0].textContent = mk == null ? '' : 'S&P 500'; marketTag.children[1].textContent = mk == null ? '' : `−${Math.round((1 - mk) * 100)}%`;
      wake();
    },
    /** series: [{year, path: [share of the account left] | null, note}], limit: share of the account that may be lost */
    five(series, limit, note) {
      sheets.forEach((s, n) => {
        const d = series[n], p = d && d.path; s.on = !!(p && p.length > 1);
        if (s.on) for (let i = 0; i < M; i++) { const x = (i / (M - 1)) * (p.length - 1), a = Math.floor(x); s.to[i] = mix(p[a], p[Math.min(p.length - 1, a + 1)], x - a); }
        s.tag.children[0].textContent = d ? d.year : ''; s.tag.children[1].textContent = d ? d.note : '';
      });
      paneTo = clamp(1 - limit, 0, 1) * H; paneTag.children[0].textContent = 'My limit'; paneTag.children[1].textContent = note || ''; wake();
    },
    view(v) { view = v; wake(); },
    /** Where the camera heads, and how knocked about the headline is (0 to 1). */
    pose(a, e, z, k, sd) { taz = a; tel = e; zoomTo = z; knock = k || 0; sideTo = sd || 0; wake(); },
    /** Milliseconds a finished frame costs, whatever the browser's refresh cap is. */
    bench(n = 40) { const gl = renderer.getContext(), px = new Uint8Array(4); const done = () => gl.readPixels(0, 0, 1, 1, gl.RGBA, gl.UNSIGNED_BYTE, px); done(); const t0 = performance.now(); for (let i = 0; i < n; i++) frame(0, true); done(); return (performance.now() - t0) / n; },
    hit(p = 1) { shake = Math.max(shake, 0.16 * p); wake(); },
    /**
     * Can this machine really draw it? Some browsers hand out a WebGL context and then paint nothing
     * (remote desktops, blocked drivers), or take half a second a frame in software. Draws, reads the
     * pixels back and times it, so the page only gives up its flat version for a picture that exists.
     */
    works() {
      const gl = renderer.getContext(), w = gl.drawingBufferWidth, h = gl.drawingBufferHeight, row = new Uint8Array(w * 4);
      const paint = () => { const t = performance.now(); frame(t, true); gl.readPixels(0, 0, 1, 1, gl.RGBA, gl.UNSIGNED_BYTE, new Uint8Array(4)); return performance.now() - t; };
      try {
        paint(); let ms = Math.min(paint(), paint());                  // the first one compiles shaders
        if (ms > 60 && !opts.lock) { glow = false; paint(); ms = Math.min(paint(), paint()); }
        if (gl.isContextLost() || (ms > 140 && !window.__uaForce3d)) return false;
        for (let y = 1; y < 12; y++) { gl.readPixels(0, Math.floor((h * y) / 12), w, 1, gl.RGBA, gl.UNSIGNED_BYTE, row); for (let i = 0; i < row.length; i += 4) if (row[i] > 70 || row[i + 1] > 70 || row[i + 2] > 70) return true; }
      } catch { /* treated as unable */ }
      return false;
    },
    /** Tests and slow machines: play `s` seconds without drawing them, then draw once. */
    skip(s) { for (let i = 0; i < s * 30; i++) frame(0, true, true); frame(performance.now(), true); },
    state: () => ({ frames: clock, glow, ratio, hover, free: S.filter((s) => s.st === 1).length, towers: towers.size }),
    destroy() {
      cancelAnimationFrame(raf); visible = false; ro.disconnect(); io.disconnect(); document.removeEventListener('visibilitychange', wake);
      window.removeEventListener('pointermove', onMove); window.removeEventListener('pointerup', onUp); window.removeEventListener('pointercancel', onUp);
      scene.traverse((o) => { if (o.geometry) o.geometry.dispose(); if (o.material) o.material.dispose(); }); composer.dispose(); renderer.dispose(); canvas.removeEventListener('webglcontextlost', lostCtx); renderer.forceContextLoss(); canvas.remove(); labels.remove();
    },
  };
}
