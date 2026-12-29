// The first trading day at least 31 days after a sale. Checked against utils/tax_swaps.back_on
// for every day it covers by tests/test_tax_swaps.py.
const CLOSED = new Set(["2026-01-01", "2026-01-19", "2026-02-16", "2026-04-03", "2026-05-25", "2026-06-19", "2026-07-03", "2026-09-07", "2026-11-26", "2026-12-25",
  "2027-01-01", "2027-01-18", "2027-02-15", "2027-03-26", "2027-05-31", "2027-06-18", "2027-07-05", "2027-09-06", "2027-11-25", "2027-12-24", "2028-01-17"]);
export const FIRST = "2026-01-02", LAST = "2027-12-31";
const iso = (d) => d.toISOString().slice(0, 10);
const open = (d) => d.getUTCDay() % 6 !== 0 && !CLOSED.has(iso(d));

/** @param {string} sold */
export function backOn(sold) {
  const d = new Date(sold + "T00:00:00Z");
  if (Number.isNaN(d.getTime()) || sold < FIRST || sold > LAST) return "";
  d.setUTCDate(d.getUTCDate() + 31);
  while (!open(d)) d.setUTCDate(d.getUTCDate() + 1);
  return iso(d);
}

/** This year's federal tax cut by a loss: gains first (15%), then up to $3,000 of other income.
 * @param {number} loss @param {number} gains @param {number} rate */
export function saved(loss, gains, rate) {
  const onGains = Math.min(loss, gains), other = Math.min(loss - onGains, 3000);
  return { tax: onGains * 0.15 + (other * rate) / 100, carry: loss - onGains - other };
}

/** The day an order placed now would trade: after 4pm in New York, the next session. @param {Date} now */
export function saleDay(now) {
  const p = Object.fromEntries(new Intl.DateTimeFormat("en-CA", { timeZone: "America/New_York", year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", hourCycle: "h23" }).formatToParts(now).map((x) => [x.type, x.value]));
  const d = new Date(`${p.year}-${p.month}-${p.day}T00:00:00Z`);
  if (Number(p.hour) >= 16) d.setUTCDate(d.getUTCDate() + 1);
  while (!open(d)) d.setUTCDate(d.getUTCDate() + 1);
  return iso(d);
}
