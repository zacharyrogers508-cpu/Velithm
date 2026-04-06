"""
analytics.py — Cross-exchange analytics engine
===============================================
Spread, depth, imbalance, slippage, and arbitrage calculations
derived from the live BookRegistry state.
"""

from __future__ import annotations
import time
from dataclasses import dataclass
from typing import Optional
from book_registry import BookRegistry, OrderBook


# ── Data models ──────────────────────────────────────────────────────────────

@dataclass
class SpreadMetric:
    exchange: str
    symbol: str
    best_bid: float
    best_ask: float
    mid: float
    spread: float
    spread_bps: float
    timestamp: float


@dataclass
class DepthMetric:
    exchange: str
    symbol: str
    bid_depth_1pct: float   # total bid qty within 1% of mid
    ask_depth_1pct: float
    bid_depth_2pct: float
    ask_depth_2pct: float
    imbalance: float        # (bid_1pct - ask_1pct) / (bid_1pct + ask_1pct)
    timestamp: float


@dataclass
class SlippageMetric:
    exchange: str
    symbol: str
    notional_usdc: float
    buy_slippage_bps: float
    sell_slippage_bps: float
    avg_fill_buy: float
    avg_fill_sell: float
    timestamp: float


@dataclass
class ArbOpportunity:
    symbol: str
    buy_exchange: str
    sell_exchange: str
    buy_price: float     # best ask on buy side
    sell_price: float    # best bid on sell side
    edge_bps: float
    timestamp: float


# ── Analytics functions ───────────────────────────────────────────────────────

def compute_spreads(registry: BookRegistry) -> list[dict]:
    results = []
    for book in registry.valid_books():
        bb = book.best_bid()
        ba = book.best_ask()
        if bb is None or ba is None:
            continue
        mid = (bb + ba) / 2.0
        spread = ba - bb
        results.append({
            "exchange":   book.exchange,
            "symbol":     book.symbol,
            "best_bid":   round(bb, 6),
            "best_ask":   round(ba, 6),
            "mid":        round(mid, 6),
            "spread":     round(spread, 6),
            "spread_bps": round((spread / mid) * 10_000, 4) if mid else 0,
            "timestamp":  time.time(),
        })
    return results


def compute_depth(registry: BookRegistry, pct_levels: list[float] = [0.01, 0.02]) -> list[dict]:
    results = []
    for book in registry.valid_books():
        mid = book.mid()
        if mid is None:
            continue
        row = {
            "exchange":  book.exchange,
            "symbol":    book.symbol,
            "mid":       round(mid, 6),
            "timestamp": time.time(),
        }
        for pct in pct_levels:
            lo = mid * (1 - pct)
            hi = mid * (1 + pct)
            bid_qty = sum(q for p, q in book.bids.items() if p >= lo)
            ask_qty = sum(q for p, q in book.asks.items() if p <= hi)
            label = f"{int(pct * 100)}pct"
            row[f"bid_depth_{label}"] = round(bid_qty, 6)
            row[f"ask_depth_{label}"] = round(ask_qty, 6)

        b1 = row.get("bid_depth_1pct", 0)
        a1 = row.get("ask_depth_1pct", 0)
        total = b1 + a1
        row["imbalance"] = round((b1 - a1) / total, 4) if total else 0
        results.append(row)
    return results


def compute_slippage(
    registry: BookRegistry,
    notional_usdc: float = 10_000.0,
) -> list[dict]:
    """Estimate market impact for a given notional on each book."""
    results = []
    for book in registry.valid_books():
        mid = book.mid()
        if mid is None:
            continue

        def _fill(side_levels: list[tuple[float, float]], notional: float, is_buy: bool) -> tuple[float, float]:
            remaining = notional
            total_qty = 0.0
            for price, qty in side_levels:
                cost = price * qty
                if cost <= remaining:
                    remaining  -= cost
                    total_qty  += qty
                else:
                    partial_qty = remaining / price
                    total_qty  += partial_qty
                    remaining   = 0
                    break
            if total_qty == 0:
                return 0.0, 0.0
            avg_fill = (notional - remaining) / total_qty
            slip_bps = abs(avg_fill - mid) / mid * 10_000.0
            return round(avg_fill, 6), round(slip_bps, 4)

        buy_asks  = list(book.asks.items())
        sell_bids = list(book.bids.items())

        avg_buy,  slip_buy  = _fill(buy_asks,  notional_usdc, True)
        avg_sell, slip_sell = _fill(sell_bids, notional_usdc, False)

        results.append({
            "exchange":          book.exchange,
            "symbol":            book.symbol,
            "notional_usdc":     notional_usdc,
            "buy_slippage_bps":  slip_buy,
            "sell_slippage_bps": slip_sell,
            "avg_fill_buy":      avg_buy,
            "avg_fill_sell":     avg_sell,
            "timestamp":         time.time(),
        })
    return results


def compute_arbitrage(registry: BookRegistry, min_edge_bps: float = 3.0) -> list[dict]:
    """Find cross-exchange arbitrage opportunities."""
    opportunities = []
    symbols = set(b.symbol for b in registry.valid_books())

    for symbol in symbols:
        books = {
            b.exchange: b
            for b in registry.valid_books()
            if b.symbol == symbol
        }
        if len(books) < 2:
            continue

        exchanges = list(books.keys())
        for i, ex_buy in enumerate(exchanges):
            for ex_sell in exchanges[i+1:]:
                ask_buy  = books[ex_buy].best_ask()
                bid_sell = books[ex_sell].best_bid()
                ask_sell = books[ex_sell].best_ask()
                bid_buy  = books[ex_buy].best_bid()

                if ask_buy and bid_sell and bid_sell > ask_buy:
                    edge = ((bid_sell - ask_buy) / ask_buy) * 10_000.0
                    if edge >= min_edge_bps:
                        opportunities.append({
                            "symbol":       symbol,
                            "buy_exchange": ex_buy,
                            "sell_exchange":ex_sell,
                            "buy_price":    round(ask_buy, 6),
                            "sell_price":   round(bid_sell, 6),
                            "edge_bps":     round(edge, 4),
                            "timestamp":    time.time(),
                        })

                if ask_sell and bid_buy and bid_buy > ask_sell:
                    edge = ((bid_buy - ask_sell) / ask_sell) * 10_000.0
                    if edge >= min_edge_bps:
                        opportunities.append({
                            "symbol":       symbol,
                            "buy_exchange": ex_sell,
                            "sell_exchange":ex_buy,
                            "buy_price":    round(ask_sell, 6),
                            "sell_price":   round(bid_buy, 6),
                            "edge_bps":     round(edge, 4),
                            "timestamp":    time.time(),
                        })

    return sorted(opportunities, key=lambda x: -x["edge_bps"])


def compute_market_overview(registry: BookRegistry) -> list[dict]:
    """Per-symbol summary across all exchanges."""
    overview = {}
    for book in registry.valid_books():
        sym = book.symbol
        if sym not in overview:
            overview[sym] = {"symbol": sym, "exchanges": [], "timestamp": time.time()}
        mid = book.mid()
        sb  = book.spread_bps()
        overview[sym]["exchanges"].append({
            "exchange":   book.exchange,
            "mid":        round(mid, 4) if mid else None,
            "spread_bps": round(sb, 4) if sb else None,
            "valid":      book.is_valid,
            "stale":      book.is_stale(),
        })
    return list(overview.values())
