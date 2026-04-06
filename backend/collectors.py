"""
collectors.py — Exchange WebSocket collectors  (websockets >= 14 compatible)
=============================================================================
CoinbaseCollector  — Advanced Trade WS, level2 + trades
KrakenCollector    — WS v2, book + trades
OKXCollector       — WS v5 public, books + trades
  (replaces Binance — Binance.com is geo-blocked in the US via HTTP 451,
   and Binance.US also blocks many residential/cloud US IPs)

Coinbase fix: max_size=None removes the default 1 MiB cap.
  The level2 channel sends full snapshots up to ~5 MB on reconnect.

IMPORTANT: If you see the old errors, delete __pycache__ and .pyc files:
  find . -name "*.pyc" -delete && find . -name "__pycache__" -type d -exec rm -rf {} +
"""

from __future__ import annotations
import asyncio
import json
import logging
import time
from typing import Callable, Awaitable

import websockets

from events import CanonicalEvent
from exchange_messages import parse_coinbase, parse_kraken, parse_okx

log = logging.getLogger("velithm.collectors")

EventHandler = Callable[[CanonicalEvent], Awaitable[None]]

RECONNECT_DELAY = 5


# ── Base ────────────────────────────────────────────────────────────────────

class BaseCollector:
    name: str = "base"

    def __init__(self, symbols: list[str], handler: EventHandler):
        self.symbols         = symbols
        self.handler         = handler
        self._running        = False
        self._task: asyncio.Task | None = None
        self.reconnect_count = 0
        self.last_message_ts = 0.0
        self.message_count   = 0

    async def start(self):
        self._running = True
        self._task    = asyncio.create_task(self._run_with_reconnect())
        log.info("%s collector started for %s", self.name, self.symbols)

    async def stop(self):
        self._running = False
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
        log.info("%s collector stopped", self.name)

    async def restart(self):
        await self.stop()
        await asyncio.sleep(1)
        await self.start()

    async def _run_with_reconnect(self):
        while self._running:
            try:
                await self._run()
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                self.reconnect_count += 1
                log.warning(
                    "%s disconnected (%s) — reconnect #%d in %ds",
                    self.name, exc, self.reconnect_count, RECONNECT_DELAY,
                )
                await asyncio.sleep(RECONNECT_DELAY)

    async def _run(self):
        raise NotImplementedError

    def health(self) -> dict:
        staleness = time.time() - self.last_message_ts if self.last_message_ts else None
        return {
            "collector":            self.name,
            "running":              self._running,
            "message_count":        self.message_count,
            "reconnect_count":      self.reconnect_count,
            "last_message_sec_ago": round(staleness, 1) if staleness else None,
        }


# ── Coinbase Advanced Trade WS ──────────────────────────────────────────────
# max_size=None — level2 snapshots can be 2-6 MB, default limit is 1 MB

class CoinbaseCollector(BaseCollector):
    name   = "coinbase"
    WS_URL = "wss://advanced-trade-ws.coinbase.com"

    async def _run(self):
        async with websockets.connect(
            self.WS_URL,
            ping_interval=20,
            max_size=None,
        ) as ws:
            log.info("Coinbase connected")
            for channel in ("level2", "market_trades", "heartbeats"):
                await ws.send(json.dumps({
                    "type":        "subscribe",
                    "product_ids": self.symbols,
                    "channel":     channel,
                }))

            async for raw in ws:
                if not self._running:
                    break
                try:
                    event = parse_coinbase(json.loads(raw))
                    if event:
                        self.last_message_ts = time.time()
                        self.message_count  += 1
                        await self.handler(event)
                except Exception as exc:
                    log.debug("Coinbase parse error: %s", exc)


# ── Kraken WS v2 ────────────────────────────────────────────────────────────

class KrakenCollector(BaseCollector):
    name   = "kraken"
    WS_URL = "wss://ws.kraken.com/v2"

    _SYMBOL_MAP = {
        "BTC-USD": "XBT/USD",
        "ETH-USD": "ETH/USD",
        "SOL-USD": "SOL/USD",
    }

    def _kraken_symbols(self):
        return [self._SYMBOL_MAP.get(s, s) for s in self.symbols]

    async def _run(self):
        async with websockets.connect(
            self.WS_URL,
            ping_interval=20,
            max_size=None,
        ) as ws:
            log.info("Kraken connected")
            syms = self._kraken_symbols()
            await ws.send(json.dumps({"method": "subscribe", "params": {"channel": "book",      "symbol": syms, "depth": 10}}))
            await ws.send(json.dumps({"method": "subscribe", "params": {"channel": "trade",     "symbol": syms}}))
            await ws.send(json.dumps({"method": "subscribe", "params": {"channel": "heartbeat"}}))

            async for raw in ws:
                if not self._running:
                    break
                try:
                    event = parse_kraken(json.loads(raw))
                    if event:
                        self.last_message_ts = time.time()
                        self.message_count  += 1
                        await self.handler(event)
                except Exception as exc:
                    log.debug("Kraken parse error: %s", exc)


# ── OKX WS v5 (replaces Binance — works from US IPs) ───────────────────────
# Public market data, no auth required.
# Symbols: BTC-USDT, ETH-USDT, SOL-USDT  (OKX uses USDT pairs)

class OKXCollector(BaseCollector):
    name   = "okx"
    WS_URL = "wss://ws.okx.com:8443/ws/v5/public"

    _SYMBOL_MAP = {
        "BTC-USD": "BTC-USDT",
        "ETH-USD": "ETH-USDT",
        "SOL-USD": "SOL-USDT",
    }

    def _okx_symbols(self):
        return [self._SYMBOL_MAP.get(s, s) for s in self.symbols]

    async def _run(self):
        async with websockets.connect(
            self.WS_URL,
            ping_interval=20,
            max_size=None,
        ) as ws:
            log.info("OKX connected")
            syms = self._okx_symbols()

            # Subscribe to order book (books5 = top 5 levels, very low latency)
            await ws.send(json.dumps({
                "op":   "subscribe",
                "args": [{"channel": "books5", "instId": s} for s in syms],
            }))
            # Subscribe to trades
            await ws.send(json.dumps({
                "op":   "subscribe",
                "args": [{"channel": "trades", "instId": s} for s in syms],
            }))

            # OKX requires a pong response to ping
            async def _pong_task():
                while self._running:
                    await asyncio.sleep(25)
                    try:
                        await ws.send("pong")
                    except Exception:
                        break

            pong = asyncio.create_task(_pong_task())
            try:
                async for raw in ws:
                    if not self._running:
                        break
                    if raw == "ping":
                        await ws.send("pong")
                        continue
                    try:
                        event = parse_okx(json.loads(raw))
                        if event:
                            self.last_message_ts = time.time()
                            self.message_count  += 1
                            await self.handler(event)
                    except Exception as exc:
                        log.debug("OKX parse error: %s", exc)
            finally:
                pong.cancel()


# Alias so main.py can still import BinanceCollector name if needed
BinanceCollector = OKXCollector
