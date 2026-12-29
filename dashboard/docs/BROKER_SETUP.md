# Switching on broker connections (SnapTrade)

The code is live but dormant: without these keys the Desk says connections are being switched on, and no page sells them.

1. Create a SnapTrade **commercial** account (snaptrade.com, dashboard sign-up). The free Build plan covers up to 5
   connections for testing. Launch pricing with trading was $2 per connected user a month when checked on 2026-12-28.
2. Render, **unstructured-alpha** service, Environment, add:
   * `SNAPTRADE_CLIENT_ID` and `SNAPTRADE_CONSUMER_KEY` (from the SnapTrade dashboard)
   * `BROKER_ENCRYPTION_KEY`: run `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`
     and paste the result. Keep a copy: losing it means every user reconnects.
3. Connect an Alpaca **paper** account from the Desk as an admin and check: sync, preview, send, and a stop order.
4. Then set `BROKER_LIVE = true` in `unstructured-alpha-web/app/Landing.tsx`. The app's own pages switch themselves.

## What it can and cannot do
Sells and protective stops on shares already held. No buys, options or shorts (`utils/broker.py` `check_order`). Every order
is previewed, then sent by the reader's own click, once. A timeout is "unknown", never retried.

## Before charging for it: ask a securities lawyer
The Desk applies limits a person chooses and never picks a security, which is the line it was designed around. Whether that,
the starting presets, and order routing together need adviser or broker-dealer registration is a legal question this repo
cannot answer. Yahoo Finance's terms for commercial display are the other open item (DATA_SOURCES).
