// The crash stage: the account as a block of glass towers put through a real crash, then the limit
// and the trades that keep it. Plain DOM, no framework, so the landing page and the app run the same
// file. The 3D scene (crash-3d.js) loads after the numbers; without WebGL the flat columns stay.

import { CRASHES, covered, coverage, coverPct, crashNumber, lossPath, orders, worst } from './crash-engine.js';

const usd = (v) => `$${Math.round(Math.abs(v)).toLocaleString('en-US')}`;
const pct = (v) => `${Math.round(v * 100)}%`;
const nice = (n) => (Math.abs(n - Math.round(n)) < 1e-6 ? Math.round(n).toLocaleString('en-US') : n.toFixed(3).replace(/0+$/, ''));
const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };

function dateAt(c, i, n, dates) {
  const iso = dates && dates[c.key] && dates[c.key][i];
  const a = Date.parse(c.start), b = Date.parse(c.end);
  const d = iso ? new Date(`${iso}T12:00:00Z`) : new Date(a + ((b - a) * i) / Math.max(1, n - 1) + 43200000);
  return d.toLocaleDateString('en-US', { month: 'short', day: 'numeric', year: 'numeric', timeZone: 'UTC' });
}

/**
 * props: {positions, cash, dates, market: {key: [ratios]}, limit (dollars) | limitPct, mode, crash, locked, autoplay,
 *   wait: stand whole until someone presses the button (or 7 seconds pass), scene: () => import('./crash-3d.js'), view: scene options}
 *   partial: [tickers with no price today]: the account's size is unknown, so dollars only, no trades,
 * on: {change(state), use(), crash()}
 */
export function mount(root, props, on = {}) {
  const still = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  let P = props, scene = null, five = false, dead = false, waiting = 0, hold = 0, key, day = 0, raf = 0, mode = props.mode || 'fewest', limit = null, fixing = false;
  root.innerHTML = '';
  root.className = 'cs';

  const tabs = el('div', 'cs-tabs'); tabs.setAttribute('role', 'group'); tabs.setAttribute('aria-label', 'Choose a crash');
  const head = el('div', 'cs-head'), when = el('div', 'cs-when'), lost = el('div', 'cs-lost'), vs = el('div', 'cs-vs');
  const big = el('div', 'cs-big'); big.append(when, lost, vs);
  const save = el('button', 'cs-save', 'Save image'); save.type = 'button';
  const see = el('div', 'cs-see'); see.setAttribute('role', 'group'); see.setAttribute('aria-label', 'View');
  const views = [[false, 'One crash'], [true, 'All five']].map(([v, label]) => {
    const b = el('button', '', label); b.type = 'button';
    b.onclick = () => { release(); five = v; fixing = true; if (scene) scene.view(v ? 'five' : 'city'); draw(); };
    see.append(b); return [v, b];
  });
  see.hidden = true;
  const tools = el('div', 'cs-tools'); tools.append(see, save);
  head.append(big, tools);
  const room = el('div', 'cs-room'), go = el('button', 'cs-go'); go.type = 'button'; go.append(el('span', '', 'Crash it')); go.hidden = true;
  const floor = el('div', 'cs-floor'), cols = el('div', 'cs-cols'), line = el('div', 'cs-line'), tag = el('span', '', 'S&P 500');
  line.append(tag); floor.append(cols, line);
  const time = el('div', 'cs-time'), play = el('button', 'cs-play', 'Replay'), scrub = el('input');
  play.type = 'button'; scrub.type = 'range'; scrub.min = 0; scrub.step = 1; scrub.setAttribute('aria-label', 'Day of the crash');
  time.append(play, scrub);
  const gone = el('p', 'cs-gone');
  const fix = el('div', 'cs-fix');
  const q = el('label', 'cs-q'), qt = el('span', '', 'The most I could stand to lose'), qv = el('b'), dial = el('input');
  dial.type = 'range'; dial.min = 0; dial.max = 100; dial.step = 1;
  q.append(qt, qv, dial);
  const how = el('div', 'cs-how'); how.setAttribute('role', 'group'); how.setAttribute('aria-label', 'How to get there');
  const modes = [['fewest', 'Move the least money'], ['even', 'Trim everything evenly']].map(([k, label]) => {
    const b = el('button', '', label); b.type = 'button';
    b.onclick = () => { mode = k; fixing = true; draw(); tell(); };
    how.append(b); return [k, b];
  });
  const list = el('div', 'cs-orders'); list.setAttribute('aria-live', 'polite');
  fix.append(q, how, list);
  const view = el('div', 'cs-view'), dock = el('div', 'cs-dock'); dock.append(tabs, time);
  view.append(room, floor, head, go, dock); root.append(view, gone, fix);

  const C = () => CRASHES.find((c) => c.key === key);
  const total = () => P.positions.reduce((a, p) => a + p.value, 0) + (P.cash || 0);
  const part = () => (P.partial && P.partial.length ? P.partial : null);
  const plan = () => (part() ? { orders: [], after: P.positions, sold: 0, loss: worst(P.positions, key).loss } : orders(P.positions, key, limit, mode));

  function tell() {
    if (!on.change) return;
    const p = plan();
    on.change({ crash: key, limit: Math.round(limit), mode, orders: p.orders, loss: Math.round(worst(P.positions, key).loss), after: Math.round(p.loss) });
  }
  function release() { clearTimeout(hold); if (!waiting) return; clearTimeout(waiting); waiting = 0; go.hidden = true; root.classList.remove('is-waiting'); }
  function choose(k, run) {
    release(); key = k;
    const w = worst(P.positions, k);
    scrub.max = Math.max(1, w.days - 1);
    if (run && !still) animate(w.day); else { day = w.day; draw(); }
  }
  function animate(to) {
    cancelAnimationFrame(raf); clearTimeout(hold); fixing = false;
    if (five) { five = false; if (scene) scene.view('city'); }
    if (on.crash) on.crash(key);
    const t0 = performance.now(), ms = 4200;
    const step = (t) => {
      const u = Math.min(1, (t - t0) / ms);
      day = Math.round(to * (u < 0.5 ? 2 * u * u : 1 - ((-2 * u + 2) ** 2) / 2));
      draw(true);
      if (u < 1) raf = requestAnimationFrame(step);
      else hold = setTimeout(() => { fixing = true; draw(); }, 2400);     // let the loss land before the trades undo it
    };
    raf = requestAnimationFrame(step);
  }

  function draw(moving) {
    const c = C(), sum = total(), p = plan();
    const showFix = fixing && p.orders.length > 0;
    const shown = showFix ? p.after : P.positions;
    const freed = showFix ? p.sold : 0;
    const path = lossPath(shown, key), now = path.length ? path[Math.min(day, path.length - 1)] : 0;

    if (!tabs.childElementCount || tabs.childElementCount !== CRASHES.length) {
      tabs.innerHTML = '';
      CRASHES.forEach((x) => {
        const b = el('button'); b.type = 'button'; b.dataset.k = x.key;
        b.append(el('b', '', x.year), el('span', '', x.name), el('em'), el('small'));
        b.onclick = () => { choose(x.key, true); tell(); };
        tabs.append(b);
      });
    }
    [...tabs.children].forEach((b) => {
      const has = covered(P.positions, b.dataset.k).length > 0, l = worst(P.positions, b.dataset.k).loss;
      b.setAttribute('aria-pressed', String(b.dataset.k === key)); b.disabled = !has;
      b.children[2].textContent = !has ? 'no history' : part() ? `−\u2060${usd(l)}` : `−${pct(sum ? l / sum : 0)}`;
      b.lastChild.textContent = part() ? 'coverage unknown' : `Covers ${coverPct(coverage(P.positions, b.dataset.k))}`;
    });

    const i = Math.min(day, Math.max(0, path.length - 1));
    when.textContent = dateAt(c, i, path.length, P.dates) + (showFix ? `, after ${p.orders.length === 1 ? 'one trade' : `${p.orders.length} trades`}` : '');
    lost.textContent = now >= 0.5 ? `−\u2060${usd(now)}` : now <= -0.5 ? `+${usd(now)}` : '$0';
    const m = P.market && P.market[key], mk = m ? m[Math.min(i, m.length - 1)] : null;
    const mine = sum ? now / sum : 0;
    vs.textContent = mk == null ? `${pct(mine)} of the account`
      : `Down ${pct(mine)} of ${usd(sum)}. The S&P 500 was down ${pct(1 - mk)}.`;
    const lead = part() ? `On the ${usd(sum)} we can price today. ` : `Covers ${coverPct(coverage(P.positions, key))} of your holdings. `;
    if (mine < 0) vs.textContent = `Up ${pct(-mine)}. The S&P 500 was down ${pct(1 - (mk || 1))}.`;
    vs.textContent = lead + (part() ? (mk == null ? '' : `The S&P 500 was down ${pct(1 - mk)}.`) : vs.textContent);

    const rows = shown.filter((x) => x.value > 0.5).map((x) => ({
      t: x.t, v: x.value, h: x.r && x.r[key] ? x.r[key][Math.min(day, x.r[key].length - 1)] : null }));
    const cash = (P.cash || 0) + freed;
    if (cash > 0.5) rows.push({ t: 'Cash', v: cash, h: 1, cash: true });
    if (scene) {
      const orig = Object.fromEntries(P.positions.map((x) => [x.t, x.value]));
      scene.city(rows.map((r) => ({ ...r, v0: r.cash ? r.v : orig[r.t] || r.v, note: r.cash ? usd(r.v) : r.h == null ? 'no history' : `${r.h >= 1 ? '+' : '−'}${pct(Math.abs(1 - r.h))}` })), mk);
      drawFive(fixing ? p.after : P.positions, sum);
    }
    while (cols.childElementCount > rows.length) cols.lastChild.remove();
    while (cols.childElementCount < rows.length) { const d = el('div', 'cs-col'); d.append(el('b'), el('i')); cols.append(d); }
    // A crash that some holding gained in needs headroom above 100%, so one scale fits all.
    const top = Math.max(1, ...rows.map((r) => r.h || 1));
    rows.forEach((r, n) => {
      const d = cols.children[n];
      d.className = `cs-col${r.cash ? ' is-cash' : ''}${r.h == null ? ' is-none' : ''}${moving ? ' is-moving' : ''}`;
      d.style.flexGrow = r.v; d.style.height = `${(100 * (r.h == null ? 1 : r.h)) / top}%`;
      d.children[0].textContent = r.t;
      d.children[1].textContent = r.cash ? usd(r.v) : r.h == null ? 'no history' : `${r.h >= 1 ? '+' : '−'}${pct(Math.abs(1 - r.h))}`;
      d.title = `${r.t}: ${usd(r.v)}${r.h == null ? ', no price history in this crash' : ` put in, ${usd(r.v * r.h)} left`}`;
      d.classList.toggle('is-thin', r.v / (sum || 1) < 0.07);
    });
    line.style.display = mk == null ? 'none' : ''; line.style.bottom = `${(100 * (mk || 1)) / top}%`;
    floor.setAttribute('role', 'img');
    floor.setAttribute('aria-label', `${when.textContent}: ${vs.textContent}`);
    scrub.value = day; scrub.setAttribute('aria-valuetext', when.textContent);

    const none = P.positions.filter((x) => x.value > 0 && !(x.r && x.r[key]));
    gone.textContent = part() ? `${part().join(', ')} ${part().length === 1 ? 'has' : 'have'} no price today, so this is not your whole account.` : none.length ? `${none.map((x) => x.t).join(', ')} had no price history in ${c.year}, so ${usd(none.reduce((a, x) => a + x.value, 0))} of this account isn't in the loss.` : '';

    views.forEach(([v, b]) => b.setAttribute('aria-pressed', String(v === five)));
    root.classList.toggle('is-five', five);
    const before = worst(P.positions, key).loss;
    qv.textContent = usd(limit); dial.value = sum ? Math.round((100 * limit) / sum) : 0;
    dial.setAttribute('aria-valuetext', `${usd(limit)}, ${pct(sum ? limit / sum : 0)} of the account`);
    modes.forEach(([k, b]) => b.setAttribute('aria-pressed', String(k === mode)));
    list.innerHTML = ''; q.hidden = how.hidden = !!part(); save.hidden = !!part(); see.hidden = !scene || !!part();
    if (part()) {
      list.append(el('p', 'cs-done', `Trades are paused. Without a price for ${part().join(', ')}, they would be sized against the wrong total.`));
    } else if (!p.orders.length) {
      list.append(el('p', 'cs-done', `Inside your limit. ${c.year} would have cost you ${usd(before)}.`));
    } else {
      list.append(el('p', 'cs-done', `${p.orders.length === 1 ? 'One trade takes' : `${p.orders.length} trades take`} the same crash from −\u2060${usd(before)} to −\u2060${usd(p.loss)}.`));
      const open = P.locked ? p.orders.slice(0, 1) : p.orders;
      const ol = el('ul');
      open.forEach((o) => {
        const li = el('li');
        li.append(el('b', '', o.shares ? `Sell ${nice(o.shares)} ${o.t}` : `Sell ${usd(o.dollars)} of ${o.t}`),
          el('span', '', o.shares ? `${usd(o.dollars)} of your ${nice(o.held)} shares` : `${pct(o.dollars / (P.positions.find((x) => x.t === o.t).value))} of what you hold`));
        ol.append(li);
      });
      list.append(ol);
      if (P.locked && p.orders.length > 1) {
        const b = el('button', 'cs-unlock', p.orders.length === 2 ? 'Unlock the other trade' : `Unlock the other ${p.orders.length - 1} trades`); b.type = 'button';
        b.onclick = () => on.use && on.use();
        list.append(b);
      }
    }
  }

  // The whole account through all five, against one limit.
  function drawFive(ps, sum) {
    scene.five(CRASHES.map((x) => {
      const path = lossPath(ps, x.key), w = worst(ps, x.key);
      return { year: x.year, path: path.length ? path.map((l) => 1 - l / sum) : null, note: `−${pct(sum ? w.loss / sum : 0)}` };
    }), sum ? limit / sum : 0, usd(limit));
  }

  function image() {
    const W = 1200, H = 630, k = document.createElement('canvas'); k.width = W; k.height = H;
    const g = k.getContext('2d'), c = C(), w = worst(P.positions, key), sum = total(), m = P.market && P.market[key];
    const bg = g.createRadialGradient(600, 560, 40, 600, 420, 760); bg.addColorStop(0, '#4a1408'); bg.addColorStop(0.5, '#0d1420'); bg.addColorStop(1, '#05070c');
    g.fillStyle = bg; g.fillRect(0, 0, W, H); g.fillStyle = '#ffd200';
    g.font = '800 128px Archivo, sans-serif'; g.fillText(`−${pct(sum ? w.loss / sum : 0)}`, 56, 168);
    g.fillStyle = '#fff'; g.font = '700 34px Archivo, sans-serif'; g.fillText(`My portfolio in the ${c.year} crash`, 60, 226);
    const cov = coverage(P.positions, key), note = [m ? `S&P 500: −${pct(1 - Math.min(...m))}` : '', cov < 0.99999 ? `Covers ${coverPct(cov)} of my holdings` : ''].filter(Boolean).join('. ');
    if (note) g.fillText(note, 60, 270);
    g.save();
    const all = [...covered(P.positions, key).map((p) => ({ t: p.t, v: p.value, h: p.r[key][w.day] })), ...(P.cash ? [{ t: 'Cash', v: P.cash, h: 1 }] : [])];
    const top = Math.max(1, ...all.map((a) => a.h)); let x = 60;
    const shownSum = all.reduce((n, a) => n + a.v, 0) || 1;
    all.forEach((a) => {
      const cw = ((W - 120) * a.v) / shownSum, ch = (230 * a.h) / top;
      const lost = 1 - Math.min(1, a.h), f = g.createLinearGradient(0, 540 - ch, 0, 540), tint = a.t === 'Cash' ? '255,196,0' : lost > 0.45 ? '255,80,30' : '150,215,255';
      f.addColorStop(0, `rgba(${tint},.75)`); f.addColorStop(1, `rgba(${tint},.16)`); g.fillStyle = f; g.fillRect(x, 540 - ch, cw - 6, ch); g.strokeStyle = `rgb(${tint})`; g.lineWidth = 2; g.strokeRect(x, 540 - ch, cw - 6, ch);
      g.strokeStyle = 'rgba(255,255,255,.2)'; g.strokeRect(x, 540 - 230 / top, cw - 6, 230 / top); g.fillStyle = '#fff'; g.font = '700 22px Archivo, sans-serif';
      if (cw > 74) g.fillText(a.t, x + 10, 540 - ch + 30); x += cw;
    });
    g.restore(); g.fillStyle = '#ffd200'; g.font = '700 26px Archivo, sans-serif'; g.fillText('Crash yours: unstructuredalpha.com', 60, 594);
    k.toBlob((b) => { const a = document.createElement('a'); a.href = URL.createObjectURL(b); a.download = `my-portfolio-${c.year}-crash.png`; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 4000); });
  }

  play.onclick = () => { release(); animate(worst(P.positions, key).day); };
  go.onclick = play.onclick;
  scrub.oninput = () => { release(); clearTimeout(hold); cancelAnimationFrame(raf); fixing = false; day = Number(scrub.value); draw(true); };
  scrub.onchange = () => { fixing = true; draw(); };
  dial.oninput = () => { release(); clearTimeout(hold); cancelAnimationFrame(raf); fixing = true; limit = (total() * Number(dial.value)) / 100; day = worst(P.positions, key).day; draw(); };
  dial.onchange = tell;
  save.onclick = image;

  function start(first) {
    const worstOne = crashNumber(P.positions);
    const sum = total();
    if (first || limit == null || limit > sum) limit = P.limit != null ? P.limit : sum * (P.limitPct || 0.25);
    const k = P.crash && covered(P.positions, P.crash).length ? P.crash : worstOne ? worstOne.key : (CRASHES.find((c) => covered(P.positions, c.key).length) || CRASHES[0]).key;
    choose(first || !key || !covered(P.positions, key).length ? k : key, first ? P.autoplay !== false : false);
    if (!first || still || P.autoplay === false) { fixing = true; draw(); }
    if (first && P.wait && !still) {                    // whole and unbroken until asked
      cancelAnimationFrame(raf); day = 0; fixing = false; go.hidden = false; root.classList.add('is-waiting'); draw();
      waiting = setTimeout(() => play.onclick(), 7000);
    }
    if (first) tell();
  }
  start(true);
  if (props.scene) {
    Promise.resolve().then(props.scene).then((m) => {
      if (dead) return;
      const test = document.createElement('canvas'); if (!test.getContext('webgl2')) return;
      scene = m.createScene(room, { still, onLost: () => { scene = null; root.classList.remove('has-3d'); see.hidden = true; five = false; draw(); }, ...(props.view || {}) });
      draw();
      if (scene && !scene.works()) { scene.destroy(); scene = null; draw(); return; }
      root.classList.add('has-3d'); root.__scene = scene; draw();
    }).catch(() => {});
  }
  return { update(next) { P = { ...P, ...next }; start(false); tell(); }, destroy() { dead = true; clearTimeout(waiting); clearTimeout(hold); if (scene) scene.destroy(); cancelAnimationFrame(raf); root.innerHTML = ''; } };
}
