"""
paper_trading.py — Velithm Paper Trading Engine
================================================
Core portfolio state, order simulation, and fill logic.
Uses slippage estimates derived from live BookRegistry depth
to produce realistic simulated fills.

Redis key layout:
  paper:balance          float  — USDC cash balance
  paper:positions        hash   — symbol -> JSON PositionState
  paper:orders           list   — JSON OrderRecord (newest first, capped at 500)
  paper:trade_count      int    — total fills executed
  paper:realized_pnl     float  — cumulative realized PnL in USDC
"""

from __future__ import annotations

import json
import time
import uuid
import logging
from dataclasses import dataclass, asdict, field
from typing import Optional

import redis.asyncio as aioredis

log = logging.getLogger("velithm.paper")

# ── Default starting balance ────────────────────────────────────────────────
DEFAULT_BALANCE_USDC = 10_000.0

# ── Order list cap in Redis ─────────────────────────────────────────────────
MAX_ORDERS_STORED = 500

# ── Taker fee assumption (basis points) ────────────────────────────────────
TAKER_FEE_BPS = 5  # 0.05%


# ───────────────────────────────────────────────────────────────────────────
# Data models
# ───────────────────────────────────────────────────────────────────────────

@dataclass
class OrderRecord:
    order_id: str
    symbol: str           # e.g. "BTC-USD"
    exchange: str         # exchange order was routed to
    side: str             # "buy" | "sell"
    qty: float            # base quantity
    requested_price: float
    fill_price: float
    slippage_bps: float
    fee_usdc: float
    notional: float       # fill_price * qty
    timestamp: float      # unix seconds
    signal: str           # "manual" | "arbitrage" | "spread"
    status: str = "filled"

    def to_dict(self) -> dict:
        return asdict(self)

    @staticmethod
    def from_dict(d: dict) -> "OrderRecord":
        return OrderRecord(**d)


@dataclass
class PositionState:
    symbol: str
    qty: float = 0.0          # positive = long, negative = short (not used in paper v1 — long only)
    avg_cost: float = 0.0     # average entry price in USDC
    unrealized_pnl: float = 0.0
    realized_pnl: float = 0.0
    exchange: str = ""

    def to_dict(self) -> dict:
        return asdict(self)

    @staticmethod
    def from_dict(d: dict) -> "PositionState":
        return PositionState(**d)


# ───────────────────────────────────────────────────────────────────────────
# PaperPortfolio
# ───────────────────────────────────────────────────────────────────────────

class PaperPortfolio:
    """
    All state lives in Redis so it survives backend restarts.
    Call `await PaperPortfolio.initialize(redis)` once at startup.
    """

    def __init__(self, redis: aioredis.Redis):
        self.redis = redis

    # ── Init ────────────────────────────────────────────────────────────────

    @classmethod
    async def initialize(cls, redis: aioredis.Redis) -> "PaperPortfolio":
        pp = cls(redis)
        # Seed balance only if not already present
        exists = await redis.exists("paper:balance")
        if not exists:
            await redis.set("paper:balance", DEFAULT_BALANCE_USDC)
            await redis.set("paper:trade_count", 0)
            await redis.set("paper:realized_pnl", 0.0)
            log.info("Paper portfolio initialized with %.2f USDC", DEFAULT_BALANCE_USDC)
        return pp

    # ── Balance ─────────────────────────────────────────────────────────────

    async def get_balance(self) -> float:
        val = await self.redis.get("paper:balance")
        return float(val) if val else DEFAULT_BALANCE_USDC

    async def _adjust_balance(self, delta: float):
        await self.redis.incrbyfloat("paper:balance", delta)

    # ── Positions ───────────────────────────────────────────────────────────

    async def get_positions(self) -> dict[str, PositionState]:
        raw = await self.redis.hgetall("paper:positions")
        return {
            k.decode() if isinstance(k, bytes) else k:
            PositionState.from_dict(json.loads(v))
            for k, v in raw.items()
        }

    async def _save_position(self, pos: PositionState):
        await self.redis.hset("paper:positions", pos.symbol, json.dumps(pos.to_dict()))

    async def _delete_position(self, symbol: str):
        await self.redis.hdel("paper:positions", symbol)

    # ── Orders ──────────────────────────────────────────────────────────────

    async def get_orders(self, limit: int = 100) -> list[OrderRecord]:
        raw = await self.redis.lrange("paper:orders", 0, limit - 1)
        return [OrderRecord.from_dict(json.loads(r)) for r in raw]

    async def _push_order(self, order: OrderRecord):
        await self.redis.lpush("paper:orders", json.dumps(order.to_dict()))
        await self.redis.ltrim("paper:orders", 0, MAX_ORDERS_STORED - 1)
        await self.redis.incr("paper:trade_count")

    # ── PnL ─────────────────────────────────────────────────────────────────

    async def get_realized_pnl(self) -> float:
        val = await self.redis.get("paper:realized_pnl")
        return float(val) if val else 0.0

    async def _add_realized_pnl(self, delta: float):
        await self.redis.incrbyfloat("paper:realized_pnl", delta)

    # ── Snapshot (for API) ──────────────────────────────────────────────────

    async def snapshot(self, current_prices: dict[str, float]) -> dict:
        balance = await self.get_balance()
        positions = await self.get_positions()
        realized_pnl = await self.get_realized_pnl()

        positions_out = []
        total_unrealized = 0.0
        for sym, pos in positions.items():
            mid = current_prices.get(sym, pos.avg_cost)
            pos.unrealized_pnl = (mid - pos.avg_cost) * pos.qty
            total_unrealized += pos.unrealized_pnl
            positions_out.append(pos.to_dict())

        trade_count_raw = await self.redis.get("paper:trade_count")
        trade_count = int(trade_count_raw) if trade_count_raw else 0

        return {
            "balance_usdc": round(balance, 4),
            "realized_pnl": round(realized_pnl, 4),
            "unrealized_pnl": round(total_unrealized, 4),
            "total_equity": round(balance + total_unrealized, 4),
            "trade_count": trade_count,
            "positions": positions_out,
        }

    # ── Reset ───────────────────────────────────────────────────────────────

    async def reset(self):
        await self.redis.set("paper:balance", DEFAULT_BALANCE_USDC)
        await self.redis.delete("paper:positions")
        await self.redis.delete("paper:orders")
        await self.redis.set("paper:trade_count", 0)
        await self.redis.set("paper:realized_pnl", 0.0)
        log.info("Paper portfolio reset to %.2f USDC", DEFAULT_BALANCE_USDC)

    # ── Execute ─────────────────────────────────────────────────────────────

    async def execute(
        self,
        symbol: str,
        exchange: str,
        side: str,
        qty: float,
        mid_price: float,
        estimated_slippage_bps: float,
        signal: str = "manual",
    ) -> OrderRecord:
        """
        Simulate a market order fill using mid_price + slippage model.
        Returns the filled OrderRecord.
        Raises ValueError if insufficient balance or invalid params.
        """
        if qty <= 0:
            raise ValueError("qty must be positive")
        if mid_price <= 0:
            raise ValueError("mid_price must be positive")
        if side not in ("buy", "sell"):
            raise ValueError("side must be 'buy' or 'sell'")

        # ── Compute fill price with slippage ────────────────────────────────
        # Buys fill slightly above mid; sells slightly below mid
        slip_factor = estimated_slippage_bps / 10_000.0
        if side == "buy":
            fill_price = mid_price * (1 + slip_factor)
        else:
            fill_price = mid_price * (1 - slip_factor)

        notional = fill_price * qty
        fee = notional * (TAKER_FEE_BPS / 10_000.0)
        total_cost = notional + fee if side == "buy" else 0.0

        balance = await self.get_balance()

        # ── Balance check for buys ──────────────────────────────────────────
        if side == "buy" and total_cost > balance:
            raise ValueError(
                f"Insufficient balance: need {total_cost:.2f} USDC, have {balance:.2f} USDC"
            )

        # ── Update position ─────────────────────────────────────────────────
        positions = await self.get_positions()
        pos = positions.get(symbol, PositionState(symbol=symbol, exchange=exchange))

        if side == "buy":
            # Average into position
            total_qty = pos.qty + qty
            if total_qty > 0:
                pos.avg_cost = (pos.avg_cost * pos.qty + fill_price * qty) / total_qty
            pos.qty = total_qty
            pos.exchange = exchange
            await self._adjust_balance(-(notional + fee))
            await self._save_position(pos)

        else:  # sell
            if pos.qty <= 0:
                raise ValueError(f"No position in {symbol} to sell")
            sell_qty = min(qty, pos.qty)
            realized = (fill_price - pos.avg_cost) * sell_qty - fee
            pos.qty -= sell_qty
            pos.realized_pnl += realized
            await self._add_realized_pnl(realized)
            await self._adjust_balance(fill_price * sell_qty - fee)

            if pos.qty < 1e-9:
                await self._delete_position(symbol)
            else:
                await self._save_position(pos)

        # ── Record order ────────────────────────────────────────────────────
        order = OrderRecord(
            order_id=str(uuid.uuid4())[:8],
            symbol=symbol,
            exchange=exchange,
            side=side,
            qty=qty,
            requested_price=mid_price,
            fill_price=round(fill_price, 6),
            slippage_bps=round(estimated_slippage_bps, 2),
            fee_usdc=round(fee, 4),
            notional=round(notional, 4),
            timestamp=time.time(),
            signal=signal,
        )
        await self._push_order(order)
        log.info(
            "PAPER %s %s %.6f %s @ %.4f (slip %.2f bps, fee %.4f USDC) [%s]",
            side.upper(), qty, symbol, exchange, fill_price,
            estimated_slippage_bps, fee, signal
        )
        return order
