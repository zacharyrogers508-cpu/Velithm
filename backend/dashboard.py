"""
dashboard.py — Velithm WebSocket dashboard streamer
====================================================
Streams live market data to connected terminal clients.

WebSocket endpoints:
  WS /ws/overview    — market overview (1s)
  WS /ws/books       — all book snapshots (1s)
  WS /ws/arbitrage   — arbitrage opportunities (2s)
  WS /ws/depth       — depth metrics (2s)
  WS /ws/health      — system health (5s)
"""

from __future__ import annotations
import asyncio
import json
import logging
import time
from fastapi import WebSocket, WebSocketDisconnect
from fastapi import APIRouter

from analytics import (
    compute_market_overview, compute_spreads,
    compute_arbitrage, compute_depth,
)

log = logging.getLogger("velithm.dashboard")

dashboard_router = APIRouter()

# Injected by main.py
_registry  = None
_obs       = None
_exchanges = []


def init_dashboard(registry, obs, exchanges: list[str]):
    global _registry, _obs, _exchanges
    _registry  = registry
    _obs       = obs
    _exchanges = exchanges


# ── WS helpers ────────────────────────────────────────────────────────────────

async def _stream(websocket: WebSocket, fn, interval: float):
    """Generic streaming loop — call fn() every interval seconds."""
    await websocket.accept()
    try:
        while True:
            try:
                data = fn()
                await websocket.send_text(json.dumps({**data, "ts": time.time()}))
            except Exception as exc:
                log.debug("Dashboard stream error: %s", exc)
            await asyncio.sleep(interval)
    except WebSocketDisconnect:
        pass
    except Exception as exc:
        log.error("Dashboard WS closed: %s", exc)


# ── Endpoints ─────────────────────────────────────────────────────────────────

@dashboard_router.websocket("/ws/overview")
async def ws_overview(websocket: WebSocket):
    await _stream(
        websocket,
        lambda: {"overview": compute_market_overview(_registry)} if _registry else {"overview": []},
        interval=1.0,
    )


@dashboard_router.websocket("/ws/books")
async def ws_books(websocket: WebSocket):
    await _stream(
        websocket,
        lambda: {"books": [b.to_snapshot_dict() for b in _registry.valid_books()]} if _registry else {"books": []},
        interval=1.0,
    )


@dashboard_router.websocket("/ws/arbitrage")
async def ws_arbitrage(websocket: WebSocket):
    await _stream(
        websocket,
        lambda: {"opportunities": compute_arbitrage(_registry)} if _registry else {"opportunities": []},
        interval=2.0,
    )


@dashboard_router.websocket("/ws/depth")
async def ws_depth(websocket: WebSocket):
    await _stream(
        websocket,
        lambda: {"depth": compute_depth(_registry)} if _registry else {"depth": []},
        interval=2.0,
    )


@dashboard_router.websocket("/ws/health")
async def ws_health(websocket: WebSocket):
    def _health():
        if _registry is None:
            return {"status": "starting"}
        obs_report = _obs.health_report(_exchanges) if _obs else {}
        return {"status": "ok", "books": _registry.health(), "observability": obs_report}
    await _stream(websocket, _health, interval=5.0)
