// The words, buttons and flat fallback around the forces scene. Every figure arrives measured; this
// file only flips a sign when the force falls instead of rises, which is what a linear reading means.

const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };
const pct = (v) => { const a = Math.abs(v), d = a >= 0.95 ? 1 : 2; return Number(a.toFixed(d)) === 0 ? `${(0).toFixed(d)}%` : `${v > 0 ? '+' : '−'}${a.toFixed(d)}%`; };
const sure = (r) => r && (r.e === 'clear' || r.e === 'tentative');

export function mount(root, P, on = {}) {
  const still = matchMedia('(prefers-reduced-motion: reduce)').matches; let scene = null, pick = 0, dir = 1, dead = false, timer = 0;
  root.innerHTML = ''; root.className = `fx is-${P.kind}`;
  const room = el('div', 'fx-room'), flat = el('div', 'fx-flat'), head = el('div', 'fx-head'), big = el('p', 'fx-big'), say = el('p', 'fx-say'), foot = el('div', 'fx-foot'), chips = el('div', 'fx-chips'), way = el('div', 'fx-way');
  head.setAttribute('aria-live', 'polite'); head.append(big, say); foot.append(chips); chips.setAttribute('role', 'group'); way.setAttribute('role', 'group'); way.setAttribute('aria-label', 'Direction');
  root.append(room, flat, head, foot);
  const F = P.forces;

  F.forEach((f, i) => { const b = el('button', '', f.label); b.type = 'button'; b.onclick = () => { stop(); pick = i; draw(); if (on.use) on.use(f.key); }; chips.append(b); });
  if (P.kind === 'push') { chips.setAttribute('aria-label', 'Push a force'); [[1, 'Rises'], [-1, 'Falls']].forEach(([d, t]) => { const b = el('button', '', t); b.type = 'button'; b.dataset.d = d; b.onclick = () => { stop(); dir = d; draw(); }; way.append(b); }); foot.append(way); }
  if (P.kind === 'cloud') chips.setAttribute('aria-label', 'Which force is up and down');
  if (P.kind === 'pillars') chips.hidden = true;
  const stop = () => { clearInterval(timer); timer = 0; };

  function draw() {
    const f = F[pick]; [...chips.children].forEach((b, i) => b.setAttribute('aria-pressed', String(i === pick))); [...way.children].forEach((b) => b.setAttribute('aria-pressed', String(Number(b.dataset.d) === dir)));
    if (P.kind === 'push') {
      const r = P.total[f.key], ok = sure(r);
      big.textContent = ok ? pct(r.v * dir) : 'No clear move'; big.className = `fx-big${!ok ? ' is-none' : r.v * dir < 0 ? ' is-down' : ''}`;
      say.textContent = ok ? `The portfolio's typical move in a week when ${dir > 0 ? f.up : f.down}. About ${Math.round(Math.abs(r.v) * 100).toLocaleString('en-US', { style: 'currency', currency: 'USD', maximumFractionDigits: 0 })} for every $10,000.${r.e === 'tentative' ? ' The evidence is tentative.' : ''}`
        : `In weeks when ${dir > 0 ? f.up : f.down}, the portfolio's move could not be told apart from noise.`;
      const items = P.rows.map((h) => { const x = h.r[f.key], y = sure(x); return { key: h.t, w: h.w, v: y ? x.v * dir : null, dim: y && x.e === 'tentative', note: y ? pct(x.v * dir) : 'no clear link' }; });
      if (scene) scene.blocks(items, P.top);
      bars(items.map((i) => ({ label: i.key, v: i.v, note: i.note })));
    } else if (P.kind === 'pillars') {
      const items = F.map((x) => { const r = P.total[x.key], y = sure(r); return { key: x.key, label: x.label, w: 1, v: y ? r.v : null, lo: r ? r.lo : null, hi: r ? r.hi : null, note: y ? pct(r.v) : 'no clear link' }; });
      const top = items.filter((i) => i.v != null).sort((a, b) => Math.abs(b.v) - Math.abs(a.v))[0], g = top && F.find((x) => x.key === top.key);
      big.textContent = top ? pct(top.v) : 'No clear link'; big.className = `fx-big${!top ? ' is-none' : top.v < 0 ? ' is-down' : ''}`;
      say.textContent = top ? `${P.name}'s typical move in a week when ${g.up}. The biggest of the five. The thin glass is the 90% range.` : `None of the five forces moved ${P.name} in a way that can be told apart from noise. The thin glass is the 90% range.`;
      if (scene) scene.blocks(items, P.top);
      bars(items);
    } else {
      const others = F.filter((x) => x !== f).slice(0, 2), ax = [others[0], f, others[1]], idx = ax.map((x) => F.indexOf(x)); let shown = 0, up = 0, dn = 0;
      const pts = P.points.map((p) => { const v = idx.map((i) => p.v[i]); const has = v.every((x) => x != null); if (has) { shown++; if (p.c[idx[1]]) { if (v[1] > 0) up++; else dn++; } }
        const s = (x, i) => Math.max(-1.12, Math.min(1.12, x / F[idx[i]].span)); return { t: p.t, ref: p, clear: !!p.c[idx[1]], x: has ? s(v[0], 0) : null, y: has ? s(v[1], 1) : 0, z: has ? s(v[2], 2) : 0, note: has ? `${p.n || ''}${p.n ? ', ' : ''}${pct(v[1])} with ${f.short}` : '' }; });
      big.textContent = shown.toLocaleString('en-US'); big.className = 'fx-big';
      say.textContent = `measured stocks, floating by what they moved with. ${up} clearly rose when ${f.short} rose, ${dn} clearly fell. Hover one, tap to open it.`;
      if (scene) scene.cloud(pts, [`Rises with ${ax[0].short}`, `Falls with ${ax[0].short}`, `Rises with ${ax[1].short}`, `Falls with ${ax[1].short}`, `Rises with ${ax[2].short}`, `Falls with ${ax[2].short}`]);
      bars(P.points.filter((p) => p.c[idx[1]]).sort((a, b) => Math.abs(b.v[idx[1]]) - Math.abs(a.v[idx[1]])).slice(0, 10).map((p) => ({ label: p.t, v: p.v[idx[1]], note: pct(p.v[idx[1]]) })));
    }
  }
  function bars(items) {
    if (scene) { flat.innerHTML = ''; return; }
    const top = Math.max(0.01, ...items.map((i) => Math.abs(i.v || 0))); flat.innerHTML = '';
    items.slice(0, 12).forEach((i) => { const r = el('div', 'fx-row'); const b = el('i'); b.style.width = `${(46 * Math.abs(i.v || 0)) / top}%`; b.className = i.v < 0 ? 'is-down' : ''; const t = el('span'); t.append(b); r.append(el('b', '', i.label), t, el('em', '', i.note)); flat.append(r); });
  }
  draw();
  if (P.scene && document.createElement('canvas').getContext('webgl2')) P.scene().then((m) => {
    if (dead) return;
    scene = m.createForces(room, { kind: P.kind, still, zoom: P.kind === 'cloud' ? 0.8 : 0.92, shift: (w) => (w > 760 ? [P.kind === 'pillars' ? 0.08 : 0.13, P.kind === 'cloud' ? 0 : 0.03] : [0, 0.1]),
      onPick: (p) => on.open && on.open(p.ref), onLost: () => { scene = null; root.classList.remove('has-3d'); draw(); } });
    draw();
    if (scene && !scene.works()) { scene.destroy(); scene = null; draw(); return; }
    root.classList.add('has-3d'); root.__scene = scene; draw();
    // Shows what the buttons do once round, then waits.
    if (P.kind === 'push' && !still) { let n = 0; timer = setInterval(() => { if (++n >= F.length) { stop(); pick = 0; draw(); return; } pick = n; draw(); }, 2600); }
  }).catch(() => {});
  return { destroy() { dead = true; stop(); if (scene) scene.destroy(); root.innerHTML = ''; } };
}
