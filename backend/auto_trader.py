"""
auto_trader.py — Velithm Auto Paper Trading Signal Engine
===========================================================
Reads live arbitrage and spread signals from your existing backend
and automatically fires paper orders when opportunities exceed thresholds.

How it works:
  1. Every SCAN_INTERVAL seconds, scan BookRegistry for:
       - Cross-exchange arbitrage: spread > ARB_MIN_BPS
       - Single-exchange spread compression: spread < TIGHT_SPREAD_BPS (liquidity signal)
  2. For each qualifying signal, call PaperPortfolio.execute() to simulate a fill
  3. Enforce per-symbol cooldowns and max-notional limits to prevent runaway trading

Configuration (via env vars or edit constants below):
  PAPER_SCAN_INTERVAL     float  seconds between scans       (default 5)
  PAPER_ARB_MIN_BPS       float  min arb edge to trade        (default 8)
  PAPER_TIGHT_SPREAD_BPS  float  max spread for liquidity buy (default 3)
  PAPER_MAX_NOTIONAL      float  max USDC per trade           (default 500)
  PAPER_COOLDOWN_SEC      float  per-symbol cooldown seconds  (default 30)
  PAPER_ENABLED           bool   master switch                (default true)
"""

from __future__ import annotations

import asyncio
import logging
import os
import time
from typing import Optional

from paper_trading import PaperPortfolio

log = logging.getLogger("velithm.auto_trader")

# ── Configuration ────────────────────────────────────────────────────────────

SCAN_INTERVAL     = float(os.getenv("PAPER_SCAN_INTERVAL", "5"))
ARB_MIN_BPS       = float(os.getenv("PAPER_ARB_MIN_BPS", "8"))
TIGHT_SPREAD_BPS  = float(os.getenv("PAPER_TIGHT_SPREAD_BPS", "3"))
MAX_NOTIONAL      = float(os.getenv("PAPER_MAX_NOTIONAL", "500"))
COOLDOWN_SEC      = float(os.getenv("PAPER_COOLDOWN_SEC", "30"))
PAPER_ENABLED     = os.getenv("PAPER_ENABLED", "true").lower() == "true"

# Minimum balance to keep in reserve (don't trade below this)
BALANCE_RESERVE   = 500.0

# ── Auto trader class ────────────────────────────────────────────────────────

class AutoTrader:
    """
    Background async task that continuously scans market signals
    and fires paper trades automatically.
    """

    def __init__(
        self,
        portfolio: PaperPortfolio,
        book_registry,
        symbols: list[str],
        exchanges: list[str] = None,
    ):
        self.portfolio = portfolio
        self.registry = book_registry
        self.symbols = symbols
        self.exchanges = exchanges or ["coinbase", "kraken", "binance"]
        self._cooldowns: dict[str, float] = {}  # symbol -> last_trade_time
        self._running = False
        self._task: Optional[asyncio.Task] = None
        self.stats = {
            "scans": 0,
            "arb_signals": 0,
            "spread_signals": 0,
            "trades_executed": 0,
            "trades_rejected": 0,
            "errors": 0,
        }

    # ── Lifecycle ────────────────────────────────────────────────────────────

    async def start(self):
        if not PAPER_ENABLED:
            log.info("AutoTrader disabled via PAPER_ENABLED=false")
            return
        self._running = True
        self._task = asyncio.create_task(self._scan_loop())
        log.info(
            "AutoTrader started | scan=%.1fs arb_min=%.1fbps tight=%.1fbps "
            "max_notional=$%.0f cooldown=%.0fs",
            SCAN_INTERVAL, ARB_MIN_BPS, TIGHT_SPREAD_BPS, MAX_NOTIONAL, COOLDOWN_SEC
        )

    async def stop(self):
        self._running = False
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
        log.info("AutoTrader stopped | stats=%s", self.stats)

    # ── Main scan loop ───────────────────────────────────────────────────────

    async def _scan_loop(self):
        while self._running:
            try:
                await self._scan_once()
            except Exception as exc:
                self.stats["errors"] += 1
                log.error("AutoTrader scan error: %s", exc)
            await asyncio.sleep(SCAN_INTERVAL)

    async def _scan_once(self):
        self.stats["scans"] += 1
        balance = await self.portfolio.get_balance()
        if balance < BALANCE_RESERVE:
            log.debug("Balance %.2f below reserve — skipping scan", balance)
            return

        for symbol in self.symbols:
            await self._check_arbitrage(symbol, balance)
            await self._check_spread_signal(symbol, balance)

    # ── Arbitrage signal ─────────────────────────────────────────────────────

    async def _check_arbitrage(self, symbol: str, balance: float):
        """
        Cross-exchange arbitrage: buy on cheapest exchange, sell on most expensive.
        In paper mode we simulate the buy leg only (no short selling in v1).
        """
        books = self._get_all_books(symbol)
        if len(books) < 2:
            return

        asks = {}  # exchange -> best_ask
        bids = {}  # exchange -> best_bid

        for exchange, book in books.items():
            try:
                ba = book.best_ask()
                bb = book.best_bid()
                if ba is not None:
                    asks[exchange] = ba
                if bb is not None:
                    bids[exchange] = bb
            except Exception:
                continue

        if len(asks) < 2 or len(bids) < 2:
            return

        cheapest_ex   = min(asks, key=asks.get)
        expensive_ex  = max(bids, key=bids.get)

        if cheapest_ex == expensive_ex:
            return

        buy_price  = asks[cheapest_ex]
        sell_price = bids[expensive_ex]

        if sell_price <= buy_price:
            return

        edge_bps = ((sell_price - buy_price) / buy_price) * 10_000.0

        if edge_bps < ARB_MIN_BPS:
            return

        self.stats["arb_signals"] += 1
        log.info(
            "ARB SIGNAL %s | buy %s @%.4f sell %s @%.4f | edge=%.2f bps",
            symbol, cheapest_ex, buy_price, expensive_ex, sell_price, edge_bps
        )

        # Check cooldown
        if self._is_on_cooldown(symbol):
            return

        # Size the trade
        notional = min(MAX_NOTIONAL, balance - BALANCE_RESERVE)
        if notional <= 0:
            return
        qty = notional / buy_price

        await self._fire_trade(
            symbol=symbol,
            exchange=cheapest_ex,
            side="buy",
            qty=qty,
            mid_price=(buy_price + sell_price) / 2.0,
            slippage_bps=edge_bps / 2.0,
            signal="arbitrage",
        )

    # ── Tight-spread / liquidity signal ─────────────────────────────────────

    async def _check_spread_signal(self, symbol: str, balance: float):
        """
        When spread on any venue is extremely tight (< TIGHT_SPREAD_BPS),
        interpret as high-liquidity / directional confidence and enter a position.
        """
        books = self._get_all_books(symbol)
        positions = await self.portfolio.get_positions()

        # Only buy if we don't already hold this symbol
        if symbol in positions:
            return

        for exchange, book in books.items():
            try:
                ba = book.best_ask()
                bb = book.best_bid()
                if ba is None or bb is None:
                    continue
                mid = (ba + bb) / 2.0
                spread_bps = ((ba - bb) / mid) * 10_000.0

                if spread_bps > TIGHT_SPREAD_BPS:
                    continue

                self.stats["spread_signals"] += 1
                log.info(
                    "SPREAD SIGNAL %s/%s | spread=%.2f bps (threshold=%.1f)",
                    symbol, exchange, spread_bps, TIGHT_SPREAD_BPS
                )

                if self._is_on_cooldown(symbol):
                    return

                notional = min(MAX_NOTIONAL / 2.0, balance - BALANCE_RESERVE)
                if notional <= 0:
                    return
                qty = notional / mid

                await self._fire_trade(
                    symbol=symbol,
                    exchange=exchange,
                    side="buy",
                    qty=qty,
                    mid_price=mid,
                    slippage_bps=spread_bps / 2.0 + 1.0,
                    signal="spread",
                )
                return  # one signal per symbol per scan

            except Exception as exc:
                log.debug("Spread check error %s/%s: %s", symbol, exchange, exc)

    # ── Helpers ──────────────────────────────────────────────────────────────

    def _get_all_books(self, symbol: str) -> dict:
        books = {}
        for exchange in self.exchanges:
            try:
                book = self.registry.get_book(exchange, symbol)
                if book is not None:
                    books[exchange] = book
            except Exception:
                continue
        return books

    def _is_on_cooldown(self, symbol: str) -> bool:
        last = self._cooldowns.get(symbol, 0)
        if time.time() - last < COOLDOWN_SEC:
            log.debug("Cooldown active for %s (%.1fs remaining)", symbol, COOLDOWN_SEC - (time.time() - last))
            return True
        return False

    def _set_cooldown(self, symbol: str):
        self._cooldowns[symbol] = time.time()

    async def _fire_trade(
        self,
        symbol: str,
        exchange: str,
        side: str,
        qty: float,
        mid_price: float,
        slippage_bps: float,
        signal: str,
    ):
        try:
            order = await self.portfolio.execute(
                symbol=symbol,
                exchange=exchange,
                side=side,
                qty=qty,
                mid_price=mid_price,
                estimated_slippage_bps=slippage_bps,
                signal=signal,
            )
            self._set_cooldown(symbol)
            self.stats["trades_executed"] += 1
            log.info(
                "AUTO TRADE EXECUTED | %s %s %.6f %s @ %.4f [%s]",
                side.upper(), qty, symbol, exchange, order.fill_price, signal
            )
        except ValueError as exc:
            self.stats["trades_rejected"] += 1
            log.warning("Auto trade rejected for %s: %s", symbol, exc)
        except Exception as exc:
            self.stats["errors"] += 1
            log.error("Auto trade error for %s: %s", symbol, exc)

    # ── Status ───────────────────────────────────────────────────────────────

    def get_status(self) -> dict:
        return {
            "running": self._running,
            "enabled": PAPER_ENABLED,
            "config": {
                "scan_interval_sec": SCAN_INTERVAL,
                "arb_min_bps": ARB_MIN_BPS,
                "tight_spread_bps": TIGHT_SPREAD_BPS,
                "max_notional_usdc": MAX_NOTIONAL,
                "cooldown_sec": COOLDOWN_SEC,
                "balance_reserve_usdc": BALANCE_RESERVE,
            },
            "stats": self.stats,
        }
