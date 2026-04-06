"""
paper_api.py — Velithm Paper Trading API
=========================================
FastAPI router that exposes all paper trading endpoints.
Mount this into your existing api.py / dashboard.py app:

    from paper_api import paper_router
    app.include_router(paper_router, prefix="/paper")

Endpoints:
  POST  /paper/order      — place a manual paper order
  GET   /paper/positions  — current open positions
  GET   /paper/orders     — recent order history
  GET   /paper/pnl        — portfolio snapshot with PnL
  POST  /paper/reset      — reset portfolio to default balance
  WS    /paper/ws         — live PnL + position stream (1s updates)
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
from typing import Optional

from fastapi import APIRouter, HTTPException, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, Field

from paper_trading import PaperPortfolio

log = logging.getLogger("velithm.paper_api")

paper_router = APIRouter(tags=["paper-trading"])

# ── Injected at startup by main.py ──────────────────────────────────────────
_portfolio: Optional[PaperPortfolio] = None
_book_registry = None   # your existing BookRegistry instance
_symbols: list[str] = []


def init_paper_api(portfolio: PaperPortfolio, book_registry, symbols: list[str]):
    """Call this from main.py after creating PaperPortfolio."""
    global _portfolio, _book_registry, _symbols
    _portfolio = portfolio
    _book_registry = book_registry
    _symbols = symbols


# ── Helpers ─────────────────────────────────────────────────────────────────

def _require_portfolio() -> PaperPortfolio:
    if _portfolio is None:
        raise HTTPException(status_code=503, detail="Paper trading engine not initialized")
    return _portfolio


def _get_mid_price(symbol: str, exchange: str) -> tuple[float, float]:
    """
    Pull best bid/ask from BookRegistry and return (mid, slippage_bps).
    Falls back gracefully if book is unavailable.
    """
    if _book_registry is None:
        raise HTTPException(status_code=503, detail="BookRegistry not available")

    try:
        book = _book_registry.get_book(exchange, symbol)
        if book is None:
            raise ValueError("No book")
        best_bid = book.best_bid()
        best_ask = book.best_ask()
        if best_bid is None or best_ask is None:
            raise ValueError("Empty book")
        mid = (best_bid + best_ask) / 2.0
        spread_bps = ((best_ask - best_bid) / mid) * 10_000.0
        # Slippage ~= half-spread + 2 bps market impact
        slippage_bps = (spread_bps / 2.0) + 2.0
        return mid, slippage_bps
    except Exception as exc:
        log.warning("Could not get live mid for %s/%s: %s — using fallback", exchange, symbol, exc)
        raise HTTPException(
            status_code=422,
            detail=f"Cannot get live price for {symbol} on {exchange}: {exc}"
        )


def _get_any_mid(symbol: str) -> tuple[str, float, float]:
    """Find any exchange with a live book for this symbol."""
    exchanges = ["coinbase", "kraken", "binance"]
    for ex in exchanges:
        try:
            mid, slip = _get_mid_price(symbol, ex)
            return ex, mid, slip
        except Exception:
            continue
    raise HTTPException(status_code=422, detail=f"No live book available for {symbol}")


# ── Request/Response models ─────────────────────────────────────────────────

class OrderRequest(BaseModel):
    symbol: str = Field(..., example="BTC-USD")
    side: str = Field(..., example="buy")
    qty: float = Field(..., gt=0, example=0.001)
    exchange: Optional[str] = Field(None, example="coinbase")


class OrderResponse(BaseModel):
    order_id: str
    symbol: str
    exchange: str
    side: str
    qty: float
    fill_price: float
    slippage_bps: float
    fee_usdc: float
    notional: float
    timestamp: float
    signal: str
    status: str


class ResetResponse(BaseModel):
    message: str
    balance_usdc: float


# ── Routes ──────────────────────────────────────────────────────────────────

@paper_router.post("/order", response_model=OrderResponse)
async def place_order(req: OrderRequest):
    """Place a simulated market order using live book prices."""
    portfolio = _require_portfolio()

    symbol = req.symbol.upper()
    side = req.side.lower()

    if symbol not in [s.upper() for s in _symbols]:
        raise HTTPException(status_code=422, detail=f"Symbol {symbol} not tracked")
    if side not in ("buy", "sell"):
        raise HTTPException(status_code=422, detail="side must be 'buy' or 'sell'")

    # Resolve exchange
    if req.exchange:
        exchange = req.exchange.lower()
        mid, slippage = _get_mid_price(symbol, exchange)
    else:
        exchange, mid, slippage = _get_any_mid(symbol)

    try:
        order = await portfolio.execute(
            symbol=symbol,
            exchange=exchange,
            side=side,
            qty=req.qty,
            mid_price=mid,
            estimated_slippage_bps=slippage,
            signal="manual",
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    return OrderResponse(**order.to_dict())


@paper_router.get("/positions")
async def get_positions():
    """Return all open paper positions."""
    portfolio = _require_portfolio()
    positions = await portfolio.get_positions()
    return {"positions": [p.to_dict() for p in positions.values()]}


@paper_router.get("/orders")
async def get_orders(limit: int = 50):
    """Return recent paper order history (newest first)."""
    portfolio = _require_portfolio()
    limit = min(limit, 200)
    orders = await portfolio.get_orders(limit=limit)
    return {"orders": [o.to_dict() for o in orders]}


@paper_router.get("/pnl")
async def get_pnl():
    """Return full portfolio snapshot with balance, PnL, equity."""
    portfolio = _require_portfolio()

    # Gather current mid prices for unrealized PnL calc
    current_prices: dict[str, float] = {}
    for sym in _symbols:
        try:
            _, mid, _ = _get_any_mid(sym)
            current_prices[sym] = mid
        except Exception:
            pass

    snap = await portfolio.snapshot(current_prices)
    return snap


@paper_router.post("/reset", response_model=ResetResponse)
async def reset_portfolio():
    """Reset paper portfolio to default balance and clear all state."""
    portfolio = _require_portfolio()
    await portfolio.reset()
    return ResetResponse(message="Portfolio reset", balance_usdc=10_000.0)


# ── WebSocket: live PnL stream ──────────────────────────────────────────────

@paper_router.websocket("/ws")
async def paper_ws(websocket: WebSocket):
    """
    Streams portfolio snapshot every second.
    Connect at ws://localhost:8000/paper/ws
    """
    await websocket.accept()
    portfolio = _require_portfolio()
    try:
        while True:
            current_prices: dict[str, float] = {}
            for sym in _symbols:
                try:
                    _, mid, _ = _get_any_mid(sym)
                    current_prices[sym] = mid
                except Exception:
                    pass
            snap = await portfolio.snapshot(current_prices)
            snap["ts"] = time.time()
            await websocket.send_text(json.dumps(snap))
            await asyncio.sleep(1.0)
    except WebSocketDisconnect:
        log.info("Paper WS client disconnected")
    except Exception as exc:
        log.error("Paper WS error: %s", exc)
        await websocket.close()
