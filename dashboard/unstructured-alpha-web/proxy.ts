import { NextResponse, type NextRequest } from "next/server";

// Someone who has already used the app goes straight to it, whether they typed the address or came
// from a search result. The app sets `ua_app` (scripts/inject_boot_splash.py): it holds "1", never
// who they are; the app's own remember-me cookie signs them in. /?home=1 always shows the landing.
// Crawlers and first visitors carry no cookie, so they get the page.
const APP = "https://app.unstructuredalpha.com/desk";

export function proxy(req: NextRequest) {
  const q = req.nextUrl.searchParams;
  if (req.cookies.get("ua_app")?.value !== "1" || q.has("home")) return NextResponse.next();
  const to = new URL(APP);
  q.forEach((v, k) => to.searchParams.set(k, v));
  const res = NextResponse.redirect(to, 307);
  res.headers.set("Cache-Control", "private, no-store");
  return res;
}

export const config = { matcher: "/" };
