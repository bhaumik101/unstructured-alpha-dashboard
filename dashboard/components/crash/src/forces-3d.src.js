// Two more things to see in glass, in the app. Built into ../../forces/forces-3d.js by `npm run build:3d`.
//
// Blocks: a pane of glass with every holding on it. Push an economic force and each block rises above
// the pane or sinks below it by its own measured reading; its footprint is its weight, so its volume is
// its share of the move. A reading that can't be told from noise stays flat: it is not a small move.
// Cloud: every measured stock as a point, placed by its readings for three forces.

import {
  AdditiveBlending, BoxGeometry, Color, DoubleSide, Group, IcosahedronGeometry, InstancedBufferAttribute, InstancedMesh, LineBasicMaterial, LineSegments,
  BufferGeometry, Float32BufferAttribute, Matrix4, Mesh, PerspectiveCamera, PlaneGeometry, Raycaster, Scene, ShaderMaterial, Vector2, Vector3, WebGLRenderer, ACESFilmicToneMapping,
} from 'three';
import { EffectComposer } from 'three/examples/jsm/postprocessing/EffectComposer.js';
import { RenderPass } from 'three/examples/jsm/postprocessing/RenderPass.js';
import { UnrealBloomPass } from 'three/examples/jsm/postprocessing/UnrealBloomPass.js';
import { OutputPass } from 'three/examples/jsm/postprocessing/OutputPass.js';
import { FLOOR_F, FOG, GOLD, HEAT, ICE, TOWER_F, TOWER_V, clamp, mix, treemap } from './glass.js';

const W = 5.8, D = 3.4, UP = 1.75, R = 2.2;

export function createForces(host, opts = {}) {
  const small = host.clientWidth < 640, still = !!opts.still, cloudy = opts.kind === 'cloud';
  const renderer = new WebGLRenderer({ antialias: true, powerPreference: 'high-performance' });
  renderer.toneMapping = ACESFilmicToneMapping; renderer.toneMappingExposure = 1.25;
  let ratio = Math.min(window.devicePixelRatio || 1, small ? 1.5 : 1.75);
  const canvas = renderer.domElement; canvas.setAttribute('aria-hidden', 'true'); host.append(canvas);
  const labels = document.createElement('div'); labels.className = 'fx-labels'; labels.setAttribute('aria-hidden', 'true'); host.append(labels);
  const scene = new Scene(); scene.background = new Color('#05070c');
  const cam = new PerspectiveCamera(30, 1, 0.1, 80), uTime = { value: 0 }, box = new BoxGeometry(1, 1, 1);
  const label = (cls) => { const e = document.createElement('div'); e.className = `fx-tag ${cls || ''}`; e.append(document.createElement('b'), document.createElement('i')); labels.append(e); return e; };
  const glass = (tint, fade) => new ShaderMaterial({ transparent: true, depthWrite: false, side: DoubleSide, vertexShader: TOWER_V, fragmentShader: TOWER_F,
    uniforms: { uTime, uTint: { value: tint.clone() }, uSize: { value: new Vector3(1, 1, 1) }, uFade: { value: fade }, uHot: { value: 0 }, uHover: { value: 0 } } });

  const heat = { value: 0 };
  const floor = new Mesh(new PlaneGeometry(22, 22), new ShaderMaterial({ transparent: true, depthWrite: false, uniforms: { uGlow: { value: ICE }, uHeat: heat },
    vertexShader: 'varying vec2 vUv; void main(){vUv=uv;gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);}', fragmentShader: FLOOR_F }));
  floor.rotation.x = -Math.PI / 2; floor.position.y = cloudy ? -R - 0.5 : -2.05; floor.renderOrder = -5; scene.add(floor);

  // ── blocks ──
  const blocks = new Map(), plate = new Group(); scene.add(plate);
  if (!cloudy) {
    const pane = new Mesh(box, glass(new Color('#cfe6f7'), 0.55)); pane.material.uniforms.uSize.value.set(W + 0.5, 0.03, D + 0.5); pane.scale.set(W + 0.5, 0.03, D + 0.5); plate.add(pane);
  }
  function block(key) {
    const m = new Mesh(box, glass(ICE, 1)), ghost = new Mesh(box, glass(new Color('#ffffff'), 0.32)); m.userData.key = key; ghost.visible = false; plate.add(m, ghost);
    return { m, ghost, tag: label(), h: 0, to: 0, x: 0, z: 0, w: 0.1, d: 0.1, at: 0, lo: 0, hi: 0, vel: 0, k: 0 };
  }

  // ── cloud ──
  const cloud = new Group(); scene.add(cloud); let dots = null, pts = [], tip = null, ends = [];
  const m4 = new Matrix4(), v3 = new Vector3(), c3 = new Color();
  if (cloudy) {
    tip = label('is-tip');
    const e = R + 0.25, g = new BufferGeometry(); g.setAttribute('position', new Float32BufferAttribute([-e, 0, 0, e, 0, 0, 0, -e, 0, 0, e, 0, 0, 0, -e, 0, 0, e], 3));
    cloud.add(new LineSegments(g, new LineBasicMaterial({ color: '#8fb4cf', transparent: true, opacity: 0.55 })));
    ends = [[e, 0, 0], [-e, 0, 0], [0, e, 0], [0, -e, 0], [0, 0, e], [0, 0, -e]].map((p) => ({ p: new Vector3(...p), tag: label('is-end') }));
  }

  let az = 0.55, el = cloudy ? 0.22 : 0.4, taz = az, tel = el, azV = 0, drag = null, moved = 0, touched = -9, clock = 0, px = 0, py = 0, spx = 0, spy = 0, hover = null, inside = false, cw = 1, ch = 1, last = 0, raf = 0, visible = true, glow = true, slow = 0, frames = 0, glideFrom = 1;
  const ray = new Raycaster(), ptr = new Vector2(9, 9);
  canvas.style.touchAction = 'pan-y'; canvas.style.cursor = 'grab';
  const spot = (e) => { const r = canvas.getBoundingClientRect(); px = ((e.clientX - r.left) / r.width) * 2 - 1; py = ((e.clientY - r.top) / r.height) * 2 - 1; ptr.set(px, -py); };
  const down = (e) => { drag = { x: e.clientX, y: e.clientY }; moved = 0; touched = clock; };
  const move = (e) => {
    if (e.target === canvas || drag) { spot(e); inside = true; }
    if (!drag) return;
    const dx = e.clientX - drag.x, dy = e.clientY - drag.y; moved += Math.abs(dx) + Math.abs(dy); azV = -dx * 0.0055; taz += azV; if (e.pointerType === 'mouse') tel = clamp(tel + dy * 0.004, cloudy ? -1.2 : -0.25, 1.25); drag = { x: e.clientX, y: e.clientY }; touched = clock; };
  const up = (e) => { if (drag && moved < 6 && e.target === canvas) { spot(e); inside = true; if (cloudy) { near(); if (hover && opts.onPick) opts.onPick(hover); } } drag = null; };
  const out = () => { inside = false; ptr.set(9, 9); };
  canvas.addEventListener('pointerdown', down); window.addEventListener('pointermove', move, { passive: true }); window.addEventListener('pointerup', up); canvas.addEventListener('pointerleave', out);

  const composer = new EffectComposer(renderer); composer.addPass(new RenderPass(scene, cam));
  const bloom = new UnrealBloomPass(new Vector2(256, 256), cloudy ? 0.5 : 0.42, 0.65, cloudy ? 0.45 : 0.8); composer.addPass(bloom); composer.addPass(new OutputPass());
  function size() {
    cw = Math.max(1, host.clientWidth); ch = Math.max(1, host.clientHeight); renderer.setPixelRatio(ratio); renderer.setSize(cw, ch, false); composer.setPixelRatio(ratio); composer.setSize(cw, ch); bloom.setSize(cw * ratio * 0.5, ch * ratio * 0.5);
    cam.aspect = cw / ch; const s = opts.shift ? opts.shift(cw, ch) : [0, 0]; if (s[0] || s[1]) cam.setViewOffset(cw, ch, -s[0] * cw, -s[1] * ch, cw, ch); cam.updateProjectionMatrix();
  }
  const ro = new ResizeObserver(() => { size(); wake(); }); ro.observe(host);

  let taken = [];
  function place(tag, x, y, z, show, keep) {
    v3.set(x, y, z).project(cam); if (!show || v3.z >= 1) { tag.style.opacity = 0; return; }
    const X = ((v3.x + 1) / 2) * cw, Y = ((1 - v3.y) / 2) * ch, hw = tag.offsetWidth / 2, r = [X - hw, Y - tag.offsetHeight, X + hw, Y];
    if (!keep && taken.some((o) => r[0] < o[2] && r[2] > o[0] && r[1] < o[3] - 4 && r[3] - 4 > o[1])) { tag.style.opacity = 0; return; }
    taken.push(r); tag.style.opacity = 1; tag.style.transform = `translate(-50%,-100%) translate(${X.toFixed(1)}px,${Y.toFixed(1)}px)`;
  }
  function near() {
    let best = 16 * 16, b = null; const mx = ((ptr.x + 1) / 2) * cw, my = ((1 - ptr.y) / 2) * ch;
    for (const p of pts) { if (p.f < 0.4) continue; v3.copy(p.p).project(cam); if (v3.z > 1) continue; const dx = ((v3.x + 1) / 2) * cw - mx, dy = ((1 - v3.y) / 2) * ch - my, d = dx * dx + dy * dy; if (d < best) { best = d; b = p; } }
    hover = b;
  }

  function frame(now, once, blind) {
    const dt = once ? 1 / 30 : Math.min(0.05, (now - last) / 1000 || 0.016); last = now; clock += dt; uTime.value = clock;
    const ease = (r) => (still ? 1 : 1 - Math.exp(-r * dt)); taken = [];
    if (!cloudy) {
      if (inside && !drag) { ray.setFromCamera(ptr, cam); const hit = ray.intersectObjects([...blocks.values()].map((b) => b.m), false)[0]; hover = hit ? hit.object.userData.key : null; } else if (!inside) hover = null;
      const order = [...blocks.entries()].sort((a, b) => (b[0] === hover) - (a[0] === hover) || b[1].w * b[1].d - a[1].w * a[1].d);
      for (const [k, b] of order) {
        const go = clock > b.at ? b.to : b.h;             // each block answers a moment after the last
        if (still) { b.h = b.to; b.vel = 0; } else { b.vel += ((go - b.h) * 95 - b.vel * 11) * dt; b.h += b.vel * dt; }
        const dn = b.h < 0, h = Math.max(0.035, Math.abs(b.h)), u = b.m.material.uniforms;
        u.uSize.value.set(b.w, h, b.d); b.m.scale.set(b.w, dn ? -h : h, b.d); b.m.position.set(b.x, dn ? -h / 2 : h / 2, b.z);
        const strong = clamp(Math.abs(b.h) / UP * 1.4); if (b.total) u.uTint.value.copy(GOLD); else u.uTint.value.copy(FOG).lerp(dn ? HEAT : ICE, clamp(strong * 2.2));
        u.uHot.value = strong * 0.6; u.uHover.value = mix(u.uHover.value, hover === k ? 1 : 0, ease(10)); u.uFade.value = mix(u.uFade.value, b.dim ? 0.55 : 1, ease(6));
        b.m.renderOrder = 10 + Math.round(20 - b.m.position.distanceTo(cam.position));
        if (b.range) { const a = Math.min(b.lo, b.hi), z = Math.max(b.lo, b.hi), l = Math.max(0.03, z - a), g = b.ghost.material.uniforms; b.k = mix(b.k, 1, ease(3)); b.ghost.visible = true; g.uSize.value.set(b.w * 0.34, l, b.d * 0.34); b.ghost.scale.set(b.w * 0.34, l * b.k, b.d * 0.34); b.ghost.position.set(b.x, (a + z) / 2, b.z); b.ghost.renderOrder = b.m.renderOrder + 1; } else b.ghost.visible = false;
        place(b.tag, b.x, Math.max(b.h, b.range ? Math.max(b.lo, b.hi) : 0, 0) + 0.1, b.z, Math.min(b.w, b.d) > (small ? 0.62 : 0.34) || hover === k, hover === k);
      }
    } else {
      if (inside && !drag) near(); else if (!inside) hover = null; canvas.style.cursor = drag ? 'grabbing' : hover ? 'pointer' : 'grab';
      if (dots) {
        glideFrom = mix(glideFrom, 0, ease(2.6)); const spin = 1 + Math.sin(clock * 0.6) * 0.03;
        pts.forEach((p, i) => { p.p.lerp(p.to, ease(3.4)); p.f = mix(p.f, p.on ? 1 : 0, ease(4)); const s = p.s * p.f * (hover === p ? 2.4 : spin); m4.makeScale(s, s, s).setPosition(p.p); dots.setMatrixAt(i, m4);
          c3.copy(p.p.y >= 0 ? ICE : HEAT); c3.lerp(FOG, 1 - clamp(Math.abs(p.p.y) / R * 2.4 + 0.12)); if (!p.clear) c3.multiplyScalar(0.42); if (hover === p) c3.copy(GOLD); dots.geometry.attributes.aTint.setXYZ(i, c3.r, c3.g, c3.b); });
        dots.instanceMatrix.needsUpdate = true; dots.geometry.attributes.aTint.needsUpdate = true;
      }
      if (hover) { tip.children[0].textContent = hover.t; tip.children[1].textContent = hover.note || ''; place(tip, hover.p.x, hover.p.y + 0.12, hover.p.z, true, true); } else tip.style.opacity = 0;
      ends.forEach((e) => place(e.tag, e.p.x, e.p.y, e.p.z, !!e.tag.children[0].textContent));
    }
    if (Math.abs(azV) > 1e-4 && !drag) { taz += azV; azV *= 0.94; }
    if (!still && !drag && clock - touched > 3 && !(cloudy && hover)) taz += dt * (cloudy ? 0.1 : 0.0);
    spx = mix(spx, inside ? px : 0, ease(3)); spy = mix(spy, inside ? py : 0, ease(3));
    const sway = still || cloudy ? 0 : Math.sin(clock * 0.24) * 0.16; az = mix(az, taz + sway + spx * 0.1, ease(6)); el = mix(el, tel + spy * 0.05, ease(6));
    const fit = (opts.zoom || 1) * Math.max(1, (cloudy ? 1.0 : 1.3) / cam.aspect) * 12.6;
    cam.position.set(Math.sin(az) * Math.cos(el) * fit, Math.sin(el) * fit, Math.cos(az) * Math.cos(el) * fit); cam.lookAt(0, 0, 0);
    if (blind) return;
    if (glow) composer.render(dt); else renderer.render(scene, cam);
    if (!once) { frames++; if (dt > 0.042) slow++; if (frames === 50) { if (slow > 28) { if (glow) glow = false; else if (ratio > 0.8) { ratio = Math.max(0.75, ratio * 0.7); size(); } } frames = slow = 0; } }
  }
  const loop = (t) => { raf = 0; if (!visible || document.hidden) return; frame(t); raf = requestAnimationFrame(loop); };
  const wake = () => { if (still) { for (let i = 0; i < 3; i++) frame(performance.now(), true, i < 2); if (!raf) raf = requestAnimationFrame(() => { raf = 0; frame(performance.now(), true); }); return; } if (!raf && visible && !document.hidden) { last = performance.now(); raf = requestAnimationFrame(loop); } };
  const io = new IntersectionObserver(([e]) => { visible = e.isIntersecting; if (visible) wake(); }); io.observe(host); document.addEventListener('visibilitychange', wake);
  if (still) canvas.addEventListener('pointermove', wake);
  const lost = (e) => { e.preventDefault(); visible = false; if (opts.onLost) opts.onLost(); }; canvas.addEventListener('webglcontextlost', lost);
  size();

  return {
    /** items: [{key, w, v|null, lo?, hi?, note, dim?}], top: the largest move any force makes here, so every push shares one scale */
    blocks(items, top) {
      const row = opts.kind === 'pillars', map = row ? null : treemap(items.map((i) => ({ key: i.key, v: i.w })), W, D), seen = new Set(), to = (v) => clamp(v / (top || 1), -1.25, 1.25) * UP;
      items.forEach((i, n) => {
        let b = blocks.get(i.key); if (!b) { b = block(i.key); blocks.set(i.key, b); } seen.add(i.key);
        if (row) { const s = W / items.length; b.x = -W / 2 + s * (n + 0.5); b.z = 0; b.w = Math.min(0.78, s * 0.68); b.d = 0.95; } else { const a = map[i.key]; if (!a) return; b.x = a.x; b.z = a.z; b.w = Math.max(0.05, a.w - 0.1); b.d = Math.max(0.05, a.d - 0.1); }
        b.to = i.v == null ? 0 : to(i.v); b.at = clock + n * 0.045; b.range = i.lo != null && i.hi != null; if (b.range) { b.lo = to(i.lo); b.hi = to(i.hi); }
        b.dim = i.v == null || i.dim; b.tag.className = `fx-tag${i.v < 0 ? ' is-down' : ''}${i.v == null ? ' is-none' : ''}`; b.tag.children[0].textContent = i.label || i.key; b.tag.children[1].textContent = i.note || '';
      });
      for (const [k, b] of blocks) if (!seen.has(k)) { plate.remove(b.m, b.ghost); b.tag.remove(); blocks.delete(k); }
      const sum = items.reduce((a, i) => a + (i.v || 0) * i.w, 0); heat.value = sum < 0 ? 0.8 : 0.1; wake();
    },
    /** points: [{t, note, x, y, z, clear, ref}] in -1..1, or x == null to leave it out; names: six axis-end captions */
    cloud(points, names) {
      if (!dots) {
        const g = new IcosahedronGeometry(1, small ? 0 : 1); g.setAttribute('aTint', new InstancedBufferAttribute(new Float32Array(points.length * 3), 3));
        dots = new InstancedMesh(g, new ShaderMaterial({ transparent: true, depthWrite: false, blending: AdditiveBlending,
          vertexShader: 'attribute vec3 aTint; varying vec3 vT; varying float vF; void main(){ vec4 w=modelMatrix*instanceMatrix*vec4(position,1.); vec3 n=normalize(mat3(modelMatrix)*mat3(instanceMatrix)*normal); vF=abs(dot(n,normalize(cameraPosition-w.xyz))); vT=aTint; gl_Position=projectionMatrix*viewMatrix*w; }',
          fragmentShader: 'varying vec3 vT; varying float vF; void main(){ gl_FragColor=vec4(vT*(.35+1.25*pow(vF,2.)),1.); }' }), points.length);
        dots.frustumCulled = false; cloud.add(dots); pts = points.map(() => ({ p: new Vector3(), to: new Vector3(), f: 0 }));
      }
      points.forEach((q, i) => { const p = pts[i]; p.t = q.t; p.note = q.note; p.clear = q.clear; p.ref = q.ref; p.on = q.x != null; p.s = q.clear ? 0.052 : 0.032; if (p.on) p.to.set(q.x * R, q.y * R, q.z * R); });
      ends.forEach((e, i) => { e.tag.children[0].textContent = names[i] || ''; }); wake();
    },
    skip(s) { for (let i = 0; i < s * 30; i++) frame(0, true, true); frame(performance.now(), true); },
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
    bench(n = 40) { const gl = renderer.getContext(), q = new Uint8Array(4), done = () => gl.readPixels(0, 0, 1, 1, gl.RGBA, gl.UNSIGNED_BYTE, q); done(); const t0 = performance.now(); for (let i = 0; i < n; i++) frame(0, true); done(); return (performance.now() - t0) / n; },
    state: () => ({ clock, glow, ratio, hover: hover && (hover.t || hover), blocks: [...blocks.entries()].map(([k, b]) => [k, +b.h.toFixed(3)]), points: pts.filter((p) => p.on).length }),
    at(t) { const p = pts.find((x) => x.t === t); if (!p) return null; v3.copy(p.p).project(cam); return [((v3.x + 1) / 2) * cw, ((1 - v3.y) / 2) * ch]; },
    destroy() { cancelAnimationFrame(raf); visible = false; ro.disconnect(); io.disconnect(); document.removeEventListener('visibilitychange', wake); window.removeEventListener('pointermove', move); window.removeEventListener('pointerup', up);
      scene.traverse((o) => { if (o.geometry) o.geometry.dispose(); if (o.material) o.material.dispose(); }); composer.dispose(); renderer.dispose(); canvas.removeEventListener('webglcontextlost', lost); renderer.forceContextLoss(); canvas.remove(); labels.remove(); },
  };
}
