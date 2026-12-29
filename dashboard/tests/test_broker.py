"""Broker connections: signed like the official SDK, encrypted, and unable to
sell what the reader does not hold or to send an order twice."""

from __future__ import annotations

import json
import time

import pytest
from cryptography.fernet import Fernet

from utils import broker as b


SDK_SIG = "RKKVQIAIKj++cc4KQ5TU9rQPZ+HNixVxcHEwODJSAJY="
SDK_SIG_EMPTY = "+/zLPqp9X5A2F/r9WYqXQg8MvqMlRusPmlfV6h2LXjA="


class Resp:
    def __init__(self, code=200, body=None):
        self.status_code, self._b = code, body

    def json(self):
        if self._b is None:
            raise ValueError
        return self._b


@pytest.fixture
def env(monkeypatch, tmp_path):
    from sqlalchemy import create_engine

    from utils import db
    monkeypatch.setenv("SNAPTRADE_CLIENT_ID", "CID")
    monkeypatch.setenv("SNAPTRADE_CONSUMER_KEY", "ckey")
    monkeypatch.setenv("BROKER_ENCRYPTION_KEY", Fernet.generate_key().decode())
    e = create_engine(f"sqlite:///{tmp_path}/t.db")
    db.metadata.create_all(e)
    monkeypatch.setattr(db, "engine", e)
    return e


def server(routes, log=None):
    def http(method, url, headers, data):
        path = url.split("snaptrade.com", 1)[1].split("?")[0]
        if log is not None:
            log.append((method, path, url, json.loads(data) if data else None, headers))
        r = routes[path]
        if isinstance(r, Exception):
            raise r
        return r
    return http


REG = {"/snapTrade/registerUser": Resp(200, {"userId": "ua-x", "userSecret": "s3cret"}),
       "/snapTrade/login": Resp(200, {"redirectURI": "https://app.snaptrade.com/x"})}
HOLD = {"ticker": "NVDA", "shares": 10.0, "price": 100.0, "symbol_id": "uuid-nvda"}


def test_the_signature_matches_the_official_sdk():
    """Expected value computed with snaptrade-python-sdk 13.5.10's compute_request_signature."""
    assert b.sign("/snapTrade/registerUser", "clientId=CID&timestamp=1700000000", {"userId": "ua-1"}, "ckey") == SDK_SIG
    assert b.sign("/accounts", "clientId=CID&timestamp=1700000000", {}, "ckey") == SDK_SIG_EMPTY


def test_the_secret_is_stored_encrypted_and_reused(env):
    log = []
    assert b.connect_url(1, "https://app/desk", http=server(REG, log)).startswith("https://")
    b.connect_url(1, "https://app/desk", http=server(REG, log))
    assert [x[1] for x in log].count("/snapTrade/registerUser") == 1
    with env.connect() as c:
        raw = c.exec_driver_sql("select secret_enc, snap_user from broker_users").first()
    assert "s3cret" not in raw[0] and b._credentials(1)["userSecret"] == "s3cret"


def test_a_network_error_never_leaks_the_url(env):
    b.connect_url(1, "https://app/desk", http=server(REG))
    http = server({"/authorizations": RuntimeError("https://x?userSecret=s3cret")})
    with pytest.raises(b.BrokerError) as e:
        b.accounts(1, http=http)
    assert "s3cret" not in str(e.value) and e.value.__cause__ is None and e.value.__suppress_context__


@pytest.mark.parametrize("held,shares,kind,price,ok", [
    (10, 10, "Market", None, True), (10, 10.5, "Market", None, False), (10, 0, "Market", None, False),
    (10, -5, "Market", None, False), (10, 5, "Stop", 90, True), (10, 5, "Stop", 100, False), (10, 5, "Limit", None, False),
    (10, 5, "Limit", 120, True), (10, 5, "Trailing", 90, False), (10, float("nan"), "Market", None, False)])
def test_only_a_sale_of_held_shares_can_leave(held, shares, kind, price, ok):
    assert (b.check_order({**HOLD, "shares": held}, shares, kind, price) is None) is ok
    assert b.check_order({**HOLD, "symbol_id": None}, 1, "Market", None)


def test_a_refused_order_never_reaches_the_network(env):
    log = []
    with pytest.raises(b.BrokerError):
        b.preview(1, "acct", HOLD, 11, http=server({}, log))
    assert log == []


IMPACT = {"/trade/impact": Resp(200, {"trade": {"id": "T1"}, "trade_impacts": [{"estimated_commission": 0, "remaining_cash": 500.5}]})}


def _ticket(kind="Market", price=None, log=None):
    b.connect_url(1, "https://app/desk", http=server(REG))
    return b.preview(1, "acct", HOLD, 4, kind, price, http=server(IMPACT, log))


def test_preview_then_place(env):
    log = []
    t = _ticket("Stop", 90, log)
    body = log[0][3]
    assert (body["action"], body["units"], body["stop"], body["time_in_force"]) == ("SELL", 4.0, 90, "GTC") and "price" not in body
    assert t["cash_after"] == 500.5
    r = b.place(1, t, http=server({"/trade/T1": Resp(200, {"status": "PENDING", "brokerage_order_id": "B9"})}))
    assert r == {"status": "PENDING", "ref": "B9"}
    with env.connect() as c:
        assert c.exec_driver_sql("select status, broker_ref, units from broker_orders").first() == ("PENDING", "B9", 4.0)


@pytest.mark.parametrize("answer,status,unknown", [
    (Resp(400, {"detail": "Market closed"}), "REJECTED", False), (Resp(503), "UNKNOWN", True),
    (TimeoutError(), "UNKNOWN", True)])
def test_silence_is_not_a_rejection(env, answer, status, unknown):
    t = _ticket()
    with pytest.raises(b.BrokerError) as e:
        b.place(1, t, http=server({"/trade/T1": answer}))
    assert isinstance(e.value, b.OrderUnknown) is unknown
    with env.connect() as c:
        assert c.exec_driver_sql("select status from broker_orders").scalar() == status


def test_a_stale_preview_is_not_sent(env):
    t = {**_ticket(), "at": time.time() - 400}
    log = []
    with pytest.raises(b.BrokerError):
        b.place(1, t, http=server({}, log))
    assert log == []


def test_positions_keep_long_dollar_securities_and_name_the_rest():
    ins = lambda k, s, **x: {"kind": k, "id": "u-" + s, "raw_symbol": s, "symbol": s, **x}
    rows, left = b.parse_positions({"results": [
        {"instrument": ins("stock", "BRK.B"), "units": "2", "price": "400", "cost_basis": "300", "currency": "USD"},
        {"instrument": ins("etf", "VOO"), "units": "1", "price": "500", "currency": "USD"},
        {"instrument": ins("stock", "VOO2"), "units": "1", "price": "10", "cost_basis": "10"},
        {"instrument": ins("stock", "VOO2"), "units": "3", "price": "10", "cost_basis": "20"},
        {"instrument": ins("stock", "SHRT"), "units": "-5", "price": "10"},
        {"instrument": ins("option", "NVDA 100C"), "units": "1", "price": "3"},
        {"instrument": ins("stock", "SHOP"), "units": "1", "price": "10", "currency": "CAD"},
        {"instrument": ins("mutualfund", "SPAXX"), "units": "100", "price": "1", "cash_equivalent": True}]})
    by = {r["ticker"]: r for r in rows}
    assert set(by) == {"BRK-B", "VOO", "VOO2"} and by["VOO"]["is_fund"] and by["VOO"]["cost_basis"] is None
    assert by["VOO2"]["shares"] == 4 and by["VOO2"]["cost_basis"] == pytest.approx(17.5)
    assert left == ["SHRT", "NVDA 100C", "SHOP"]


def test_disconnect_deletes_both_copies(env):
    b.connect_url(1, "https://app/desk", http=server(REG))
    log = []
    b.disconnect(1, http=server({"/snapTrade/deleteUser": Resp(200, {})}, log))
    assert log[0][0] == "DELETE" and not b.is_registered(1)


def test_it_is_off_until_every_key_is_set(monkeypatch):
    for k in ("SNAPTRADE_CLIENT_ID", "SNAPTRADE_CONSUMER_KEY", "BROKER_ENCRYPTION_KEY"):
        monkeypatch.delenv(k, raising=False)
    assert not b.configured()
