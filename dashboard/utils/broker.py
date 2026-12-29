# utils/broker.py
# Unstructured Alpha — brokerage connections through SnapTrade
#
# WHAT IT DOES
# ------------
# Reads a reader's real positions, cost basis and cash from their own broker
# (Robinhood, Schwab, Fidelity and others SnapTrade supports), and sends a SELL
# or a protective STOP on shares they already hold, after they confirm it.
#
# WHAT IT NEVER DOES
#   * See a brokerage password. Sign-in happens on SnapTrade's own page.
#   * Buy, short, trade options, or sell more than is held. check_order()
#     refuses all of them before anything reaches the network, so a bug in the
#     page cannot turn into an order the reader did not hold shares for.
#   * Place an order without a preview. place() takes a trade id, which only
#     preview() returns; SnapTrade expires it after 5 minutes and accepts it once.
#   * Retry an order. A timeout is reported as "unknown, check your broker":
#     sending it again could sell twice.
#
# Request signing and field names follow the official SDK (snaptrade-python-sdk
# 13.5.10: request_after_hook.compute_request_signature, type/*.py). Paths carry no
# /api/v1 prefix: SnapTrade deprecated it on 2026-06-12. The SDK
# itself is not a dependency: it is hundreds of modules and this uses nine calls.

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import math
import os
import time
import uuid
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional
from urllib.parse import quote, urlencode

BASE = "https://api.snaptrade.com"
TIMEOUT = 25
SECURITY_KINDS = {"stock", "adr", "etf", "cef", "preferred_stock", "mutualfund"}
FUND_KINDS = {"etf", "cef", "mutualfund"}
ORDER_TYPES = {"Market", "Limit", "Stop"}


class BrokerError(Exception):
    """A message safe to show the reader. Never carries a credential.
    `refused` is True only when the other side answered that it did nothing (4xx)."""

    def __init__(self, message: str, *, refused: bool = False):
        super().__init__(message)
        self.refused = refused


class OrderUnknown(BrokerError):
    """The order may or may not have been placed."""


def configured() -> bool:
    return all(os.environ.get(k, "").strip() for k in
               ("SNAPTRADE_CLIENT_ID", "SNAPTRADE_CONSUMER_KEY", "BROKER_ENCRYPTION_KEY"))


# ── signing and transport ───────────────────────────────────────────────────

def sign(path: str, query: str, body: Any, consumer_key: str) -> str:
    content = json.dumps({"content": body or None, "path": path, "query": query},
                         separators=(",", ":"), sort_keys=True)
    return base64.b64encode(hmac.new(consumer_key.encode(), content.encode(), hashlib.sha256).digest()).decode()


def _http(method: str, url: str, headers: dict, data: Optional[str]):
    import requests
    return requests.request(method, url, headers=headers, data=data, timeout=TIMEOUT)


def _call(method: str, path: str, *, params: Optional[dict] = None, body: Optional[dict] = None,
          http: Callable = None, clock: Callable[[], float] = time.time) -> Any:
    key = os.environ.get("SNAPTRADE_CONSUMER_KEY", "").strip()
    q = {"clientId": os.environ.get("SNAPTRADE_CLIENT_ID", "").strip(), "timestamp": str(int(clock())), **(params or {})}
    query, full = urlencode(q, quote_via=quote), path
    headers = {"Signature": sign(full, query, body, key), "Accept": "application/json"}
    data = None
    if body is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(body, separators=(",", ":"))
    try:
        r = (http or _http)(method, f"{BASE}{full}?{query}", headers, data)
    except Exception as exc:
        # The URL carries the user secret, and so does a requests exception's text.
        raise BrokerError(f"The broker connection didn't answer ({type(exc).__name__}). Please try again.") from None
    if r.status_code == 429:
        raise BrokerError("The broker connection is busy. Please wait a minute and try again.", refused=True)
    if r.status_code >= 400:
        raise BrokerError(_reason(r), refused=r.status_code < 500)
    try:
        return r.json()
    except Exception:
        return None


def _reason(r) -> str:
    try:
        d = r.json()
        msg = str(d.get("detail") or d.get("message") or "").strip()
    except Exception:
        msg = ""
    return f"Your broker said: {msg[:240]}" if msg else f"The broker connection refused that (code {r.status_code})."


# ── the stored credential ───────────────────────────────────────────────────

def _box():
    from cryptography.fernet import Fernet
    return Fernet(os.environ["BROKER_ENCRYPTION_KEY"].strip().encode())


def _credentials(user_id: int) -> Optional[Dict[str, str]]:
    from sqlalchemy import select

    from utils import db
    t = db.broker_users
    with db.engine.connect() as conn:
        row = conn.execute(select(t.c.snap_user, t.c.secret_enc).where(t.c.user_id == int(user_id))).first()
    if not row:
        return None
    try:
        return {"userId": row[0], "userSecret": _box().decrypt(row[1].encode()).decode()}
    except Exception:
        raise BrokerError("This connection can't be opened any more. Disconnect it and connect again.") from None


def is_registered(user_id: int) -> bool:
    from sqlalchemy import select

    from utils import db
    t = db.broker_users
    with db.engine.connect() as conn:
        return conn.execute(select(t.c.user_id).where(t.c.user_id == int(user_id))).first() is not None


def _register(user_id: int, http=None) -> Dict[str, str]:
    from utils import db
    snap = f"ua-{uuid.uuid4().hex}"          # says nothing about the person
    d = _call("POST", "/snapTrade/registerUser", body={"userId": snap}, http=http) or {}
    if not d.get("userSecret"):
        raise BrokerError("The broker connection couldn't be set up. Please try again.")
    cred = {"userId": d.get("userId") or snap, "userSecret": d["userSecret"]}
    with db.engine.begin() as conn:
        conn.execute(db.broker_users.insert().values(
            user_id=int(user_id), snap_user=cred["userId"],
            secret_enc=_box().encrypt(cred["userSecret"].encode()).decode(),
            created_at=datetime.now(timezone.utc).isoformat(timespec="seconds")))
    return cred


def connect_url(user_id: int, return_to: str, *, trading: bool = True, http=None) -> str:
    """SnapTrade's page where the reader signs in to their broker."""
    cred = _credentials(user_id) or _register(user_id, http)
    d = _call("POST", "/snapTrade/login", params=cred, http=http, body={
        "customRedirect": return_to, "immediateRedirect": True, "connectionPortalVersion": "v4",
        "connectionType": "trade-if-available" if trading else "read"}) or {}
    url = str(d.get("redirectURI") or "")
    if not url.startswith("https://"):
        raise BrokerError("The broker sign-in page couldn't be opened. Please try again.")
    return url


def disconnect(user_id: int, http=None) -> None:
    """Delete the SnapTrade user (every connection with it), then our copy."""
    from sqlalchemy import delete

    from utils import db
    cred = None
    try:
        cred = _credentials(user_id)
    except BrokerError:
        pass                              # unreadable: still remove our copy
    if cred:
        _call("DELETE", "/snapTrade/deleteUser", params={"userId": cred["userId"]}, http=http)
    with db.engine.begin() as conn:
        conn.execute(delete(db.broker_users).where(db.broker_users.c.user_id == int(user_id)))


# ── reading ─────────────────────────────────────────────────────────────────

def _num(v) -> Optional[float]:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def accounts(user_id: int, http=None) -> List[dict]:
    """[{id, name, broker, paper, can_trade, disabled}] for open investment accounts."""
    cred = _credentials(user_id)
    if not cred:
        return []
    links = {a.get("id"): a for a in _call("GET", "/authorizations", params=cred, http=http) or []}
    out = []
    for a in _call("GET", "/accounts", params=cred, http=http) or []:
        if a.get("status") in ("closed", "archived") or a.get("account_category") not in (None, "INVESTMENT"):
            continue
        link = links.get(a.get("brokerage_authorization")) or {}
        out.append({"id": a["id"], "name": a.get("name") or "Account", "broker": a.get("institution_name") or "Broker",
                    "paper": bool(a.get("is_paper")), "can_trade": link.get("type") == "trade" and not link.get("disabled"),
                    "disabled": bool(link.get("disabled"))})
    return out


def parse_positions(payload: Any) -> tuple:
    """(positions, left_out). Long U.S.-dollar securities only; the rest is named, not dropped quietly."""
    keep: Dict[str, dict] = {}
    left: List[str] = []
    for p in (payload or {}).get("results") or []:
        ins = p.get("instrument") or {}
        sym = str(ins.get("raw_symbol") or ins.get("symbol") or "").upper().strip()
        units, price = _num(p.get("units")), _num(p.get("price"))
        if p.get("cash_equivalent"):
            continue                       # already inside the cash balance
        ok = (ins.get("kind") in SECURITY_KINDS and sym and units and units > 0
              and (p.get("currency") or ins.get("currency") or "USD") == "USD")
        if not ok:
            left.append(sym or str(ins.get("description") or ins.get("kind") or "unknown"))
            continue
        t = sym.replace(".", "-")          # BRK.B at a broker is BRK-B at Yahoo
        cost = _num(p.get("cost_basis"))
        row = {"ticker": t, "shares": units, "price": price, "cost_basis": cost if cost and cost > 0 else None,
               "name": ins.get("description") or "", "is_fund": ins.get("kind") in FUND_KINDS, "symbol_id": ins.get("id")}
        if t in keep:                      # two lots of one holding
            o = keep[t]
            n = o["shares"] + units
            both = o["cost_basis"] and row["cost_basis"]
            o["cost_basis"] = (o["cost_basis"] * o["shares"] + row["cost_basis"] * units) / n if both else None
            o["shares"] = n
        else:
            keep[t] = row
    return list(keep.values()), left


def holdings(user_id: int, account_id: str, http=None) -> dict:
    """{"positions", "cash", "left_out"} for one account."""
    cred = _credentials(user_id)
    if not cred:
        raise BrokerError("No broker is connected.")
    acct = quote(str(account_id), safe="")
    pos, left = parse_positions(_call("GET", f"/accounts/{acct}/positions/all", params=cred, http=http))
    cash = 0.0
    for b in _call("GET", f"/accounts/{acct}/balances", params=cred, http=http) or []:
        if ((b.get("currency") or {}).get("code") or "USD") == "USD":
            cash += _num(b.get("cash")) or 0.0
    return {"positions": pos, "cash": cash, "left_out": left}


# ── orders ──────────────────────────────────────────────────────────────────

def check_order(position: dict, shares: float, order_type: str, price: Optional[float]) -> Optional[str]:
    """Why this order may not be sent, or None. Runs before every preview."""
    n, held = _num(shares), _num(position.get("shares"))
    if not position.get("symbol_id"):
        return "Only a holding read from your broker can be traded here."
    if n is None or n <= 0:
        return "Enter how many shares to sell."
    if held is None or n > held + 1e-6:
        return f"You hold {held or 0:g} shares. This page can't sell more than you hold."
    if order_type not in ORDER_TYPES:
        return "That order type isn't supported here."
    if order_type != "Market":
        p, last = _num(price), _num(position.get("price"))
        if p is None or p <= 0:
            return f"Enter a {order_type.lower()} price."
        if order_type == "Stop" and last and p >= last:
            return "A protective stop has to be below the current price."
    return None


def preview(user_id: int, account_id: str, position: dict, shares: float, order_type: str = "Market",
            price: Optional[float] = None, http=None) -> dict:
    """Ask the broker what this order would do. Places nothing."""
    problem = check_order(position, shares, order_type, price)
    if problem:
        raise BrokerError(problem)
    cred = _credentials(user_id)
    if not cred:
        raise BrokerError("No broker is connected.")
    body = {"account_id": account_id, "action": "SELL", "universal_symbol_id": position["symbol_id"],
            "order_type": order_type, "time_in_force": "GTC" if order_type == "Stop" else "Day", "units": float(shares)}
    if order_type == "Limit":
        body["price"] = round(float(price), 2)
    if order_type == "Stop":
        body["stop"] = round(float(price), 2)
    d = _call("POST", "/trade/impact", params=cred, body=body, http=http) or {}
    trade_id = (d.get("trade") or {}).get("id")
    if not trade_id:
        raise BrokerError("Your broker didn't accept that order for preview.")
    imp = (d.get("trade_impacts") or [{}])[0] or {}
    return {"trade_id": trade_id, "ticker": position["ticker"], "shares": float(shares), "order_type": order_type,
            "price": body.get("price") or body.get("stop"), "time_in_force": body["time_in_force"],
            "commission": _num(imp.get("estimated_commission")), "cash_after": _num(imp.get("remaining_cash")),
            "account_id": account_id, "at": time.time()}


def place(user_id: int, ticket: dict, http=None) -> dict:
    """Send a previewed order. Call only from the reader's own confirm click."""
    if time.time() - float(ticket.get("at") or 0) > 290:
        raise BrokerError("That preview has expired. Preview the order again.")
    cred = _credentials(user_id)
    if not cred:
        raise BrokerError("No broker is connected.")
    # Logged before it is sent: if this process dies mid-request there is a record.
    row = _log(user_id, ticket)
    try:
        d = _call("POST", f"/trade/{quote(str(ticket['trade_id']), safe='')}", params=cred,
                  body={"wait_to_confirm": True}, http=http) or {}
    except BrokerError as exc:
        # Only a 4xx proves nothing was placed. Silence and a 5xx do not.
        if exc.refused:
            _log_result(row, "REJECTED", None)
            raise
        _log_result(row, "UNKNOWN", None)
        raise OrderUnknown("We didn't hear back, so this order may have gone through. Check your broker before "
                           "sending it again.") from None
    status = str(d.get("status") or "SENT")
    _log_result(row, status, d.get("brokerage_order_id"))
    return {"status": status, "ref": d.get("brokerage_order_id")}


def _log(user_id: int, t: dict) -> int:
    from utils import db
    with db.engine.begin() as conn:
        return conn.execute(db.broker_orders.insert().values(
            user_id=int(user_id), account_id=str(t["account_id"]), ticker=t["ticker"], side="SELL", units=t["shares"],
            order_type=t["order_type"], price=t.get("price"), status="SENDING",
            created_at=datetime.now(timezone.utc).isoformat(timespec="seconds"))).inserted_primary_key[0]


def _log_result(row_id: int, status: str, ref) -> None:
    from utils import db
    try:
        with db.engine.begin() as conn:
            conn.execute(db.broker_orders.update().where(db.broker_orders.c.id == row_id)
                         .values(status=status[:32], broker_ref=str(ref)[:128] if ref else None))
    except Exception:
        pass
