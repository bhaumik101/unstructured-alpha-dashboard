// The crash test's arithmetic. One file, used by the landing page and the app (byte-identical
// copies, checked by tests/test_crash.py) and mirrored by utils/crash_test.py for the daily email.
//
// A position is {t, value, held?, price?, r: {crashKey: [ratios, first is 1]}}. A ratio is what one
// dollar had become by that day, dividends included. Nothing is filled in: a holding with no
// history for a crash is left out of it and named.

export const CRASHES = [
  { key: 'y08', year: '2008', name: 'Financial crisis', start: '2007-10-09', end: '2009-03-09' },
  { key: 'y18', year: '2018', name: 'Rate scare', start: '2018-09-20', end: '2018-12-24' },
  { key: 'y20', year: '2020', name: 'Covid', start: '2020-02-19', end: '2020-03-23' },
  { key: 'y22', year: '2022', name: 'Inflation', start: '2022-01-03', end: '2022-10-12' },
  { key: 'y25', year: '2025', name: 'Tariffs', start: '2025-02-19', end: '2025-04-08' },
];

export function covered(positions, key) {
  return positions.filter((p) => p.value > 0 && p.r && p.r[key] && p.r[key].length > 1);
}

/** Dollars lost on each day of the crash, buying nothing and selling nothing. */
export function lossPath(positions, key) {
  const ps = covered(positions, key);
  const n = ps.length ? Math.min(...ps.map((p) => p.r[key].length)) : 0;
  const out = new Array(n).fill(0);
  for (const p of ps) for (let i = 0; i < n; i++) out[i] += p.value * (1 - p.r[key][i]);
  return out;
}

export function worst(positions, key) {
  const path = lossPath(positions, key);
  let day = 0;
  for (let i = 1; i < path.length; i++) if (path[i] > path[day]) day = i;
  return { loss: path.length ? Math.max(0, path[day]) : 0, day, days: path.length };
}

/** The share of the holdings' value with prices for this crash, 0 to 1. Cash isn't a holding. */
export function coverage(positions, key) {
  const all = positions.reduce((a, p) => a + p.value, 0);
  return all ? covered(positions, key).reduce((a, p) => a + p.value, 0) / all : 0;
}

/** Never rounds a gap away: 99.7% covered is 99%, not 100%. */
export function coverPct(x) {
  return x >= 0.99999 ? '100%' : x > 0 && x < 0.01 ? 'under 1%' : `${Math.floor(100 * x + 1e-9)}%`;
}

/** The crash that hurts this mix most. It has to cover most of the account to count. */
export function crashNumber(positions) {
  let best = null;
  for (const c of CRASHES) {
    const cov = coverage(positions, c.key);
    if (cov < 0.5) continue;
    const w = worst(positions, c.key);
    if (!best || w.loss > best.loss) best = { key: c.key, loss: w.loss, coverage: cov };
  }
  return best;
}

/**
 * Dollars to sell of each holding so the same crash costs no more than `limit`.
 * 'fewest': sell what fell furthest first, which moves the least money.
 * 'even': sell the same share of everything, which keeps the mix.
 */
export function repair(positions, key, limit, mode) {
  const sells = {};
  const left = positions.map((p) => ({ ...p }));
  const cap = Math.max(0, limit);
  if (mode === 'even') {
    const w = worst(left, key).loss;
    const cut = w > cap ? 1 - cap / w : 0;
    for (const p of covered(left, key)) if (cut > 0) sells[p.t] = p.value * cut;
    return sells;
  }
  for (let turn = 0; turn < 400; turn++) {
    const w = worst(left, key);
    if (w.loss <= cap + 0.005) break;
    let pick = null;
    for (const p of covered(left, key)) {
      const fell = 1 - p.r[key][w.day];
      if (fell > 0 && (!pick || fell > pick.fell)) pick = { p, fell };
    }
    if (!pick) break;
    const d = Math.min(pick.p.value, (w.loss - cap) / pick.fell);
    pick.p.value -= d;
    if (pick.p.value < 0.005) pick.p.value = 0;
    sells[pick.p.t] = (sells[pick.p.t] || 0) + d;
  }
  return sells;
}

/** Whole shares for a whole-share holding, thousandths for a fractional one; rounded up, never past what is held. */
export function toShares(dollars, held, price) {
  if (!(dollars > 0) || !(price > 0) || !(held > 0)) return 0;
  const whole = Math.abs(held - Math.round(held)) < 1e-6;
  const n = whole ? Math.ceil(dollars / price - 1e-9) : Math.ceil((dollars / price) * 1000 - 1e-6) / 1000;
  return Math.min(held, n);
}

/**
 * Orders (largest first) and the account after them. Rounding up to whole shares can sell a holding
 * that was cushioning a different day, so it goes round again until every day is inside the limit.
 */
export function orders(positions, key, limit, mode) {
  let after = positions.map((p) => ({ ...p }));
  const sold = {}, n = {};
  for (let pass = 0; pass < 12 && worst(after, key).loss > Math.max(0, limit) + 0.01; pass++) {
    const sells = repair(after, key, limit, mode);
    after = after.map((p) => {
      const d = sells[p.t] || 0;
      if (d < 0.005) return p;
      const priced = p.price > 0 && p.held > 0;
      const shares = priced ? toShares(d, p.held, p.price) : 0;
      const all = priced && shares >= p.held, dollars = all ? p.value : Math.min(p.value, priced ? shares * p.price : d);
      sold[p.t] = (sold[p.t] || 0) + dollars; n[p.t] = (n[p.t] || 0) + shares;
      return { ...p, value: all ? 0 : p.value - dollars, held: priced ? p.held - shares : p.held };
    });
  }
  const list = positions.filter((p) => sold[p.t] > 0).map((p) => ({
    t: p.t, shares: n[p.t] ? Math.min(p.held, Number(n[p.t].toFixed(3))) : null, held: p.held || null, price: p.price || null, dollars: sold[p.t] }));
  list.sort((a, b) => b.dollars - a.dollars);
  return { orders: list, after, sold: list.reduce((a, o) => a + o.dollars, 0), loss: worst(after, key).loss };
}
