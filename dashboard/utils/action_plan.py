# utils/action_plan.py
# Unstructured Alpha — the Action Desk's engine: holdings + YOUR rules -> orders
#
# WHY THIS EXISTS
# ---------------
# Every other page ends at a fact ("this portfolio is exposed to the dollar").
# People told us that is interesting and changes nothing they do. This module
# ends at an order: a ticker, a share count, a deadline, and which of the
# reader's own rules asked for it.
#
# THE LINE WE DO NOT CROSS
#   * The reader sets the rules; the engine does arithmetic on them. It never
#     picks a security, never says a price will rise or fall, and every action
#     names the rule that produced it. (A person choosing limits and a tool
#     applying them is a calculator; choosing for them is advice.)
#   * It only ever proposes REDUCING something already held.
#   * A missing price, date or history drops that check and is reported in
#     `skipped`. Nothing is estimated to fill a gap.
#
# Pure functions: no Streamlit, no database, no network, so each rule is tested
# against cases with a known answer (tests/test_action_plan.py).

from __future__ import annotations

import math
from dataclasses import asdict, dataclass, replace
from datetime import date, timedelta
from typing import Dict, Iterable, List, Mapping, Optional, Sequence

import pandas as pd
from pandas.tseries.holiday import (AbstractHolidayCalendar, GoodFriday, Holiday, USLaborDay, USMartinLutherKingJr,
                                    USMemorialDay, USPresidentsDay, USThanksgivingDay, nearest_workday,
                                    sunday_to_monday)

EVENT_DAYS = 14          # how far ahead an earnings report asks for a decision
REPORTS_USED = 8         # two years of quarterly reports
MIN_REPORTS = 6          # fewer than this and there is no "worst of" worth sizing on
ATR_DAYS = 22            # one trading month
TWIN_CORR = 0.97         # two holdings this alike are one holding
TWIN_MIN_DAYS = 120


@dataclass(frozen=True)
class Rules:
    """The reader's limits. Percentages are of the whole account, cash included."""
    max_position_pct: float = 20.0     # one company
    max_event_loss_pct: float = 1.0    # one earnings report
    exit_atr: float = 0.0              # trailing exit: this many ATRs below the 22-day high; 0 = off.
    # Off unless chosen: it closes whole positions, winners and their tax bills included.
    min_harvest_loss: float = 200.0    # dollars; 0 = off
    taxable: bool = True               # losses only matter in a taxable account
    max_crash_loss: float = 0.0        # dollars the account may lose in a replayed crash; 0 = not set
    crash: str = ""                    # which crash (utils/crash_test.py CRASHES); "" = the worst of them
    crash_mode: str = "fewest"         # "fewest" dollars moved, or "even" across everything
    tax_rate: float = 22.0             # federal rate on other income; utils/tax_swaps.py
    gain_rate: float = 15.0            # rate on gains already taken
    tax_gains: float = 0.0             # gains taken so far in tax_year
    tax_year: int = 0                  # last year's gains don't count against this year's losses

    def clean(self) -> "Rules":
        def cl(v, lo, hi, d):
            try:
                v = float(v)
            except (TypeError, ValueError):
                return d
            return min(hi, max(lo, v)) if math.isfinite(v) else d
        return Rules(cl(self.max_position_pct, 1, 100, 20.0), cl(self.max_event_loss_pct, 0.1, 25, 1.0),
                     cl(self.exit_atr, 0, 10, 0.0),
                     cl(self.min_harvest_loss, 0, 1e7, 200.0), bool(self.taxable),
                     cl(self.max_crash_loss, 0, 1e10, 0.0), str(self.crash or "")[:8],
                     "even" if self.crash_mode == "even" else "fewest", cl(self.tax_rate, 0, 50, 22.0), cl(self.gain_rate, 0, 50, 15.0),
                     cl(self.tax_gains, 0, 1e9, 0.0), int(cl(self.tax_year, 0, 9999, 0)))


PRESETS: Dict[str, Rules] = {
    "Careful": Rules(10.0, 0.5),
    "Balanced": Rules(20.0, 1.0),
    "Active trader": Rules(30.0, 2.0, 3.0),
}


def rules_from_dict(d: Optional[Mapping]) -> Rules:
    known = {k: v for k, v in dict(d or {}).items() if k in Rules.__dataclass_fields__}
    return replace(Rules(), **known).clean()


def rules_to_dict(r: Rules) -> dict:
    return asdict(r.clean())


# ── the trading calendar ────────────────────────────────────────────────────

class _NYSE(AbstractHolidayCalendar):
    rules = [
        # New Year's Day on a Saturday is not moved to the Friday (NYSE Rule 7.2).
        Holiday("New Year", month=1, day=1, observance=sunday_to_monday),
        USMartinLutherKingJr, USPresidentsDay, GoodFriday, USMemorialDay,
        Holiday("Juneteenth", month=6, day=19, start_date="2022-06-19", observance=nearest_workday),
        Holiday("Independence Day", month=7, day=4, observance=nearest_workday),
        USLaborDay, USThanksgivingDay,
        Holiday("Christmas", month=12, day=25, observance=nearest_workday),
    ]


def is_trading_day(d: date) -> bool:
    if d.weekday() >= 5:
        return False
    ts = pd.Timestamp(d)
    return ts not in _NYSE().holidays(ts - pd.Timedelta(days=5), ts + pd.Timedelta(days=5))


def trading_day_before(d: date) -> date:
    d -= timedelta(days=1)
    while not is_trading_day(d):
        d -= timedelta(days=1)
    return d


def last_trading_day_of_year(d: date) -> date:
    return trading_day_before(date(d.year + 1, 1, 1))


# ── measurements ────────────────────────────────────────────────────────────

def earnings_moves(close: Optional[pd.Series], reaction_days: Iterable, n: int = REPORTS_USED) -> Optional[dict]:
    """The stock's own close-to-close moves on its last n earnings days, in percent.

    {"typical": median size, "worst": largest size either way, "n", "moves": [...oldest first]}.
    Size, not direction: the reader is asked how much one report could cost, and a
    past jump up is as good a guide to that as a past drop.
    """
    if close is None or len(close) < 30:
        return None
    r = close.sort_index().pct_change().dropna() * 100
    days = [pd.Timestamp(d) for d in reaction_days]
    got = [float(r.loc[d]) for d in sorted(set(days)) if d in r.index][-n:]
    if len(got) < MIN_REPORTS:
        return None
    sizes = sorted(abs(x) for x in got)
    return {"typical": float(pd.Series(sizes).median()), "worst": sizes[-1], "n": len(got),
            "moves": [round(x, 2) for x in got]}


def atr(ohlc: pd.DataFrame, n: int = ATR_DAYS) -> Optional[float]:
    """Average true range over n sessions, in dollars."""
    if ohlc is None or len(ohlc) < n + 1:
        return None
    h, l, prev = ohlc["High"], ohlc["Low"], ohlc["Close"].shift(1)
    tr = pd.concat([h - l, (h - prev).abs(), (l - prev).abs()], axis=1).max(axis=1)
    v = float(tr.iloc[-n:].mean())
    return v if math.isfinite(v) and v > 0 else None


def exit_line(ohlc: Optional[pd.DataFrame], k: float) -> Optional[float]:
    """Highest high of the last 22 sessions less k average true ranges."""
    if ohlc is None or k <= 0:
        return None
    a = atr(ohlc)
    if a is None:
        return None
    v = float(ohlc["High"].iloc[-ATR_DAYS:].max()) - k * a
    return round(v, 2) if v > 0 else None


def twins(closes: Mapping[str, pd.Series], tickers: Sequence[str]) -> List[tuple]:
    """[(a, b, correlation)] for pairs whose daily returns are nearly one series."""
    frame = pd.DataFrame({t: closes[t].pct_change() for t in tickers if closes.get(t) is not None}).iloc[-252:]
    out = []
    cols = list(frame.columns)
    # One matrix first: a hundred holdings are 4,950 pairs, and nearly all are nowhere close.
    near = frame.corr(min_periods=TWIN_MIN_DAYS).to_numpy() >= TWIN_CORR - 1e-6 if cols else None
    for i, a in enumerate(cols):
        for j in range(i + 1, len(cols)):
            if not near[i, j]:
                continue
            b = cols[j]
            pair = frame[[a, b]].dropna()
            if len(pair) < TWIN_MIN_DAYS or not (pair.std() > 0).all():
                continue
            c = float(pair[a].corr(pair[b]))
            if c >= TWIN_CORR:
                out.append((a, b, c))
    return sorted(out, key=lambda x: -x[2])


# ── shares ──────────────────────────────────────────────────────────────────

def _is_whole(x: float) -> bool:
    return abs(x - round(x)) < 1e-6


def shares_to_shed(held: float, price: float, excess: float) -> float:
    """Shares to sell to shed `excess` dollars: never fewer, never more than held.

    Whole shares for a whole-share position; to 3 decimals for a fractional one
    (the account already trades fractions there).
    """
    if excess <= 0 or price <= 0 or held <= 0:
        return 0.0
    need = excess / price
    need = math.ceil(need - 1e-9) if _is_whole(held) else math.ceil(need * 1000 - 1e-6) / 1000
    return float(min(held, need))


# ── the plan ────────────────────────────────────────────────────────────────

def _positions(rows: Iterable[Mapping]) -> tuple:
    """(priced holdings, holdings of unknown size, holdings with a size but no price as {ticker: dollars})"""
    out, bad, sized = [], [], {}
    for r in rows or []:
        t = str(r.get("ticker") or "").upper().strip()
        if not t:
            continue
        try:
            sh, px = float(r.get("shares") or 0), float(r.get("price") or 0)
        except (TypeError, ValueError):
            sh = px = 0.0
        if not (math.isfinite(sh) and math.isfinite(px) and sh > 0 and px > 0):
            known = r.get("known_value")
            if known and math.isfinite(float(known)) and known > 0:
                sized[t] = float(known)
            elif r.get("shares") is None or sh != 0:        # an explicit 0 shares is not a holding
                bad.append(t)
            continue
        c = r.get("cost_basis")
        try:
            c = float(c) if c not in (None, "") else None
        except (TypeError, ValueError):
            c = None
        out.append({"ticker": t, "shares": sh, "price": px, "value": sh * px, "name": str(r.get("name") or ""),
                    "cost_basis": c if c and c > 0 else None, "is_fund": bool(r.get("is_fund"))})
    return out, bad, sized


def build_plan(positions: Iterable[Mapping], rules: Rules, today: date, *, cash: float = 0.0,
               ohlc: Optional[Mapping[str, pd.DataFrame]] = None,
               earnings: Optional[Mapping[str, dict]] = None,
               moves: Optional[Mapping[str, dict]] = None) -> dict:
    """{"actions", "orders", "positions", "total", "cash", "clear", "skipped", "partial"}.

    partial names holdings whose size isn't known (no price today). The account's total is then
    unknown too, so every rule that is a share of the account waits: measured against the priced
    part alone, $1,000 of a $10,000 account reads as 100% of it. Weights are None for the same reason.

    positions: {ticker, shares, price, cost_basis (per share), name, is_fund}
    earnings:  {ticker: {"date", "confirmed"}}; moves: earnings_moves() per ticker.
    """
    rules = rules.clean()
    ohlc, earnings, moves = ohlc or {}, earnings or {}, moves or {}
    pos, partial, sized = _positions(positions)
    cash = max(0.0, float(cash or 0))
    total = sum(p["value"] for p in pos) + sum(sized.values()) + cash
    skipped = [{"ticker": t, "why": "no recent price or share count"} for t in (*partial, *sized)]
    clear: List[str] = []
    actions: List[dict] = []
    if total <= 0 or not pos:
        return {"actions": [], "orders": [], "positions": [], "total": 0.0, "cash": cash, "clear": [], "skipped": skipped, "partial": partial}

    cap = rules.max_position_pct / 100 * total
    event_cap = rules.max_event_loss_pct / 100 * total
    limit_note = f"{rules.max_event_loss_pct:g}% of the account"

    for p in pos:
        p["weight"] = None if partial else 100 * p["value"] / total
        p["exit_line"] = exit_line(ohlc.get(p["ticker"]), rules.exit_atr) if not p["is_fund"] else None
        e = earnings.get(p["ticker"])
        p["earnings"] = e if e and e.get("date") else None

    # 1. One company over the size limit. Funds are exempt: a broad fund at 60%
    #    is not the risk this rule is about.
    over = [p for p in pos if not p["is_fund"] and p["value"] > cap * 1.0005 and not partial]
    for p in over:
        n = shares_to_shed(p["shares"], p["price"], p["value"] - cap)
        actions.append(_action("size", p, n, at_stake=p["value"] - cap, rule=f"No company over {rules.max_position_pct:g}%",
                               title=f"{p['ticker']} is {p['weight']:.0f}% of your account",
                               why=f"Your limit for one company is {rules.max_position_pct:g}%. "
                                   f"It is ${p['value'] - cap:,.0f} over.",
                               after=f"{100 * (p['value'] - n * p['price']) / total:.1f}% of the account"))
    singles = [p for p in pos if not p["is_fund"]]
    if singles and not over and not partial:
        clear.append(f"No company is over your {rules.max_position_pct:g}% limit")

    # 2. An earnings report whose bad case costs more than the reader allows.
    soon = [p for p in singles if p["earnings"] and not partial
            and today.isoformat() <= p["earnings"]["date"] <= (today + timedelta(days=EVENT_DAYS)).isoformat()]
    fine = []
    for p in soon:
        m = moves.get(p["ticker"])
        d = date.fromisoformat(p["earnings"]["date"])
        if not m:
            skipped.append({"ticker": p["ticker"], "why": f"reports {_nice(d)}, but too few past reports are on record to size it"})
            continue
        loss = p["value"] * m["worst"] / 100
        p["event_loss"] = loss
        if loss <= event_cap:
            fine.append(p["ticker"])
            continue
        n = shares_to_shed(p["shares"], p["price"], p["value"] - event_cap / (m["worst"] / 100))
        by = trading_day_before(d)
        actions.append(_action(
            "earnings", p, n, at_stake=loss - event_cap, rule=f"One report can cost {limit_note}",
            title=f"{p['ticker']} reports {_nice(d)}",
            why=f"The biggest of its last {m['n']} earnings-day moves was {m['worst']:.1f}% (typical {m['typical']:.1f}%). "
                f"A drop that size costs you ${loss:,.0f}; your limit is ${event_cap:,.0f}.",
            after=f"that move would cost ${(p['shares'] - n) * p['price'] * m['worst'] / 100:,.0f}",
            by=max(by, today).isoformat(),
            note="" if p["earnings"].get("confirmed") else "The date is Yahoo Finance's estimate; the company has not confirmed it."))
    if fine:
        clear.append(f"{_join(fine)} {'reports' if len(fine) == 1 else 'report'} soon, inside your {limit_note} limit")

    # 3. Closed below the trailing exit line.
    checked = [p for p in singles if p["exit_line"]]
    below = [p for p in checked if p["price"] < p["exit_line"]]
    for p in below:
        actions.append(_action(
            "exit", p, p["shares"], at_stake=(p["exit_line"] - p["price"]) * p["shares"], rule=f"Exit {rules.exit_atr:g} ATRs below the 22-day high",
            title=f"{p['ticker']} closed below your exit line",
            why=f"Your trailing exit is ${p['exit_line']:,.2f}. It last closed at ${p['price']:,.2f}.",
            after="position closed",
            note="An exit line caps how far a loss runs. It does not improve returns, and prices often recover after one is hit."))
    if checked and not below:
        clear.append("Every stock is above its exit line")

    # 4. Two holdings that are one holding.
    by_t = {p["ticker"]: p for p in pos}
    closes = {t: f["Close"] for t, f in ohlc.items() if f is not None and len(f) and t in by_t}
    used = set()
    for a, b, c in twins(closes, [p["ticker"] for p in pos]):
        if a in used or b in used:
            continue
        used |= {a, b}
        small, big = sorted((by_t[a], by_t[b]), key=lambda p: p["value"])
        actions.append(_action(
            "twin", small, small["shares"], at_stake=0.0, rule="One bet, one holding",
            title=f"{small['ticker']} and {big['ticker']} are the same bet",
            why=f"Their daily moves were {math.floor(100 * c)}% correlated over the past year. Holding both adds a line, not diversification.",
            after=f"hold {big['ticker']} alone", optional=True,
            note="Check the tax on selling before merging them."))

    # 5. Losses worth realising in a taxable account.
    if rules.taxable and rules.min_harvest_loss > 0:
        eoy = last_trading_day_of_year(today)
        for p in pos:
            if p["cost_basis"] is None:
                continue
            loss = (p["cost_basis"] - p["price"]) * p["shares"]
            if loss < rules.min_harvest_loss:
                continue
            actions.append(_action(
                "tax", p, p["shares"], at_stake=0.0, rule=f"Harvest losses over ${rules.min_harvest_loss:,.0f}",
                title=f"{p['ticker']} has a ${loss:,.0f} loss you can use",
                why=f"You paid ${p['cost_basis']:,.2f}; it is ${p['price']:,.2f}. Realised by {_nice(eoy)}, "
                    f"the loss counts against {today.year} gains.",
                after=f"${loss:,.0f} of losses realised", by=eoy.isoformat(), optional=True,
                note=f"Wash-sale rule: buying it back (or having bought more) within 30 days either side disallows the loss. "
                     f"Sold today, that runs to {_nice(today + timedelta(days=30))}. The Taxes page has a fund to hold until then."))

    actions.sort(key=lambda a: (a["optional"], -(a["at_stake"]), a["by"] or "9999", a["ticker"]))
    return {"actions": actions, "orders": to_orders(actions, pos), "positions": sorted(pos, key=lambda p: -p["value"]),
            "total": total, "cash": cash, "clear": clear, "skipped": skipped, "partial": partial}


def _action(kind: str, p: dict, shares: float, *, at_stake: float, rule: str, title: str, why: str, after: str,
            by: Optional[str] = None, note: str = "", optional: bool = False) -> dict:
    gain = (p["price"] - p["cost_basis"]) * shares if p["cost_basis"] else None
    # The key changes when the decision does (a new report date), not when the
    # price wiggles, so an alert is sent once per decision.
    key = f"{kind}:{p['ticker']}" + (f":{p['earnings']['date']}" if kind == "earnings" else "")
    return {"key": key, "kind": kind, "ticker": p["ticker"], "name": p["name"], "side": "SELL", "shares": shares,
            "held": p["shares"], "price": p["price"], "dollars": shares * p["price"], "at_stake": float(at_stake),
            "rule": rule, "title": title, "why": why, "after": after, "by": by, "note": note, "optional": optional,
            "realised": gain}


def one_per_stock(actions: Iterable[Mapping]) -> List[dict]:
    """Two rules on one stock are one decision: the larger sale, with the other
    rules it also satisfies under "also". Two cards telling someone to sell 30 and
    to sell 82 of the same stock would be an instruction nobody can follow.
    An optional action is folded in only when the larger sale already covers it."""
    out: List[dict] = []
    for t in dict.fromkeys(a["ticker"] for a in actions):
        mine = [a for a in actions if a["ticker"] == t]
        must = [a for a in mine if not a["optional"]] or mine
        lead = max(must, key=lambda a: a["shares"])
        rest = [a for a in mine if a is not lead]
        covered = [a for a in rest if a["shares"] <= lead["shares"]]
        out.append({**lead, "by": min([a["by"] for a in [lead, *covered] if a["by"]], default=None),
                    "also": covered, "keys": [a["key"] for a in [lead, *covered]]})
        out += [{**a, "also": [], "keys": [a["key"]]} for a in rest if a not in covered]
    return sorted(out, key=lambda a: a["optional"])


def to_orders(actions: Iterable[Mapping], positions: Iterable[Mapping] = ()) -> List[dict]:
    """One order per ticker: when two rules ask to trim the same stock, the larger
    trim satisfies both. Optional actions (merging, tax) are left to the reader."""
    out: Dict[str, dict] = {}
    for a in actions:
        if a["optional"] or a["shares"] <= 0:
            continue
        o = out.get(a["ticker"])
        if o is None:
            out[a["ticker"]] = {k: a[k] for k in ("ticker", "name", "side", "shares", "held", "price", "dollars", "by", "realised")}
            out[a["ticker"]]["rules"] = [a["rule"]]
            continue
        o["rules"].append(a["rule"])
        o["by"] = min([d for d in (o["by"], a["by"]) if d], default=None)
        if a["shares"] > o["shares"]:
            o.update(shares=a["shares"], dollars=a["dollars"], realised=a["realised"])
    return list(out.values())


# ── words and files ─────────────────────────────────────────────────────────

def _nice(d: date) -> str:
    return f"{d:%a} {d:%b} {d.day}"


def _join(parts: Sequence[str]) -> str:
    return parts[0] if len(parts) == 1 else ", ".join(parts[:-1]) + " and " + parts[-1]


def fmt_shares(n: float) -> str:
    return f"{n:,.0f}" if _is_whole(n) else f"{n:,.3f}".rstrip("0").rstrip(".")


def orders_csv(orders: Iterable[Mapping]) -> str:
    import csv
    import io
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["Side", "Shares", "Ticker", "Last close", "Approx. value", "Do by", "Your rule"])
    for o in orders:
        w.writerow([o["side"], fmt_shares(o["shares"]).replace(",", ""), o["ticker"], f"{o['price']:.2f}",
                    f"{o['dollars']:.2f}", o["by"] or "", "; ".join(o["rules"])])
    return buf.getvalue()
