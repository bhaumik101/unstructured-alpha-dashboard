# utils/exposure.py
# Unstructured Alpha — portfolio exposure to economic forces
#
# WHAT THIS MEASURES
# ------------------
# How a portfolio's weekly returns have moved alongside weekly changes in five
# economic forces — interest rates, inflation expectations, the U.S. dollar,
# oil, and credit spreads — after accounting for the overall stock market.
# Economic growth is measured separately, on monthly data, and is always
# labelled limited evidence.
#
# WHAT IT DOES NOT MEASURE
# ------------------------
# The future. Every number here is a historical sensitivity: "when rates rose,
# this portfolio has typically moved X%". Relationships change, and this module
# never phrases a result as what will happen. docs/NOWCAST_RESULTS.md records
# why: every predictive configuration tested on this data failed.
#
# DESIGN CHOICES, EACH MADE BEFORE LOOKING AT ANY PORTFOLIO RESULT
# ----------------------------------------------------------------
# * Weekly, not daily, returns. FRED rates and oil settle at different times of
#   day than equity closes; a weekly Friday-to-Friday change removes most of
#   that asynchronous noise.
# * Three years (156 weeks), minimum two (104). Long enough to hold a cycle of
#   rate moves, short enough to describe the portfolio as it behaves now.
# * The stock market (SPY) is always in the regression. Without it, "rate
#   exposure" is mostly general market exposure in disguise, because rates and
#   stocks move together in many weeks.
# * Newey-West standard errors (4 lags), because weekly returns are not quite
#   independent and ordinary errors would overstate certainty.
# * Evidence labels are Bonferroni-corrected across the five factors. "Clear"
#   needs |t| >= 2.576 (a 1% two-sided test, i.e. 5% shared across five), so
#   testing five things at once does not multiply the chance of a finding.
#   That 1% is nominal: Newey-West over 156 weeks runs slightly narrow, and
#   the measured false-Clear rate is ~1.6% per reading. The methodology page
#   quotes the measured figure; tests/test_extra_forces.py re-runs the
#   simulation that backs it.
# * The Baa corporate spread (BAA10Y), not the high-yield OAS: FRED licenses
#   only ~3 years of the ICE high-yield series, which cannot fill a 3-year
#   window reliably. BAA10Y has decades of daily history.
# * A failed data series is EXCLUDED and named, never filled in.
# * MORE FORCES (EXTRA_FACTORS) are a second layer, not part of the core model.
#   Each is fitted on its own: returns ~ market + the five core forces + that
#   one force, on the same weeks. So an extra reading means "beyond what the
#   market and the core five already explain", the core readings are exactly
#   what they were before any extra existed, and stored history stays
#   comparable. The extras' Bonferroni bar is shared across every force tested,
#   core and extra: an extra always needs more than a core force to be called
#   Clear, and adding forces makes each one harder, never easier.
#
# The engine is pure: data arrives through injected fetchers, so every claim
# in it is tested on synthetic data where the true exposure is known.

from __future__ import annotations

import io
import math
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Callable, Dict, Iterable, List, Mapping, Optional

import numpy as np
import pandas as pd


@dataclass(frozen=True)
class Factor:
    """One economic force, with the size of move used to express exposure."""
    key: str
    label: str
    series_id: str
    transform: str        # "diff" = change in percentage points; "pct" = percent change
    shock: float          # the move a reading is expressed per, in `transform` units
    shock_phrase: str     # plain English for that move
    why: str              # why an investor would care, one sentence
    group: str = "core"   # "core", or the EXTRA_GROUPS key it is listed under
    source: str = "fred"  # "fred": series_id is a FRED series; "price": a ticker's price;
                          # "spread": "A/B", A's weekly return minus B's, in points


FACTORS: tuple[Factor, ...] = (
    Factor("rates", "Interest rates", "DGS10", "diff", 0.25,
           "the 10-year Treasury yield rose 0.25 percentage points",
           "Rising rates lower the value of bonds and of companies valued on distant profits."),
    Factor("inflation", "Inflation expectations", "T10YIE", "diff", 0.25,
           "10-year inflation expectations rose 0.25 percentage points",
           "Inflation erodes fixed payments and changes which businesses keep their margins."),
    Factor("dollar", "U.S. dollar", "DTWEXBGS", "pct", 2.0,
           "the trade-weighted U.S. dollar rose 2%",
           "A stronger dollar shrinks the value of overseas revenue and foreign assets."),
    Factor("oil", "Oil and energy", "DCOILWTICO", "pct", 10.0,
           "the price of oil rose 10%",
           "Oil is a revenue source for producers and a cost for nearly everyone else."),
    Factor("credit", "Credit spreads", "BAA10Y", "diff", 0.25,
           "corporate credit spreads widened 0.25 percentage points",
           "Wider spreads mean lenders demand more to fund companies, often during stress."),
)

GROWTH_FACTOR = Factor(
    "growth", "Economic growth", "INDPRO", "pct", 1.0,
    "U.S. industrial production grew 1%",
    "Growth drives company earnings, but it is only published monthly, so evidence is thin.",
)

# A second measure of inflation expectations, used only to cross-check the
# headline inflation reading. The headline uses the market's 10-year breakeven
# (T10YIE): what bond prices imply, which also moves with Treasury-inflation-
# bond liquidity. The Cleveland Fed's model (EXPINF10YR) blends Treasury
# yields, inflation data, swaps and surveys, and is published monthly. A
# reading that holds on both is about inflation, not about one market's
# plumbing. Only direction and strength of evidence are compared: the two
# move on different scales.
INFLATION_MODEL = Factor(
    "inflation_model", "Inflation expectations (Cleveland Fed model)", "EXPINF10YR", "diff", 0.10,
    "the Cleveland Fed's model of 10-year inflation expectations rose 0.1 percentage points",
    "A model-based measure of inflation expectations that, unlike the breakeven rate, does not "
    "move with bond-market liquidity.",
)
# The 10-year yield, split by the NY Fed's ACM model (utils/acm.py) into the
# expected path of short-term rates and the term premium; the two add up to
# the yield. Measured the headline's way (weekly, market and the other four
# core forces held fixed), with interest rates replaced by its two parts.
RATES_EXPECTED = Factor(
    "rates_expected", "Expected path of short-term rates", "ACMRNY10", "diff", 0.25,
    "the expected path of short-term rates rose 0.25 percentage points",
    "Where markets think the Fed's rate is heading over the next ten years: it moves with "
    "views of Fed policy.", group="rates_split", source="acm")
TERM_PREMIUM = Factor(
    "term_premium", "Term premium", "ACMTP10", "diff", 0.25,
    "the term premium rose 0.25 percentage points",
    "The extra yield investors demand to hold a ten-year bond instead of rolling short ones: "
    "it moves with uncertainty and the supply of bonds.", group="rates_split", source="acm")

# The independent check of the market adjustment (utils/famafrench.py): the
# academic size and value factors, used as regressors beside Mkt-RF.
FF_SMB = Factor("ff_smb", "Size (Fama-French SMB)", "SMB", "diff", 1.0,
                "small companies beat big ones by 1 percentage point (SMB)", "", group="ff", source="ff")
FF_HML = Factor("ff_hml", "Value (Fama-French HML)", "HML", "diff", 1.0,
                "value beat growth by 1 percentage point (HML)", "", group="ff", source="ff")
FF_MIN_WEEKS = 78
BETA_AGREE = 0.05          # betas within 0.05, or 5% of the beta if larger, agree
BETA_AGREE_REL = 0.05

CROSS_WINDOW_MONTHS = 60
CROSS_MIN_MONTHS = 36

# ── more forces: a second layer, measured beyond the core five ──────────────
# Groups are added one at a time, each after its own review. Order is display
# order. A new force must say in `why` what it measures beyond the core: most
# of these move with a core force, and the reading is only the part that
# doesn't.
EXTRA_GROUPS: Dict[str, str] = {
    "markets": "Markets and rates",
    "commodities": "Commodities and crypto",
    "styles": "Investing styles",
    "global": "Global",
}

EXTRA_FACTORS: tuple[Factor, ...] = (
    Factor("short_rates", "Short-term rates", "DGS2", "diff", 0.25,
           "the 2-year Treasury yield rose 0.25 percentage points",
           "The 2-year yield tracks where the Federal Reserve is expected to set rates. "
           "Measured with the 10-year yield held fixed, it is the front of the yield curve "
           "moving on its own.", group="markets"),
    Factor("volatility", "Market volatility", "VIXCLS", "diff", 5.0,
           "market volatility (the VIX) rose 5 points",
           "The VIX measures how much the stock market is expected to swing. Measured beyond "
           "the market's own move, it is how a holding behaves when fear rises.",
           group="markets"),
    Factor("mortgage", "Mortgage rates", "MORTGAGE30US", "diff", 0.25,
           "the 30-year mortgage rate rose 0.25 percentage points",
           "Mortgage rates set the cost of buying a home. Measured with the 10-year yield "
           "held fixed, it is the extra that lenders charge homebuyers moving on its own.",
           group="markets"),
    # FRED stopped publishing the LBMA gold price in 2022 and has no daily
    # copper price, so these two are the prices of the funds that hold them:
    # GLD holds bullion; CPER holds copper futures and rolls them itself, so
    # there are no roll jumps in its price.
    Factor("gold", "Gold", "GLD", "pct", 5.0,
           "the price of gold rose 5%",
           "Gold is held as a store of value when money or markets look shaky. Measured "
           "beyond the dollar, rates and inflation expectations, which move it most.",
           group="commodities", source="price"),
    Factor("copper", "Copper", "CPER", "pct", 5.0,
           "the price of copper rose 5%",
           "Copper goes into buildings, power grids and factories, so its price is read as a "
           "gauge of industrial demand. Measured beyond oil and the dollar.",
           group="commodities", source="price"),
    # Natural gas is the price of UNG, the fund that holds front-month futures,
    # not FRED's daily Henry Hub spot (DHHNGSP). Spot spikes in cold snaps --
    # $1.21 to $30.72 in the window, +904% in one January 2026 week, +380% in
    # January 2024 -- dominated every regression: weekly changes had an 80%
    # standard deviation against a 7% median move, so each stock's slope came
    # out about a fiftieth of its size while looking significant (a gas
    # producer read +0.1% per 10% gas move). Found Nov 2026; same remedy as
    # gold and copper above.
    Factor("natgas", "Natural gas", "UNG", "pct", 10.0,
           "the price of natural gas futures rose 10%",
           "Natural gas heats homes, generates power and feeds chemical plants. Measured "
           "with oil held fixed, it is gas moving on its own, from the futures price "
           "(the daily spot price swings too wildly in cold snaps to measure against).",
           group="commodities", source="price"),
    Factor("bitcoin", "Bitcoin", "CBBTCUSD", "pct", 10.0,
           "the price of bitcoin rose 10%",
           "Bitcoin is a speculative asset that some companies hold or build on. Measured "
           "beyond the stock market, it is how a holding moves with crypto sentiment.",
           group="commodities"),
    # Styles are the weekly return of one fund minus another's, so each is a
    # long-short portfolio anyone can check. Fund prices are current to the
    # day; the academic Fama-French factors are published a month or two late,
    # which would end these readings weeks before every other one.
    Factor("size", "Small vs large companies", "IWM/IWB", "spread", 1.0,
           "small companies beat large ones by 1 percentage point",
           "Small companies depend more on bank credit and the domestic economy. Russell "
           "2000 fund minus Russell 1000 fund, measured beyond the market and the core five.",
           group="styles", source="spread"),
    Factor("value", "Value vs growth", "IWD/IWF", "spread", 1.0,
           "value stocks beat growth stocks by 1 percentage point",
           "Value stocks are cheap on current profits; growth stocks are priced on profits "
           "further out. Measured with rates and oil held fixed, which drive much of the gap.",
           group="styles", source="spread"),
    Factor("momentum", "Momentum", "MTUM/SPY", "spread", 1.0,
           "recent winners beat the stock market by 1 percentage point",
           "Momentum is the tendency of stocks that rose over the past year to keep "
           "rising, until it reverses sharply. MSCI momentum fund minus the S&P 500 fund.",
           group="styles", source="spread"),
    # The core already has the broad trade-weighted dollar, so these two are
    # each currency's own move beyond it.
    Factor("euro", "Euro", "DEXUSEU", "pct", 2.0,
           "the euro rose 2% against the U.S. dollar",
           "Europe is the largest foreign market for many U.S. companies. Measured beyond "
           "the broad dollar, it is the euro moving on its own.",
           group="global"),
    Factor("yen", "Japanese yen", "DEXJPUS", "pct", -2.0,
           "the yen rose 2% against the U.S. dollar",
           "The yen tends to rise when investors seek safety and when cheap yen borrowing "
           "unwinds. Measured beyond the broad dollar.",
           group="global"),
    Factor("emerging", "Emerging markets", "EEM/SPY", "spread", 1.0,
           "emerging-market stocks beat the S&P 500 by 1 percentage point",
           "Emerging economies buy commodities and machinery and borrow in dollars. MSCI "
           "Emerging Markets fund minus the S&P 500 fund.",
           group="global", source="spread"),
    Factor("china", "China", "FXI/EEM", "spread", 1.0,
           "Chinese stocks beat other emerging markets by 1 percentage point",
           "China is both a supplier and a customer for many U.S. companies. Large Chinese "
           "companies minus the emerging-markets fund, so it is China beyond emerging "
           "markets as a whole.",
           group="global", source="spread"),
)


def _spread_legs(f: Factor) -> tuple:
    return tuple(f.series_id.split("/")) if f.source == "spread" else ()


# Price-sourced extras are fetched with the holdings, in the same batch.
EXTRA_PRICE_TICKERS = tuple(dict.fromkeys(
    t for f in EXTRA_FACTORS
    for t in ((f.series_id,) if f.source == "price" else _spread_legs(f))))

MARKET_TICKER = "SPY"

WINDOW_WEEKS = 156
MIN_WEEKS = 104
RECENT_WEEKS = 52          # "what changed": the latest year...
MIN_RECENT_WEEKS = 40
EARLIER_WEEKS = 104        # ...against the two years before it (no overlap)
RECENT_MOVE_WEEKS = 4      # "what happened lately": the last four weeks
# "How it has moved": the sensitivity re-measured over a rolling year, stepped
# monthly. A year is short enough to show drift and long enough that a single
# point is not mostly noise; each point still carries its own 90% range, and
# the evidence bar is the same Bonferroni one the headline reading uses.
ROLLING_WEEKS = 52
ROLLING_STEP = 4
MIN_ROLLING_WEEKS = 40
# How far back that rolling line reaches. The headline reading stays on three
# years; the rolling line alone draws on up to ten, so it spans the regimes an
# adviser asks about (2020, the 2022 rate shock) instead of only the last two
# years. It starts where every holding has prices -- earlier weeks are left
# out, never filled in.
HISTORY_WEEKS = 520
NEWEY_WEST_LAGS = 4
GROWTH_WINDOW_MONTHS = 36
GROWTH_MIN_MONTHS = 24
# Raised from 25 on 2026-09-24: see utils/guards.MAX_EXPOSURE_HOLDINGS for the
# timing that justifies it. Env-overridable, so a smaller box can lower it
# without a deploy.
from utils.guards import MAX_EXPOSURE_HOLDINGS as MAX_HOLDINGS  # noqa: E402
VIF_WARN = 5.0

# Written out rather than computed, so a page that only renders a report does
# not import scipy (~390ms per process) for two numbers that never change.
# tests/test_exposure.py asserts they still equal scipy's values exactly.
Z90 = 1.644853626951472          # normal 95th percentile: the 90% range
CLEAR_T = 2.5758293035489004  # 5% shared across the five factors (Bonferroni)


def _bonferroni_t(n_tests: int, alpha: float = 0.05) -> float:
    """Two-sided |t| bar with alpha shared across n_tests. Stdlib, not scipy."""
    from statistics import NormalDist
    return NormalDist().inv_cdf(1.0 - alpha / (2.0 * max(1, n_tests)))


# The extras' bar: set for 5% shared across EVERY force tested, core and
# extra (nominal, like CLEAR_T: the measured false-Clear rate runs above the
# one it is set for; tests/test_extra_forces.py re-runs that simulation). So an
# extra always needs more than a core force to be called Clear, and the bar
# tightens as groups are added -- more forces tested must not mean more
# findings by chance. The core keeps its own five-force bar (CLEAR_T), so its
# readings and stored history are unchanged.
EXTRA_CLEAR_T = _bonferroni_t(len(FACTORS) + len(EXTRA_FACTORS))
CORE_CONTROL = "the stock market and the five core forces"

EVIDENCE_LABELS = {
    "clear": "Clear",
    "tentative": "Tentative",
    "indistinct": "Not distinguishable from zero",
    "not_enough_data": "Not enough data",
}

EVIDENCE_EXPLAINED = {
    "clear": "Strong enough to hold up even after allowing for testing five factors at once.",
    "tentative": "Suggestive, but could plausibly be noise. Worth watching, not relying on.",
    "indistinct": "The measured relationship is within the range of random noise.",
    "not_enough_data": "Not enough price history to measure this reliably.",
}

SAMPLE_PORTFOLIOS: Dict[str, List[dict]] = {
    "Balanced ETF portfolio": [
        {"ticker": "VTI", "weight_pct": 40}, {"ticker": "VXUS", "weight_pct": 20},
        {"ticker": "BND", "weight_pct": 30}, {"ticker": "TIP", "weight_pct": 5},
        {"ticker": "GLD", "weight_pct": 5},
    ],
    "Retirement income": [
        {"ticker": "SCHD", "weight_pct": 25}, {"ticker": "VIG", "weight_pct": 15},
        {"ticker": "BND", "weight_pct": 25}, {"ticker": "TLT", "weight_pct": 10},
        {"ticker": "XLU", "weight_pct": 15}, {"ticker": "VNQ", "weight_pct": 10},
    ],
    "Concentrated growth stocks": [
        {"ticker": "NVDA", "weight_pct": 20}, {"ticker": "MSFT", "weight_pct": 20},
        {"ticker": "AMZN", "weight_pct": 15}, {"ticker": "GOOGL", "weight_pct": 15},
        {"ticker": "META", "weight_pct": 15}, {"ticker": "TSLA", "weight_pct": 15},
    ],
}

# Reference mixes for a side-by-side. The S&P 500 itself is not one: every
# reading is measured beyond the market, so its own readings are zero by
# construction and comparing against it says nothing the report doesn't.
# Mixes with bonds do carry rate and credit exposure, which is the point.
BENCHMARK_PORTFOLIOS: Dict[str, List[dict]] = {
    "60/40: U.S. stocks and bonds": [
        {"ticker": "VTI", "weight_pct": 60}, {"ticker": "BND", "weight_pct": 40},
    ],
    "40/60: U.S. stocks and bonds": [
        {"ticker": "VTI", "weight_pct": 40}, {"ticker": "BND", "weight_pct": 60},
    ],
    "60/40: world stocks, U.S. bonds": [
        {"ticker": "VT", "weight_pct": 60}, {"ticker": "BND", "weight_pct": 40},
    ],
}
DEFAULT_BENCHMARK = "60/40: U.S. stocks and bonds"


# ── transforms ──────────────────────────────────────────────────────────────

def _clean(series: Optional[pd.Series]) -> pd.Series:
    if series is None or len(series) == 0:
        # Keep a DatetimeIndex even when empty, so date filters stay valid.
        return pd.Series(dtype=float, index=pd.DatetimeIndex([]))
    s = pd.to_numeric(pd.Series(series), errors="coerce")
    idx = pd.DatetimeIndex(pd.to_datetime(s.index))
    if idx.tz is not None:
        idx = idx.tz_convert(None)
    s.index = idx
    return s[np.isfinite(s)].sort_index()


def _resample_last(s: pd.Series, rule: str) -> pd.Series:
    if s.empty:
        return s
    try:
        return s.resample(rule).last().dropna()
    except ValueError:  # pandas < 2.2 spells month-end "M"
        return s.resample("M" if rule == "ME" else rule).last().dropna()


def _pct(s: pd.Series) -> pd.Series:
    s = s[s > 0]
    out = s.pct_change() * 100.0
    return out.replace([np.inf, -np.inf], np.nan).dropna()


# A force whose weekly changes are dominated by a few freak weeks cannot be
# measured by least squares: the spikes set every slope. Ratio of the plain
# standard deviation to a robust one (1.4826 x median absolute deviation):
# about 1 for well-behaved series. Measured Nov 2026 over three years: every
# FRED series the engine uses scored 0.90-1.84 (the VIX highest); Henry Hub
# spot gas scored 7.18, with one week 81 robust deviations out. Above
# SPIKE_RATIO the force is excluded and named, never shown distorted.
SPIKE_RATIO = 3.0


def spike_dominated(changes: pd.Series) -> bool:
    x = changes.dropna().to_numpy(dtype=float)
    if len(x) < 8:
        return False
    med = np.median(x)
    mad = np.median(np.abs(x - med))
    if mad <= 0:
        return False
    return float(np.std(x)) / (1.4826 * mad) > SPIKE_RATIO


def to_weekly_returns(prices: Optional[pd.Series]) -> pd.Series:
    """Friday-to-Friday percent returns from a daily price series."""
    return _pct(_resample_last(_clean(prices), "W-FRI"))


def to_monthly_returns(prices: Optional[pd.Series]) -> pd.Series:
    return _pct(_resample_last(_clean(prices), "ME"))


def to_changes(levels: Optional[pd.Series], transform: str, rule: str = "W-FRI") -> pd.Series:
    """Weekly (or monthly) change in an economic series.

    Percent transforms drop non-positive levels first: WTI settled at -$37 on
    2020-04-20, and a percent change through a negative price is meaningless,
    not a large number.
    """
    s = _resample_last(_clean(levels), rule)
    if transform == "pct":
        return _pct(s)
    return s.diff().dropna()


# ── the regression ──────────────────────────────────────────────────────────

def _ols_newey_west(y: np.ndarray, X: np.ndarray, lags: int = NEWEY_WEST_LAGS):
    beta, cov, r2 = ols_newey_west_cov(y, X, lags)
    return beta, np.sqrt(np.clip(np.diag(cov), 0.0, None)), r2


def ols_newey_west_cov(y: np.ndarray, X: np.ndarray, lags: int = NEWEY_WEST_LAGS):
    """OLS with the full Newey-West covariance of the coefficients.

    The covariance, not just the standard errors, is what a scenario moving
    several forces at once needs: correlated estimates (rates and the 2-year,
    say) must not be treated as independent when their effects are added.
    """
    n, k = X.shape
    if n <= k:
        raise ValueError("more regressors than observations")
    xtx_inv = np.linalg.pinv(X.T @ X)
    beta = xtx_inv @ (X.T @ y)
    resid = y - X @ beta
    u = X * resid[:, None]
    s = u.T @ u
    for lag in range(1, min(lags, n - 1) + 1):
        w = 1.0 - lag / (lags + 1.0)
        g = u[lag:].T @ u[:-lag]
        s += w * (g + g.T)
    cov = xtx_inv @ s @ xtx_inv * (n / (n - k))
    ss_tot = float(((y - y.mean()) ** 2).sum())
    r2 = 1.0 - float(resid @ resid) / ss_tot if ss_tot > 0 else float("nan")
    return beta, cov, r2


def _vifs(values: np.ndarray) -> np.ndarray:
    """Variance inflation factor per column: how much of it the others explain."""
    if values.shape[1] < 2:
        return np.ones(values.shape[1])
    corr = np.corrcoef(values, rowvar=False)
    corr = np.nan_to_num(corr, nan=0.0)
    return np.clip(np.diag(np.linalg.pinv(corr)), 1.0, None)


def evidence_for(t: float, n_obs: int, min_obs: int = MIN_WEEKS,
                 clear_t: float = CLEAR_T) -> str:
    if n_obs < min_obs or t is None or not math.isfinite(t):
        return "not_enough_data"
    if abs(t) >= clear_t:
        return "clear"
    if abs(t) >= Z90:
        return "tentative"
    return "indistinct"


def lower_label(label: str) -> str:
    """Lower-case a factor label for use mid-sentence, keeping "U.S." intact."""
    return label if label.startswith("U.S.") else label[:1].lower() + label[1:]


def _fmt(x: float) -> str:
    """Signed percent with a true minus sign; never prints a negative zero."""
    digits = 1 if abs(x) >= 0.95 else 2
    if round(x, digits) == 0:
        return f"{0:.{digits}f}%"
    return f"{'+' if x > 0 else '−'}{abs(x):.{digits}f}%"


def _sentence(f: Factor, impact: float, low: float, high: float, evidence: str,
              subject: str = "this portfolio", period: str = "weeks",
              control: str = "the overall stock market") -> str:
    if evidence == "not_enough_data":
        return f"There isn't enough history to measure exposure to {lower_label(f.label)}."
    if evidence == "indistinct":
        return (f"No measurable link to {lower_label(f.label)}: in {period} when {f.shock_phrase}, "
                f"{subject}'s typical move of {_fmt(impact)} sat inside its range of "
                f"uncertainty ({_fmt(low)} to {_fmt(high)}).")
    text = (f"In {period} when {f.shock_phrase}, {subject} has typically moved {_fmt(impact)} "
            f"(90% range {_fmt(low)} to {_fmt(high)}), after accounting for {control}.")
    if evidence == "tentative":
        text += " The evidence is tentative."
    return text


def holm_bars(m: int = None, alpha: float = 0.05) -> List[float]:
    """Holm's step-down bars for a family of m tests: the largest |t| must clear
    the Bonferroni bar (CLEAR_T for the five core forces), the next the bar for
    m-1 tests, and so on, stopping at the first that fails. Same 5% chance of
    any false Clear as Bonferroni, never fewer Clears."""
    m = m or len(FACTORS)
    return [_bonferroni_t(m - i, alpha) for i in range(m)]


def _holm_step_down(readings: Dict[str, dict], by_key: Mapping[str, Factor], n: int, min_obs: int,
                    subject: str, period: str, control: str) -> None:
    """Promote Tentative core readings that pass Holm's step-down bars to Clear.

    Walk-forward study (docs/RESEARCH_2026-11.md §7): on 35 ETFs over three
    held-out years it adds about 8% more Clear readings at the same error
    guarantee. Clear readings' held-up rates are in utils/data/walkforward_summary.json. The family is the five core forces, as for CLEAR_T.
    """
    if n < min_obs:
        return
    bars = holm_bars()
    ranked = sorted((k for k in readings if math.isfinite(readings[k]["t"])),
                    key=lambda k: -abs(readings[k]["t"]))
    for i, k in enumerate(ranked[:len(bars)]):
        r = readings[k]
        if abs(r["t"]) < bars[i]:
            break
        if r["evidence"] != "clear":
            f = by_key[k]
            r.update({"evidence": "clear", "evidence_label": EVIDENCE_LABELS["clear"], "holm": True,
                      "sentence": _sentence(f, r["impact"], r["low"], r["high"], "clear", subject, period, control)})


def _fit_on_frame(frame: pd.DataFrame, ycol: str, factors: Iterable[Factor],
                  min_obs: int, clear_t: float = CLEAR_T,
                  subject: str = "this portfolio", period: str = "weeks",
                  control: str = "the overall stock market", holm: bool = False) -> dict:
    by_key = {f.key: f for f in factors}
    keys = [k for k in by_key if k in frame.columns]
    n = int(len(frame))
    base = {"available": False, "n_obs": n, "readings": {}}
    if not keys:
        return {**base, "reason": "no economic data series were available"}
    if n < min_obs:
        return {**base, "reason": f"only {n} aligned observations; {min_obs} are needed"}

    cols = ["__mkt__"] + keys
    values = frame[cols].to_numpy(dtype=float)
    X = np.column_stack([np.ones(n), values])
    y = frame[ycol].to_numpy(dtype=float)
    beta, se, r2 = _ols_newey_west(y, X)
    vif = _vifs(values)
    corr = frame[keys].corr() if len(keys) > 1 else None

    readings: Dict[str, dict] = {}
    for i, key in enumerate(keys):
        f = by_key[key]
        b, s = float(beta[i + 2]), float(se[i + 2])
        t = b / s if s > 0 else float("nan")
        impact = b * f.shock
        se_impact = s * abs(f.shock)
        low, high = impact - Z90 * se_impact, impact + Z90 * se_impact
        ev = evidence_for(t, n, min_obs, clear_t)
        factor_vif = float(vif[i + 1])
        partner = None
        if factor_vif > VIF_WARN and corr is not None:
            partner = by_key[corr[key].drop(key).abs().idxmax()].label
        readings[key] = {
            "key": key, "label": f.label, "why": f.why, "shock_phrase": f.shock_phrase,
            "impact": impact, "low": low, "high": high, "se_impact": se_impact,
            "t": t, "n_obs": n, "evidence": ev, "evidence_label": EVIDENCE_LABELS[ev],
            "vif": factor_vif, "hard_to_separate_from": partner,
            "sentence": _sentence(f, impact, low, high, ev, subject, period, control),
        }

    if holm:
        _holm_step_down(readings, by_key, n, min_obs, subject, period, control)

    # Two different market numbers, kept apart on purpose:
    #   market_beta        the market's coefficient in this joint fit -- its effect
    #                      with the forces held fixed. Credit spreads in particular
    #                      move with stocks and absorb much of the market's move, so
    #                      this runs well below the usual beta (KO 0.04, XOM 0.01).
    #                      Right for attribution, which splits a return across all
    #                      the terms; wrong for "moved N times as much as the market".
    #   market_beta_total  the plain slope of returns on the market alone: what
    #                      "moves N times as much as the U.S. stock market" means.
    mkt = values[:, 0]
    var = float(np.var(mkt))
    total = float(np.cov(y, mkt, bias=True)[0, 1] / var) if var > 0 else float("nan")

    return {
        "available": True, "n_obs": n,
        "start": str(frame.index[0].date()), "end": str(frame.index[-1].date()),
        "r2": r2, "market_beta": float(beta[1]),
        "market_beta_total": total if math.isfinite(total) else None, "readings": readings,
    }


def _align(y: pd.Series, market: pd.Series, changes: Mapping[str, pd.Series]) -> pd.DataFrame:
    parts = {"__y__": y, "__mkt__": market, **{k: v for k, v in changes.items()}}
    return pd.concat(parts, axis=1).dropna()


def fit_exposure(returns: pd.Series, market: pd.Series, factor_changes: Mapping[str, pd.Series],
                 *, factors: Iterable[Factor] = FACTORS, window: int = WINDOW_WEEKS,
                 min_obs: int = MIN_WEEKS, clear_t: float = CLEAR_T) -> dict:
    """Exposure of one weekly return series to each factor, market-controlled."""
    frame = _align(returns, market, factor_changes).iloc[-window:]
    return _fit_on_frame(frame, "__y__", factors, min_obs, clear_t)


def fit_extras(frame: pd.DataFrame, ycol: str, core: Iterable[Factor],
               extra_changes: Mapping[str, pd.Series], subject: str = "this portfolio",
               extras: Iterable[Factor] = None) -> Dict[str, dict]:
    """One reading per extra force, each beyond the market and the core forces.

    `frame` is the core model's frame (already aligned, no gaps). Each extra is
    joined onto it and fitted in its own regression, so one extra never
    changes another's reading, and the core readings are untouched.
    """
    core = tuple(core)
    out: Dict[str, dict] = {}
    for f in (EXTRA_FACTORS if extras is None else extras):
        ch = extra_changes.get(f.key)
        if ch is None or ch.empty:
            continue
        fx = frame.join(ch.rename(f.key), how="inner").dropna()
        fit = _fit_on_frame(fx, ycol, core + (f,), MIN_WEEKS, EXTRA_CLEAR_T, subject,
                            control=CORE_CONTROL)
        if f.key in OOS_REQUIRED:
            fit = _require_out_of_sample(fit, fx, ycol, core + (f,), subject, control=CORE_CONTROL)
        reading = fit["readings"].get(f.key)
        if reading:
            out[f.key] = dict(reading, group=f.group)
    return out


def _series_payload(now: pd.DataFrame, weights: Mapping[str, float], core: Iterable[Factor],
                    extra_changes: Mapping[str, pd.Series]) -> dict:
    """The aligned weekly data behind the report, kept so a scenario can refit
    any combination of forces jointly (utils/scenario.py) without measuring
    again. ~156 weeks x (holdings + 20) numbers: small enough for the cache.

    Extras are put on the report's weeks; a week a series lacks is None, and
    the scenario drops it rather than filling it.
    """
    def col(s: pd.Series) -> list:
        return [None if not np.isfinite(v) else round(float(v), 6) for v in s.to_numpy(dtype=float)]

    idx = now.index
    return {
        "weeks": [str(d.date()) for d in idx],
        "portfolio": col(now["__portfolio__"]),
        "market": col(now["__mkt__"]),
        "core": {f.key: col(now[f.key]) for f in core},
        "extras": {k: col(ch.reindex(idx)) for k, ch in extra_changes.items()},
        "holdings": {t: col(now[t]) for t in weights},
        "weights": {t: float(w) for t, w in weights.items()},
    }


# ── the report ──────────────────────────────────────────────────────────────

def normalize_positions(holdings: Iterable[dict], max_holdings: int = MAX_HOLDINGS):
    """Clean user holdings into positive weights summing to 100. Returns (positions, notes)."""
    notes: List[str] = []
    merged: Dict[str, Optional[float]] = {}
    duplicates, skipped = set(), []
    for row in holdings or []:
        ticker = str((row or {}).get("ticker") or "").upper().strip().lstrip("$")
        if not ticker:
            continue
        raw = row.get("weight_pct", row.get("weight"))
        try:
            weight = float(str(raw).rstrip("%")) if raw not in (None, "") else None
        except ValueError:
            weight = None
        if weight is not None and (not math.isfinite(weight) or weight <= 0):
            skipped.append(ticker)
            continue
        if ticker in merged:
            duplicates.add(ticker)
            prior = merged[ticker]
            merged[ticker] = (prior or 0) + (weight or 0) if (prior or weight) else None
        else:
            merged[ticker] = weight

    if skipped:
        notes.append(f"Skipped {', '.join(skipped)}: zero or negative weights "
                     f"(short positions) aren't supported yet.")
    if duplicates:
        notes.append(f"Combined repeated entries for {', '.join(sorted(duplicates))}.")
    if not merged:
        return [], notes

    specified = [w for w in merged.values() if w]
    if not specified:
        notes.append("No weights were given, so every holding counts equally.")
    fill = (sum(specified) / len(specified)) if specified else 1.0
    positions = [{"ticker": t, "weight": (w or fill)} for t, w in merged.items()]
    if len(positions) > max_holdings:
        positions = sorted(positions, key=lambda p: -p["weight"])[:max_holdings]
        notes.append(f"Only the {max_holdings} largest holdings are measured.")
    total = sum(p["weight"] for p in positions)
    return [{"ticker": p["ticker"], "weight_pct": 100.0 * p["weight"] / total}
            for p in positions], notes


def _error(message: str, **extra) -> dict:
    return {"status": "error", "message": message, **extra}


def _shifts(recent: dict, earlier: dict) -> List[dict]:
    """Recent year vs the two years before. Non-overlapping, so errors combine."""
    out = []
    if not (recent.get("available") and earlier.get("available")):
        return out
    for key, now in recent["readings"].items():
        then = earlier["readings"].get(key)
        if not then:
            continue
        diff = now["impact"] - then["impact"]
        se = math.hypot(now["se_impact"], then["se_impact"])
        significant = se > 0 and abs(diff) >= Z90 * se
        if significant:
            direction = "stronger" if abs(now["impact"]) > abs(then["impact"]) else "weaker"
            sentence = (f"{now['label']} sensitivity has been {direction} over the past year: "
                        f"{_fmt(now['impact'])} versus {_fmt(then['impact'])} in the two years "
                        f"before. The difference is larger than the combined uncertainty.")
        else:
            sentence = (f"No measurable change in {lower_label(now['label'])} sensitivity between "
                        f"the past year and the two years before.")
        out.append({"key": key, "label": now["label"], "recent": now["impact"],
                    "earlier": then["impact"], "difference": diff, "se": se,
                    "significant": significant, "sentence": sentence})
    return out


def _recent_moves(frame: pd.DataFrame, fit: dict, factors: Iterable[Factor]) -> dict:
    """What moved in the last few weeks, and how much of the portfolio's move
    lines up with its measured sensitivities. Backward-looking attribution."""
    tail = frame.iloc[-RECENT_MOVE_WEEKS:]
    if tail.empty or not fit.get("available"):
        return {"available": False}
    by_key = {f.key: f for f in factors}
    growth = float(np.prod(1 + tail["__portfolio__"] / 100.0) - 1) * 100.0
    rows = []
    for key, r in fit["readings"].items():
        f = by_key[key]
        if f.transform == "pct":
            move = float(np.prod(1 + tail[key] / 100.0) - 1) * 100.0
            move_text = f"{move:+.1f}%"
        else:
            move = float(tail[key].sum())
            move_text = f"{move:+.2f} percentage points"
        per_unit = r["impact"] / f.shock
        attributed = per_unit * move
        attributed_se = r["se_impact"] / abs(f.shock) * abs(move)
        rows.append({"key": key, "label": r["label"], "move": move, "move_text": move_text,
                     "attributed": attributed, "attributed_se": attributed_se,
                     "counts": r["evidence"] in ("clear", "tentative")})
    return {"available": True, "weeks": int(len(tail)),
            "start": str(tail.index[0].date()), "end": str(tail.index[-1].date()),
            "portfolio_return": growth, "moves": rows}


def _rolling(frame: pd.DataFrame, factors: Iterable[Factor]) -> Dict[str, List[dict]]:
    """Each factor's sensitivity, re-measured over a rolling year.

    The headline reading answers "what is this portfolio exposed to"; this
    answers "how has that been moving", which is the other half of what the
    product says it does. Every point is a full fit with its own range and
    evidence label -- a rolling line drawn without its uncertainty would make
    a year of noise look like a trend.
    """
    factors = tuple(factors)
    n = len(frame)
    out: Dict[str, List[dict]] = {f.key: [] for f in factors if f.key in frame.columns}
    if n < ROLLING_WEEKS or not out:
        return {}
    ends = list(range(ROLLING_WEEKS, n + 1, ROLLING_STEP))
    if ends[-1] != n:
        ends.append(n)                     # the last point is always "now"
    for end in ends:
        window = frame.iloc[end - ROLLING_WEEKS:end]
        fit = _fit_on_frame(window, "__portfolio__", factors, MIN_ROLLING_WEEKS)
        if not fit.get("available"):
            continue
        for key, reading in fit["readings"].items():
            out[key].append({
                "end": fit["end"], "impact": reading["impact"],
                "low": reading["low"], "high": reading["high"],
                "evidence": reading["evidence"],
            })
    return {k: v for k, v in out.items() if v}


def _history_frame(weekly_full: Mapping[str, pd.Series], weights: Mapping[str, float],
                   market_full: pd.Series, changes_full: Mapping[str, pd.Series],
                   last: pd.Timestamp, weeks: int = HISTORY_WEEKS) -> pd.DataFrame:
    """The portfolio's weekly data as far back as HISTORY_WEEKS, for the rolling line.

    Only weeks where every included holding, the market and every active force
    all have data are kept, with today's weights -- the same rule as the
    headline frame, so its last WINDOW_WEEKS rows are the headline weeks.
    """
    frame = pd.concat({**{t: weekly_full[t] for t in weights}, "__mkt__": market_full,
                       **changes_full}, axis=1).dropna()
    frame = frame[frame.index <= last].iloc[-weeks:]
    frame["__portfolio__"] = sum(frame[t] * w for t, w in weights.items())
    return frame


def _factor_paths(levels: Mapping[str, Optional[pd.Series]], index: pd.Index) -> Dict[str, dict]:
    """What each economic series itself did over the same weeks.

    Plotted beside the sensitivities so a reader can see the force as well as
    the response to it: "rates rose 1.8 points over these three years, and
    this portfolio fell when they did". Weekly last values, trimmed to the
    measured window, and never filled -- a gap in a published series stays a
    gap rather than becoming a straight line through data that does not exist.
    """
    if index is None or len(index) == 0:
        return {}
    start, end = pd.Timestamp(index[0]), pd.Timestamp(index[-1])
    out: Dict[str, dict] = {}
    for key, raw in (levels or {}).items():
        series = _resample_last(_clean(raw), "W-FRI")
        series = series[(series.index >= start) & (series.index <= end)].dropna()
        if len(series) < 8:
            continue
        out[key] = {
            "dates": [str(d.date()) for d in series.index],
            "values": [float(v) for v in series.to_numpy()],
            "first": float(series.iloc[0]), "last": float(series.iloc[-1]),
        }
    return out


def _growth_reading(daily: Mapping[str, pd.Series], weights: Mapping[str, float],
                    market_daily: pd.Series, levels: Optional[pd.Series]) -> dict:
    f = GROWTH_FACTOR
    monthly = {t: to_monthly_returns(daily[t]) for t in weights}
    frame = pd.concat({**monthly, "__mkt__": to_monthly_returns(market_daily),
                       f.key: to_changes(levels, f.transform, "ME")}, axis=1).dropna()
    frame = frame.iloc[-GROWTH_WINDOW_MONTHS:]
    if frame.empty:
        return {"available": False, "reason": "monthly growth data was unavailable",
                "limited": True}
    frame["__portfolio__"] = sum(frame[t] * w for t, w in weights.items())
    fit = _fit_on_frame(frame, "__portfolio__", (f,), GROWTH_MIN_MONTHS, CLEAR_T, period="months")
    n = fit["n_obs"]
    df = max(1, n - 3)
    from scipy import stats  # deferred: only the growth reading needs it
    t_crit = float(stats.t.ppf(0.975, df))
    min_r = t_crit / math.sqrt(t_crit ** 2 + df)
    fit["limited"] = True
    fit["note"] = (f"Growth is published monthly, so this rests on {n} observations. With that "
                   f"few, only strong relationships (correlation above about {min_r:.2f}) can be "
                   f"told apart from noise. Treat it as limited evidence.")
    return fit


def rates_split(now: pd.DataFrame, active: Iterable[Factor], expected: Optional[pd.Series],
                term: Optional[pd.Series], headline: Optional[dict]) -> dict:
    """The interest-rate reading, split into its two parts (NY Fed ACM).

    `now` is the headline's weekly frame; interest rates are swapped for the
    weekly changes in the expected path and the term premium, everything
    else held as in the headline. Missing data means not shown, never filled.
    """
    if expected is None or term is None or "rates" not in now.columns:
        return {"available": False, "reason": "the NY Fed term-premium series was unavailable"}
    parts = {RATES_EXPECTED.key: to_changes(expected, RATES_EXPECTED.transform),
             TERM_PREMIUM.key: to_changes(term, TERM_PREMIUM.transform)}
    frame = now.drop(columns=["rates"]).join(pd.DataFrame(parts), how="inner").dropna()
    others = tuple(f for f in active if f.key != "rates")
    fit = _fit_on_frame(frame, "__portfolio__", others + (RATES_EXPECTED, TERM_PREMIUM), MIN_WEEKS)
    if not fit.get("readings") or RATES_EXPECTED.key not in fit["readings"]:
        return {"available": False, "n_obs": int(len(frame)),
                "reason": fit.get("reason") or "too few weeks line up with the NY Fed series"}
    r = fit["readings"]
    return {"available": True, "n_obs": int(len(frame)), "start": str(frame.index[0].date()),
            "end": str(frame.index[-1].date()),
            "expected": r[RATES_EXPECTED.key], "term_premium": r[TERM_PREMIUM.key],
            "headline": headline, "source": "NY Fed ACM (Adrian, Crump and Moench)"}


def ff_check(now: pd.DataFrame, ff: Optional[pd.DataFrame], extras: Optional[dict] = None) -> dict:
    """The report's market adjustment and style tilts, checked against the
    Fama-French factors over the weeks both have.

    Market: the product's plain beta to SPY and the plain beta to Mkt-RF, on
    the same weeks, so a gap is about the market measure, not the window.
    Style: SMB and HML loadings (market held fixed), compared by direction and
    evidence with the product's own size and value readings where it has them.
    """
    if ff is None or ff.empty:
        return {"available": False, "reason": "the Fama-French factors were unavailable"}
    joined = now[["__portfolio__", "__mkt__"]].join(ff, how="inner").dropna()
    if len(joined) < FF_MIN_WEEKS:
        return {"available": False, "n_obs": int(len(joined)),
                "reason": f"only {len(joined)} weeks overlap; {FF_MIN_WEEKS} are needed"}
    y = joined["__portfolio__"].to_numpy(float)
    spy = joined["__mkt__"].to_numpy(float)
    mkt = joined["Mkt-RF"].to_numpy(float) + joined["RF"].to_numpy(float)    # the market's total return

    def plain(x):
        v = float(np.var(x))
        return float(np.cov(y, x, bias=True)[0, 1] / v) if v > 0 else float("nan")
    beta_spy, beta_ff = plain(spy), plain(mkt)
    frame = pd.DataFrame({"__y__": joined["__portfolio__"] - joined["RF"], "__mkt__": joined["Mkt-RF"],
                          FF_SMB.key: joined["SMB"], FF_HML.key: joined["HML"]}, index=joined.index)
    fit = _fit_on_frame(frame, "__y__", (FF_SMB, FF_HML), FF_MIN_WEEKS)
    r = fit.get("readings", {})
    ext = (extras or {})
    def agrees(ff_key, ext_key):
        a, b = r.get(ff_key), ext.get(ext_key)
        if not a or not b:
            return None
        held = ("clear", "tentative")
        if a["evidence"] not in held and b.get("evidence") not in held:
            return "both_flat"
        if a["evidence"] in held and b.get("evidence") in held:
            return "same" if (a["impact"] > 0) == (b["impact"] > 0) else "opposite"
        return "one_only"
    return {
        "available": True, "n_obs": int(len(joined)), "start": str(joined.index[0].date()),
        "end": str(joined.index[-1].date()), "beta_spy": beta_spy, "beta_ff": beta_ff,
        "beta_agrees": bool(math.isfinite(beta_spy) and math.isfinite(beta_ff)
                            and abs(beta_spy - beta_ff) <= max(BETA_AGREE, BETA_AGREE_REL * abs(beta_ff))),
        "smb": r.get(FF_SMB.key), "hml": r.get(FF_HML.key),
        "size_vs_product": agrees(FF_SMB.key, "size"), "value_vs_product": agrees(FF_HML.key, "value"),
        "source": "Kenneth R. French data library",
    }


def inflation_crosscheck(daily: Mapping[str, pd.Series], weights: Mapping[str, float],
                         market_daily: pd.Series, breakeven_levels: Optional[pd.Series],
                         model_levels: Optional[pd.Series], headline: Optional[dict]) -> dict:
    """The headline inflation reading, checked against a second measure.

    Both measures are fitted the same way, on the same months (monthly
    portfolio returns, the market held fixed), so the comparison is like with
    like; the weekly headline is then compared by direction and evidence only.
    A failed series means "not checked", never an estimate.
    """
    breakeven = next(f for f in FACTORS if f.key == "inflation")
    be = to_changes(breakeven_levels, breakeven.transform, "ME") if breakeven_levels is not None else pd.Series(dtype=float)
    md = to_changes(model_levels, INFLATION_MODEL.transform, "ME") if model_levels is not None else pd.Series(dtype=float)
    if be.empty or md.empty:
        return {"available": False, "reason": "the Cleveland Fed series was unavailable"}
    monthly = {t: to_monthly_returns(daily.get(t)) for t in weights}
    frame = pd.concat({**monthly, "__mkt__": to_monthly_returns(market_daily),
                       breakeven.key: be, INFLATION_MODEL.key: md}, axis=1).dropna()
    frame = frame.iloc[-CROSS_WINDOW_MONTHS:]
    if len(frame) < CROSS_MIN_MONTHS:
        return {"available": False, "n_obs": len(frame),
                "reason": f"only {len(frame)} months line up; {CROSS_MIN_MONTHS} are needed"}
    frame["__portfolio__"] = sum(frame[t] * w for t, w in weights.items())
    fits = {}
    for f in (breakeven, INFLATION_MODEL):
        fit = _fit_on_frame(frame[["__portfolio__", "__mkt__", f.key]], "__portfolio__", (f,),
                            CROSS_MIN_MONTHS, CLEAR_T, period="months")
        fits[f.key] = fit["readings"].get(f.key)
    model, be_m = fits[INFLATION_MODEL.key], fits[breakeven.key]
    held = ("clear", "tentative")
    h_ev = (headline or {}).get("evidence")
    h_sign = 1 if (headline or {}).get("impact", 0) > 0 else -1
    if not model:
        verdict = "unchecked"
    elif h_ev not in held:
        verdict = "no_headline"                 # nothing to confirm: the headline did not hold up
    elif model["evidence"] in held:
        verdict = "confirmed" if (1 if model["impact"] > 0 else -1) == h_sign else "contradicted"
    else:
        verdict = "same_direction" if (1 if model["impact"] > 0 else -1) == h_sign else "unconfirmed"
    return {"available": True, "n_obs": int(len(frame)), "start": str(frame.index[0].date()),
            "end": str(frame.index[-1].date()), "verdict": verdict, "clear_t": CLEAR_T,
            "breakeven": be_m, "model": model, "headline_evidence": h_ev,
            "headline_impact": (headline or {}).get("impact")}


# ── forces that must prove themselves on new weeks ─────────────────────────
#
# In the walk-forward test (utils/data/walkforward_summary.json, drawn on
# /track-record: 105 funds and stocks x 3 held-out years), Clear readings of
# inflation expectations matched 48% of big weeks the estimate had never seen,
# a coin flip, against 66-81% for the other core forces. So an
# inflation reading keeps "Clear" only if it passes that test itself: re-fitted
# on the earlier two-thirds of the weeks, it must point the right way in at
# least OOS_PASS of the later period's big weeks. Otherwise it is shown as
# Tentative, with the reason. The numbers are unchanged; only the label is.
# Extras whose Clear readings held up no better than about a coin flip in the
# walk-forward test of extra forces (docs/RESEARCH_2026-11.md §9, ~105 stocks and
# funds x 3 held-out years): China 56%, natural gas 52%, mortgage rates 50%,
# momentum 61%, bitcoin 64%. They face the same per-reading test.
OOS_REQUIRED = ("inflation", "china", "natgas", "mortgage", "momentum", "bitcoin")
OOS_PASS = 0.7


def _require_out_of_sample(fit: dict, frame: pd.DataFrame, ycol: str, factors: Iterable[Factor],
                           subject: str = "this portfolio",
                           control: str = "the overall stock market") -> dict:
    """Downgrade Clear readings of OOS_REQUIRED forces that fail the new-weeks test."""
    from utils import evidence as ev

    readings = fit.get("readings") or {}
    todo = [k for k in OOS_REQUIRED if (readings.get(k) or {}).get("evidence") == "clear"]
    if not todo:
        return fit
    by_key = {f.key: f for f in factors}
    keys = [k for k in by_key if k in frame.columns and k in readings]
    col = lambda c: [None if not np.isfinite(v) else float(v) for v in frame[c].to_numpy(dtype=float)]  # noqa: E731
    series = {"weeks": [str(d.date()) for d in frame.index], "portfolio": col(ycol), "market": col("__mkt__"),
              "core": {k: col(k) for k in keys}}
    for k in todo:
        try:
            o = ev.out_of_sample(series, k, keys)
        except Exception:
            o = None
        if o and o.get("available") and o["hit_rate"] >= OOS_PASS:
            readings[k]["oos"] = {"passed": True, "hits": o["hits"], "big_weeks": o["big_weeks"]}
            continue
        r, f = readings[k], by_key[k]
        if o and o.get("available"):
            why = (f"It did not hold up when re-measured on earlier weeks and checked on later ones "
                   f"({o['hits']} of {o['big_weeks']} big weeks matched), so it is shown as tentative.")
            info = {"from": "clear", "hits": o["hits"], "big_weeks": o["big_weeks"], "reason": "failed"}
        else:
            why = ("There were too few weeks to check it on data it had not seen, so it is shown as "
                   "tentative until it can be.")
            info = {"from": "clear", "reason": "untested"}
        r.update({"evidence": "tentative", "evidence_label": EVIDENCE_LABELS["tentative"], "downgraded": info,
                  "sentence": _sentence(f, r["impact"], r["low"], r["high"], "tentative", subject,
                                        control=control).replace(
                      " The evidence is tentative.", " " + why)})
    return fit


# ── confirmation on five years ─────────────────────────────────────────────
#
# A Clear reading that is also Clear, in the same direction, when re-measured
# on five years instead of three held its direction more often in the next
# year's big weeks than one that was not (rates in walkforward_summary.json;
# docs/RESEARCH_2026-11.md §7). The report shows which is which. Ten years of
# prices and series are already loaded for the rolling chart, so this costs no
# extra download.
CONFIRM_WEEKS = 260
CONFIRM_MIN_WEEKS = 234                       # 90% of the window, after dropping incomplete weeks


def _confirm_long_window(fit: dict, weights: Mapping[str, float], weekly_full: Mapping[str, pd.Series],
                         market_full: pd.Series, changes_full: Mapping[str, pd.Series],
                         factors: Iterable[Factor]) -> None:
    readings = fit.get("readings") or {}
    clear = [k for k, r in readings.items() if r.get("evidence") == "clear"]
    if not clear:
        return
    try:
        factors = tuple(factors)
        long = pd.concat({**{t: weekly_full[t] for t in weights}, "__mkt__": market_full,
                          **{f.key: changes_full[f.key] for f in factors}}, axis=1).dropna().iloc[-CONFIRM_WEEKS:]
        if len(long) < CONFIRM_MIN_WEEKS:
            return
        long["__portfolio__"] = sum(long[t] * w for t, w in weights.items())
        lf = _fit_on_frame(long, "__portfolio__", factors, CONFIRM_MIN_WEEKS, holm=True)
    except Exception:
        return                                         # no confirmation shown, nothing estimated
    for k in clear:
        lr = (lf.get("readings") or {}).get(k)
        if not lr:
            continue
        readings[k]["confirmed_5y"] = bool(lr["evidence"] == "clear"
                                           and np.sign(lr["impact"]) == np.sign(readings[k]["impact"]))
        readings[k]["confirm_weeks"] = int(lf["n_obs"])


def build_exposure_report(
    holdings: Iterable[dict],
    prices_fetcher: Callable[[List[str], str, str], Mapping[str, pd.Series]],
    series_fetcher: Callable[[str, str, str], pd.Series],
    *,
    end: Optional[date] = None,
    max_holdings: int = MAX_HOLDINGS,
    history_weeks: int = HISTORY_WEEKS,
) -> dict:
    """The full exposure report for a portfolio. Never raises; never estimates.

    history_weeks: how far back the rolling line reaches. 0 skips the rolling
    line and its extra history entirely (the stock library, which stores only
    the readings, uses that); nothing else in the report depends on it.

    prices_fetcher(tickers, start, end) -> {ticker: daily close series}
    series_fetcher(series_id, start, end) -> daily/monthly level series
    """
    positions, notes = normalize_positions(holdings, max_holdings)
    if not positions:
        return _error("Add at least one holding with a ticker symbol.", notes=notes)

    end_d = end or datetime.now(timezone.utc).date()
    start_d = end_d - timedelta(weeks=WINDOW_WEEKS + 10)
    start_g = end_d - timedelta(days=31 * (GROWTH_WINDOW_MONTHS + 3))
    start_h = end_d - timedelta(weeks=history_weeks + 10) if history_weeks else start_d
    s, e = str(min(start_d, start_g, start_h)), str(end_d)

    tickers = [p["ticker"] for p in positions]
    try:
        daily = dict(prices_fetcher(sorted(set(tickers) | {MARKET_TICKER}
                                           | set(EXTRA_PRICE_TICKERS)), s, e) or {})
    except Exception:
        daily = {}
    market_daily = _clean(daily.get(MARKET_TICKER))
    market_full = to_weekly_returns(market_daily)
    market_w = market_full[market_full.index >= pd.Timestamp(start_d)]
    if len(market_w) < MIN_WEEKS:
        return _error("Market price data is unavailable right now, so exposure can't be "
                      "measured. Nothing has been estimated in its place; please try again "
                      "shortly.", retryable=True, notes=notes)

    weekly: Dict[str, pd.Series] = {}
    weekly_full: Dict[str, pd.Series] = {}
    excluded: List[dict] = []
    for p in positions:
        weekly_full[p["ticker"]] = w = to_weekly_returns(daily.get(p["ticker"]))
        w = w[w.index >= pd.Timestamp(start_d)]
        if len(w) < MIN_WEEKS:
            reason = ("no price data was found for this symbol" if w.empty else
                      f"only {len(w)} weeks of price history; {MIN_WEEKS} are needed")
            excluded.append({"ticker": p["ticker"], "weight_pct": p["weight_pct"], "reason": reason})
        else:
            weekly[p["ticker"]] = w
    if not weekly:
        return _error("None of these holdings has at least two years of weekly price "
                      "history, so exposure can't be measured.", excluded=excluded, notes=notes)

    changes: Dict[str, pd.Series] = {}
    changes_full: Dict[str, pd.Series] = {}
    unavailable: List[str] = []
    levels_raw: Dict[str, Optional[pd.Series]] = {}
    for f in FACTORS:
        try:
            levels_raw[f.key] = series_fetcher(f.series_id, s, e)
            ch = to_changes(levels_raw[f.key], f.transform)
        except Exception:
            ch = pd.Series(dtype=float)
        full = ch
        ch = ch[ch.index >= pd.Timestamp(start_d)] if not ch.empty else ch
        if len(ch) < MIN_WEEKS:
            unavailable.append(f.label)
        else:
            changes[f.key] = ch
            changes_full[f.key] = full
    active = tuple(f for f in FACTORS if f.key in changes)
    if not active:
        return _error("Economic data is unavailable right now. Nothing has been estimated "
                      "in its place; please try again shortly.", retryable=True, notes=notes)

    included = {p["ticker"]: p["weight_pct"] for p in positions if p["ticker"] in weekly}
    total = sum(included.values())
    weights = {t: w / total for t, w in included.items()}
    frame = pd.concat({**weekly, "__mkt__": market_w, **changes}, axis=1).dropna()
    frame["__portfolio__"] = sum(frame[t] * w for t, w in weights.items())

    now = frame.iloc[-WINDOW_WEEKS:]
    portfolio = _require_out_of_sample(_fit_on_frame(now, "__portfolio__", active, MIN_WEEKS, holm=True),
                                       now, "__portfolio__", active)
    history = (_history_frame(weekly_full, weights, market_full, changes_full, now.index[-1],
                              history_weeks) if history_weeks else None)
    if not portfolio["available"]:
        return _error(f"Exposure couldn't be measured: {portfolio['reason']}.",
                      excluded=excluded, notes=notes)

    _confirm_long_window(portfolio, weights, weekly_full, market_full, changes_full, active)

    # Holdings are fitted on exactly the same weeks and regressors as the
    # portfolio, so weight x holding impact sums to the portfolio impact.
    holding_fits = {t: _require_out_of_sample(_fit_on_frame(now, t, active, MIN_WEEKS, subject=t, holm=True),
                                              now, t, active, subject=t) for t in weights}
    contributions: Dict[str, List[dict]] = {}
    for key, reading in portfolio["readings"].items():
        rows = []
        for t, w in weights.items():
            hr = holding_fits[t]["readings"].get(key)
            if not hr:
                continue
            contribution = w * hr["impact"]
            rows.append({"ticker": t, "weight_pct": 100.0 * w, "impact": hr["impact"],
                         "evidence": hr["evidence"], "contribution": contribution,
                         "share": (contribution / reading["impact"]) if reading["impact"] else None})
        contributions[key] = sorted(rows, key=lambda r: -abs(r["contribution"]))

    recent = _fit_on_frame(now.iloc[-RECENT_WEEKS:], "__portfolio__", active, MIN_RECENT_WEEKS)
    earlier = _fit_on_frame(now.iloc[:-RECENT_WEEKS].iloc[-EARLIER_WEEKS:], "__portfolio__",
                            active, MIN_RECENT_WEEKS)

    rank = {"clear": 0, "tentative": 1}
    top = sorted((r for r in portfolio["readings"].values() if r["evidence"] in rank),
                 key=lambda r: (rank[r["evidence"]], -abs(r["t"])))

    extra_changes: Dict[str, pd.Series] = {}
    extra_unavailable: List[str] = []
    for f in EXTRA_FACTORS:
        try:
            if f.source == "spread":
                a, b = _spread_legs(f)
                ch = (to_weekly_returns(daily.get(a)) - to_weekly_returns(daily.get(b))).dropna()
            else:
                levels = (daily.get(f.series_id) if f.source == "price"
                          else series_fetcher(f.series_id, s, e))
                ch = to_changes(levels, f.transform)
        except Exception:
            ch = pd.Series(dtype=float)
        ch = ch[ch.index >= pd.Timestamp(start_d)] if not ch.empty else ch
        if len(ch) < MIN_WEEKS or spike_dominated(ch):
            extra_unavailable.append(f.label)   # excluded and named, never filled in
        else:
            extra_changes[f.key] = ch
    extras = fit_extras(now, "__portfolio__", active, extra_changes)

    try:
        growth_levels = series_fetcher(GROWTH_FACTOR.series_id, s, e)
    except Exception:
        growth_levels = None
    growth = _growth_reading(daily, weights, market_daily, growth_levels)

    try:
        from utils import acm
        split = rates_split(now, active, acm.series("ACMRNY10"), acm.series("ACMTP10"),
                            portfolio["readings"].get("rates"))
    except Exception:                           # a split that fails is not shown, never guessed
        split = {"available": False, "reason": "the rates split could not be computed"}

    try:
        from utils import famafrench
        ffc = ff_check(now, famafrench.weekly(), extras)
    except Exception:                           # a check that fails is not shown, never guessed
        ffc = {"available": False, "reason": "the Fama-French check could not be computed"}

    try:
        model_levels = series_fetcher(INFLATION_MODEL.series_id, s, e)
    except Exception:
        model_levels = None
    try:
        inflation_check = inflation_crosscheck(daily, weights, market_daily, levels_raw.get("inflation"),
                                               model_levels, portfolio["readings"].get("inflation"))
    except Exception:                           # a cross-check that fails is not shown, never guessed
        inflation_check = {"available": False, "reason": "the cross-check could not be computed"}

    excluded_weight = sum(x["weight_pct"] for x in excluded)
    if excluded:
        notes.append(f"{len(excluded)} holding(s), {excluded_weight:.0f}% of the portfolio, "
                     f"couldn't be measured and are left out; the remaining weights were "
                     f"rescaled to 100%.")
    if unavailable:
        notes.append(f"Data for {', '.join(unavailable)} was unavailable, so "
                     f"{'it is' if len(unavailable) == 1 else 'they are'} not shown. Nothing "
                     f"was estimated in its place.")

    return {
        "status": "ok",
        "as_of": portfolio["end"],
        "positions": [{"ticker": t, "weight_pct": 100.0 * w} for t, w in weights.items()],
        "excluded": excluded,
        "excluded_weight_pct": excluded_weight,
        "unavailable_factors": unavailable,
        "portfolio": portfolio,
        "top_exposures": [r["key"] for r in top],
        "contributions": contributions,
        "shifts": _shifts(recent, earlier),
        "recent_moves": _recent_moves(now, portfolio, active),
        "rolling": _rolling(history, active) if history is not None else {},
        "factor_paths": _factor_paths({k: v for k, v in levels_raw.items() if k in changes},
                                      now.index),
        "growth": growth,
        "inflation_check": inflation_check,
        "rates_split": split,
        "ff_check": ffc,
        "series": _series_payload(now, weights, active, extra_changes),
        "extras": {"readings": extras, "unavailable": extra_unavailable,
                   "clear_t": EXTRA_CLEAR_T, "n_forces": len(EXTRA_FACTORS),
                   "control": CORE_CONTROL},
        "notes": notes,
        "method": {
            "window_weeks": WINDOW_WEEKS, "min_weeks": MIN_WEEKS, "clear_t": CLEAR_T,
            "rolling_weeks": ROLLING_WEEKS, "rolling_step": ROLLING_STEP,
            "history_weeks": len(history) if history is not None else 0,
            "range": "90%", "market_control": MARKET_TICKER, "standard_errors": "Newey-West, 4 lags",
            "factors": [{"label": f.label, "series_id": f.series_id} for f in FACTORS],
            "extra_factors": [{"label": f.label, "series_id": f.series_id, "group": f.group,
                               "source": f.source}
                              for f in EXTRA_FACTORS],
            "extra_clear_t": EXTRA_CLEAR_T,
        },
    }


FRED_PUBLIC_CSV = "https://fred.stlouisfed.org/graph/fredgraph.csv?id={series_id}&cosd={start}&coed={end}"


def parse_fred_csv(text: str) -> pd.Series:
    """FRED's public graph CSV: a date column and a value column, '.' for missing."""
    frame = pd.read_csv(io.StringIO(text or ""))
    if frame.shape[1] < 2 or frame.empty:
        return pd.Series(dtype=float, index=pd.DatetimeIndex([]))
    values = pd.to_numeric(frame.iloc[:, 1], errors="coerce")
    values.index = pd.to_datetime(frame.iloc[:, 0], errors="coerce")
    return _clean(values[values.index.notna()])


def fetch_fred_public(series_id: str, start: str, end: str) -> pd.Series:
    """The same FRED series from the keyless public download.

    Used only when the API route has no key or returns nothing. It is the same
    published data (latest vintage, exactly what fetch_fred returns), not an
    estimate, so falling back to it does not weaken the report.
    """
    import requests

    resp = requests.get(FRED_PUBLIC_CSV.format(series_id=series_id, start=start, end=end), timeout=30)
    resp.raise_for_status()
    return parse_fred_csv(resp.text)


# Every FRED series a report can ask for, core, growth and extra alike.
REPORT_SERIES_IDS = tuple(dict.fromkeys(
    [f.series_id for f in FACTORS] + [GROWTH_FACTOR.series_id]
    + [f.series_id for f in EXTRA_FACTORS if f.source == "fred"]))


def prefetching(fetch: Callable[[str, str, str], pd.Series], series_ids: Iterable[str],
                workers: int = 8) -> Callable[[str, str, str], pd.Series]:
    """A series fetcher that, on first use, fetches every listed series at once.

    A report asks for ~15 FRED series with the same dates. Fetched one after
    another, a cold cache costs the sum of their latencies -- and in a FRED
    outage the sum of their timeouts (12s API + 30s public fallback each),
    minutes for one report. Fetched together it costs the slowest one. A
    failure is kept per series and re-raised to the caller that asks for it,
    so the engine still excludes and names exactly that series.
    """
    from concurrent.futures import ThreadPoolExecutor

    ids = tuple(dict.fromkeys(series_ids))
    done: Dict[tuple, tuple] = {}

    def one(sid, start, end):
        try:
            return (fetch(sid, start, end), None)
        except Exception as exc:  # kept, and raised to whoever asks for this one
            return (None, exc)

    def fetcher(series_id: str, start: str, end: str):
        if (series_id, start, end) not in done:
            wanted = [i for i in dict.fromkeys(ids + (series_id,)) if (i, start, end) not in done]
            with ThreadPoolExecutor(max_workers=max(1, min(workers, len(wanted)))) as pool:
                for sid, result in zip(wanted, pool.map(lambda i: one(i, start, end), wanted)):
                    done[(sid, start, end)] = result
        value, exc = done[(series_id, start, end)]
        if exc is not None:
            raise exc
        return value
    return fetcher


def build_live_report(holdings: Iterable[dict], max_holdings: int = MAX_HOLDINGS) -> dict:
    """Production adapter: the app's cached fetchers, same engine."""
    from utils.fetchers import _get_fred_key, fetch_fred, fetch_prices_batch

    # Resolved here, on the calling thread: it can read Streamlit state, which
    # the prefetch's worker threads cannot see.
    key = _get_fred_key()

    def _prices(tickers, start, end):
        return fetch_prices_batch(tuple(tickers), start, end)

    def _series(series_id, start, end):
        series = fetch_fred(series_id, start, end, api_key=key) if key else None
        if series is None or len(series) == 0:
            series = fetch_fred_public(series_id, start, end)
        return series

    return build_exposure_report(holdings, _prices, prefetching(_series, REPORT_SERIES_IDS),
                                 max_holdings=max_holdings)
