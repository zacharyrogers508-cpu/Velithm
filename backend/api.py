"""
api.py — Velithm REST API
==========================
FastAPI application serving all market data and health endpoints.
Paper trading endpoints are mounted via paper_api.py router.

Endpoints:
  GET /health
  GET /books
  GET /marketoverview
  GET /marketbook
  GET /marketdepth
  GET /marketarbitrage
  GET /marketslippage
"""

from __future__ import annotations
import time
import logging
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware

from analytics import (
    compute_spreads, compute_depth, compute_slippage,
    compute_arbitrage, compute_market_overview,
)

log = logging.getLogger("velithm.api")

# ── App ───────────────────────────────────────────────────────────────────────

app = FastAPI(title="Velithm API", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# ── Injected by main.py ───────────────────────────────────────────────────────
_registry    = None
_obs         = None
_symbols     = []
_exchanges   = []
_auto_trader = None


def init_api(registry, obs, symbols: list[str], exchanges: list[str]):
    global _registry, _obs, _symbols, _exchanges
    _registry  = registry
    _obs       = obs
    _symbols   = symbols
    _exchanges = exchanges


def set_auto_trader(trader):
    global _auto_trader
    _auto_trader = trader


# ── Health ────────────────────────────────────────────────────────────────────

@app.get("/health")
async def health():
    if _registry is None:
        return {"status": "starting"}
    book_health = _registry.health()
    obs_report  = _obs.health_report(_exchanges) if _obs else {}
    paper_status = _auto_trader.get_status() if _auto_trader else None
    return {
        "status":       "ok",
        "timestamp":    time.time(),
        "books":        book_health,
        "observability":obs_report,
        "paper_trader": paper_status,
    }


# ── Books ─────────────────────────────────────────────────────────────────────

@app.get("/books")
async def get_books(exchange: str = None, symbol: str = None):
    if _registry is None:
        raise HTTPException(503, "Registry not ready")
    books = _registry.all_books()
    if exchange:
        books = [b for b in books if b.exchange == exchange.lower()]
    if symbol:
        books = [b for b in books if b.symbol == symbol.upper()]
    return {"books": [b.to_snapshot_dict() for b in books]}


# ── Market overview ───────────────────────────────────────────────────────────

@app.get("/marketoverview")
async def market_overview():
    if _registry is None:
        raise HTTPException(503, "Registry not ready")
    return {"overview": compute_market_overview(_registry)}


# ── Market book (aggregated best bid/ask per symbol) ─────────────────────────

@app.get("/marketbook")
async def market_book():
    if _registry is None:
        raise HTTPException(503, "Registry not ready")
    return {"spreads": compute_spreads(_registry)}


# ── Market depth ──────────────────────────────────────────────────────────────

@app.get("/marketdepth")
async def market_depth():
    if _registry is None:
        raise HTTPException(503, "Registry not ready")
    return {"depth": compute_depth(_registry)}


# ── Arbitrage ─────────────────────────────────────────────────────────────────

@app.get("/marketarbitrage")
async def market_arbitrage(min_edge_bps: float = 3.0):
    if _registry is None:
        raise HTTPException(503, "Registry not ready")
    return {"opportunities": compute_arbitrage(_registry, min_edge_bps)}


# ── Slippage ──────────────────────────────────────────────────────────────────

@app.get("/marketslippage")
async def market_slippage(notional: float = 10000.0):
    if _registry is None:
        raise HTTPException(503, "Registry not ready")
    return {"slippage": compute_slippage(_registry, notional)}
