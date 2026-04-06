"""
exchange_messages.py — Raw exchange message parsers
====================================================
Parsers for Coinbase, Kraken, and OKX (replaces Binance).
"""

from __future__ import annotations
import time
from typing import Optional
from events import CanonicalBookUpdate, CanonicalTrade, CanonicalHeartbeat, CanonicalEvent


# ── Symbol normalisation ─────────────────────────────────────────────────────

def _norm_coinbase(raw: str) -> str:
    return raw.upper()  # already BTC-USD

def _norm_kraken(raw: str) -> str:
    mapping = {"XBT/USD": "BTC-USD", "ETH/USD": "ETH-USD", "SOL/USD": "SOL-USD"}
    return mapping.get(raw.upper(), raw.upper().replace("/", "-"))

def _norm_okx(raw: str) -> str:
    # OKX uses BTC-USDT → normalise to BTC-USD
    mapping = {"BTC-USDT": "BTC-USD", "ETH-USDT": "ETH-USD", "SOL-USDT": "SOL-USD"}
    return mapping.get(raw.upper(), raw.upper().replace("-USDT", "-USD"))


# ── Coinbase Advanced Trade WS ───────────────────────────────────────────────

def parse_coinbase(msg: dict) -> Optional[CanonicalEvent]:
    channel = msg.get("channel", "")
    events  = msg.get("events", [])
    ts      = time.time()

    if channel == "level2":
        for ev in events:
            ev_type = ev.get("type", "")
            bids, asks = [], []
            for u in ev.get("updates", []):
                side  = u.get("side", "")
                price = float(u.get("price_level", 0))
                qty   = float(u.get("new_quantity", 0))
                if side == "bid":
                    bids.append((price, qty))
                elif side == "offer":
                    asks.append((price, qty))
            if bids or asks:
                return CanonicalBookUpdate(
                    exchange="coinbase",
                    symbol=_norm_coinbase(ev.get("product_id", "")),
                    bids=bids, asks=asks,
                    is_snapshot=(ev_type == "snapshot"),
                    timestamp=ts,
                )

    elif channel == "market_trades":
        for ev in events:
            for trade in ev.get("trades", []):
                return CanonicalTrade(
                    exchange="coinbase",
                    symbol=_norm_coinbase(trade.get("product_id", "")),
                    price=float(trade.get("price", 0)),
                    qty=float(trade.get("size", 0)),
                    side="buy" if trade.get("side", "").lower() == "buy" else "sell",
                    trade_id=str(trade.get("trade_id", "")),
                    timestamp=ts,
                )

    elif channel == "heartbeats":
        return CanonicalHeartbeat(exchange="coinbase", timestamp=ts)

    return None


# ── Kraken WS v2 ─────────────────────────────────────────────────────────────

def parse_kraken(msg: dict) -> Optional[CanonicalEvent]:
    ts      = time.time()
    channel = msg.get("channel", "")

    if channel == "book":
        msg_type = msg.get("type", "update")
        for data in msg.get("data", []):
            symbol = _norm_kraken(data.get("symbol", ""))
            bids = [(float(b["price"]), float(b["qty"])) for b in data.get("bids", [])]
            asks = [(float(a["price"]), float(a["qty"])) for a in data.get("asks", [])]
            if bids or asks:
                return CanonicalBookUpdate(
                    exchange="kraken",
                    symbol=symbol,
                    bids=bids, asks=asks,
                    is_snapshot=(msg_type == "snapshot"),
                    sequence=data.get("seq"),
                    timestamp=ts,
                )

    elif channel == "trade":
        for trade in msg.get("data", []):
            return CanonicalTrade(
                exchange="kraken",
                symbol=_norm_kraken(trade.get("symbol", "")),
                price=float(trade.get("price", 0)),
                qty=float(trade.get("qty", 0)),
                side="buy" if trade.get("side", "").lower() == "buy" else "sell",
                trade_id=str(trade.get("trade_id", "")),
                timestamp=ts,
            )

    elif channel == "heartbeat":
        return CanonicalHeartbeat(exchange="kraken", timestamp=ts)

    return None


# ── OKX WS v5 ────────────────────────────────────────────────────────────────

def parse_okx(msg: dict) -> Optional[CanonicalEvent]:
    ts      = time.time()
    action  = msg.get("action", "")
    arg     = msg.get("arg", {})
    channel = arg.get("channel", "")
    data    = msg.get("data", [])

    if channel == "books5" and data:
        d      = data[0]
        symbol = _norm_okx(arg.get("instId", ""))
        bids   = [(float(b[0]), float(b[1])) for b in d.get("bids", [])]
        asks   = [(float(a[0]), float(a[1])) for a in d.get("asks", [])]
        if bids or asks:
            return CanonicalBookUpdate(
                exchange="okx",
                symbol=symbol,
                bids=bids, asks=asks,
                is_snapshot=(action == "snapshot"),
                timestamp=ts,
            )

    elif channel == "trades" and data:
        d = data[0]
        return CanonicalTrade(
            exchange="okx",
            symbol=_norm_okx(d.get("instId", "")),
            price=float(d.get("px", 0)),
            qty=float(d.get("sz", 0)),
            side="buy" if d.get("side", "").lower() == "buy" else "sell",
            trade_id=str(d.get("tradeId", "")),
            timestamp=ts,
        )

    return None


# Keep parse_binance as alias so any other code importing it doesn't break
parse_binance = parse_okx
