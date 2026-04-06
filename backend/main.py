"""
main.py — Velithm Backend Orchestrator
========================================
Starts all collectors, analytics loops, API server,
dashboard WebSocket streams, and paper trading engine.

Run:
  python main.py

Environment variables (see .env.example):
  REDIS_URL         redis://localhost:6379
  CLICKHOUSE_HOST   localhost
  CLICKHOUSE_PORT   9000
  CLICKHOUSE_DB     velithm
  API_HOST          0.0.0.0
  API_PORT          8000
  LOG_LEVEL         INFO
"""

from __future__ import annotations
import asyncio
import json
import logging
import os
import time
from contextlib import asynccontextmanager

import redis.asyncio as aioredis
import uvicorn
from dotenv import load_dotenv

from book_registry import BookRegistry
from collectors import CoinbaseCollector, KrakenCollector, OKXCollector
from analytics import compute_arbitrage
from observability import ObservabilityCollector
from events import CanonicalBookUpdate, CanonicalTrade, CanonicalHeartbeat
from api import app, init_api, set_auto_trader
from dashboard import dashboard_router, init_dashboard
from paper_trading import PaperPortfolio
from paper_api import paper_router, init_paper_api
from auto_trader import AutoTrader

load_dotenv()

# ── Config ────────────────────────────────────────────────────────────────────

SYMBOLS   = ["BTC-USD", "ETH-USD", "SOL-USD"]
EXCHANGES = ["coinbase", "kraken", "okx"]

REDIS_URL       = os.getenv("REDIS_URL", "redis://localhost:6379")
CH_HOST         = os.getenv("CLICKHOUSE_HOST", "localhost")
CH_PORT         = int(os.getenv("CLICKHOUSE_PORT", "9000"))
CH_DB           = os.getenv("CLICKHOUSE_DB", "velithm")
API_HOST        = os.getenv("API_HOST", "0.0.0.0")
API_PORT        = int(os.getenv("API_PORT", "8000"))
LOG_LEVEL       = os.getenv("LOG_LEVEL", "INFO")

SNAPSHOT_INTERVAL_SEC   = 10
HEALTH_REPORT_INTERVAL  = 15
ARB_ALERT_THRESHOLD_BPS = 3.0
KRAKEN_RESYNC_CHECK_SEC = 2

# ── Logging ───────────────────────────────────────────────────────────────────

logging.basicConfig(
    level=getattr(logging, LOG_LEVEL.upper(), logging.INFO),
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger("velithm.main")

# ── Global state (set during startup) ────────────────────────────────────────

registry    : BookRegistry | None = None
obs         : ObservabilityCollector | None = None
redis_client: aioredis.Redis | None = None
auto_trader : AutoTrader | None = None

# ClickHouse trade buffer
_ch_trade_buffer: list[dict] = []
_ch_book_buffer:  list[dict] = []

# ── ClickHouse (optional) ─────────────────────────────────────────────────────

def _try_clickhouse():
    try:
        import clickhouse_driver
        client = clickhouse_driver.Client(host=CH_HOST, port=CH_PORT, database=CH_DB)
        client.execute("SELECT 1")
        log.info("ClickHouse connected at %s:%d/%s", CH_HOST, CH_PORT, CH_DB)
        return client
    except Exception as exc:
        log.warning("ClickHouse unavailable — buffering disabled: %s", exc)
        return None

def _ensure_clickhouse_tables(ch):
    if ch is None:
        return
    try:
        ch.execute("""
            CREATE TABLE IF NOT EXISTS trades (
                exchange String, symbol String, price Float64, qty Float64,
                side String, trade_id String, ts DateTime64(3)
            ) ENGINE = MergeTree() ORDER BY (exchange, symbol, ts)
        """)
        ch.execute("""
            CREATE TABLE IF NOT EXISTS book_snapshots (
                exchange String, symbol String, best_bid Float64, best_ask Float64,
                mid Float64, spread_bps Float64, ts DateTime64(3)
            ) ENGINE = MergeTree() ORDER BY (exchange, symbol, ts)
        """)
    except Exception as exc:
        log.warning("ClickHouse table creation failed: %s", exc)

# ── Event handler (called by all collectors) ──────────────────────────────────

async def event_handler(event):
    global registry, obs, redis_client, _ch_trade_buffer

    if isinstance(event, CanonicalBookUpdate):
        registry.apply(event)
        obs.record_event(event.exchange, "book_update")

    elif isinstance(event, CanonicalTrade):
        obs.record_event(event.exchange, "trade")
        _ch_trade_buffer.append({
            "exchange": event.exchange,
            "symbol":   event.symbol,
            "price":    event.price,
            "qty":      event.qty,
            "side":     event.side,
            "trade_id": event.trade_id,
            "ts":       event.timestamp,
        })

    elif isinstance(event, CanonicalHeartbeat):
        obs.record_event(event.exchange, "heartbeat")


# ── Background loops ──────────────────────────────────────────────────────────

async def snapshot_flush_loop(ch):
    """Every SNAPSHOT_INTERVAL_SEC: snapshot books → Redis, compute arb alerts."""
    global registry, obs, redis_client, _ch_book_buffer

    while True:
        await asyncio.sleep(SNAPSHOT_INTERVAL_SEC)
        try:
            valid_books = registry.valid_books()

            # Write book snapshots to Redis
            pipe = redis_client.pipeline()
            for book in valid_books:
                snap = book.to_snapshot_dict()
                key  = f"book:{book.exchange}:{book.symbol}"
                pipe.set(key, json.dumps(snap), ex=60)
                _ch_book_buffer.append({
                    "exchange":   book.exchange,
                    "symbol":     book.symbol,
                    "best_bid":   snap.get("best_bid") or 0,
                    "best_ask":   snap.get("best_ask") or 0,
                    "mid":        snap.get("mid") or 0,
                    "spread_bps": snap.get("spread_bps") or 0,
                    "ts":         time.time(),
                })
            await pipe.execute()

            # Arbitrage alerts
            arb_opps = compute_arbitrage(registry, min_edge_bps=ARB_ALERT_THRESHOLD_BPS)
            for opp in arb_opps:
                obs.record_arb_alert(opp)
                log.info(
                    "ARB ALERT %s | buy %s @%.4f sell %s @%.4f | edge=%.2f bps",
                    opp["symbol"], opp["buy_exchange"], opp["buy_price"],
                    opp["sell_exchange"], opp["sell_price"], opp["edge_bps"],
                )

        except Exception as exc:
            log.error("snapshot_flush_loop error: %s", exc)


async def ch_flush_loop(ch):
    """Flush ClickHouse buffers every 30s."""
    while True:
        await asyncio.sleep(30)
        global _ch_trade_buffer, _ch_book_buffer
        if ch is None:
            _ch_trade_buffer.clear()
            _ch_book_buffer.clear()
            continue
        try:
            if _ch_trade_buffer:
                ch.execute("INSERT INTO trades VALUES", _ch_trade_buffer)
                log.debug("Flushed %d trades to ClickHouse", len(_ch_trade_buffer))
                _ch_trade_buffer = []
            if _ch_book_buffer:
                ch.execute("INSERT INTO book_snapshots VALUES", _ch_book_buffer)
                log.debug("Flushed %d book snapshots to ClickHouse", len(_ch_book_buffer))
                _ch_book_buffer = []
        except Exception as exc:
            log.error("ClickHouse flush error: %s", exc)


async def health_reporter_loop():
    """Write collector health to Redis every HEALTH_REPORT_INTERVAL seconds."""
    global registry, obs, redis_client
    while True:
        await asyncio.sleep(HEALTH_REPORT_INTERVAL)
        try:
            report = obs.health_report(EXCHANGES)
            await redis_client.set("velithm:health", json.dumps(report), ex=60)

            # Stale feed check
            stale = obs.check_stale_feeds(EXCHANGES)
            if stale:
                log.warning("STALE FEEDS: %s", stale)
        except Exception as exc:
            log.error("health_reporter_loop error: %s", exc)


async def monitor_kraken_resync(kraken_collector: KrakenCollector):
    """Check for Kraken books needing resync every KRAKEN_RESYNC_CHECK_SEC."""
    global registry
    while True:
        await asyncio.sleep(KRAKEN_RESYNC_CHECK_SEC)
        try:
            bad_books = [b for b in registry.books_needing_resync() if b.exchange == "kraken"]
            if bad_books:
                log.warning("Kraken books need resync: %s — restarting collector",
                            [b.symbol for b in bad_books])
                for b in bad_books:
                    b.needs_resync = False
                await kraken_collector.restart()
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            log.error("monitor_kraken_resync error: %s", exc)


# ── Startup / shutdown ────────────────────────────────────────────────────────

@asynccontextmanager
async def lifespan(app):
    global registry, obs, redis_client, auto_trader

    log.info("=== Velithm starting ===")

    # ── Redis ──────────────────────────────────────────────────────────────
    redis_client = aioredis.from_url(REDIS_URL, decode_responses=True)
    try:
        await redis_client.ping()
        log.info("Redis connected: %s", REDIS_URL)
    except Exception as exc:
        log.error("Redis connection failed: %s", exc)
        raise

    # ── Core systems ───────────────────────────────────────────────────────
    registry = BookRegistry()
    obs      = ObservabilityCollector()

    # ── ClickHouse (optional) ──────────────────────────────────────────────
    ch = _try_clickhouse()
    _ensure_clickhouse_tables(ch)

    # ── Wire API and dashboard ─────────────────────────────────────────────
    init_api(registry, obs, SYMBOLS, EXCHANGES)
    init_dashboard(registry, obs, EXCHANGES)

    # ── Paper trading ──────────────────────────────────────────────────────
    paper_portfolio = await PaperPortfolio.initialize(redis_client)
    init_paper_api(paper_portfolio, registry, SYMBOLS)

    auto_trader = AutoTrader(
        portfolio=paper_portfolio,
        book_registry=registry,
        symbols=SYMBOLS,
        exchanges=["coinbase", "kraken", "okx"],
    )
    await auto_trader.start()
    set_auto_trader(auto_trader)

    # ── Collectors ─────────────────────────────────────────────────────────
    coinbase = CoinbaseCollector(SYMBOLS, event_handler)
    kraken   = KrakenCollector(SYMBOLS, event_handler)
    okx      = OKXCollector(SYMBOLS, event_handler)

    await coinbase.start()
    await kraken.start()
    await okx.start()

    # ── Background tasks ───────────────────────────────────────────────────
    tasks = [
        asyncio.create_task(snapshot_flush_loop(ch)),
        asyncio.create_task(ch_flush_loop(ch)),
        asyncio.create_task(health_reporter_loop()),
        asyncio.create_task(monitor_kraken_resync(kraken)),
    ]

    log.info("=== Velithm running on http://%s:%d ===", API_HOST, API_PORT)

    yield  # App runs here

    # ── Shutdown ───────────────────────────────────────────────────────────
    log.info("=== Velithm shutting down ===")
    await auto_trader.stop()
    await coinbase.stop()
    await kraken.stop()
    await okx.stop()
    for t in tasks:
        t.cancel()
    await redis_client.aclose()
    log.info("=== Velithm stopped ===")


# ── Mount routers & attach lifespan ──────────────────────────────────────────

app.router.lifespan_context = lifespan
app.include_router(dashboard_router)
app.include_router(paper_router, prefix="/paper")


# ── Entry point ───────────────────────────────────────────────────────────────

if __name__ == "__main__":
    uvicorn.run(
        "main:app",
        host=API_HOST,
        port=API_PORT,
        log_level=LOG_LEVEL.lower(),
        reload=False,
    )
