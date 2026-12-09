// The landing page's route: a server component, so the hero's live X-ray is rendered with real
// readings in the first HTML, regenerated at most hourly (ISR), instead of a client fetch after
// the JavaScript loads. Only the starter mixes' readings are sent (~30 tickers, a few KB); the
// full feed follows in the browser for tickers a visitor adds. If the feed cannot be read at
// build or revalidation, the hero falls back to its static sample -- never invented numbers.
import Landing from './Landing';
import type { XrayFeed } from './blend';
import { PRESETS } from './presets';

export const revalidate = 3600;

const SEO_ORIGIN = process.env.SEO_ORIGIN ?? "https://seo.unstructuredalpha.com";

async function starterFeed(): Promise<XrayFeed | null> {
  try {
    const r = await fetch(`${SEO_ORIGIN}/xray.json`, { next: { revalidate: 3600 }, signal: AbortSignal.timeout(8000) });
    if (!r.ok) return null;
    const d = (await r.json()) as XrayFeed;
    if (!d || !d.s || !Object.keys(d.s).length) return null;
    const want = new Set(PRESETS.flatMap(([, ts]) => ts));
    const s: XrayFeed["s"] = {};
    for (const t of Object.keys(d.s)) if (want.has(t)) s[t] = d.s[t];
    return { ...d, s };
  } catch {
    return null;
  }
}

export default async function Page() {
  return <Landing xray={await starterFeed()} />;
}
