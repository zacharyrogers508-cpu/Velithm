"""
book_registry.py — In-memory order book engine
================================================
Maintains live order books for each (exchange, symbol) pair.
Handles snapshots, incremental updates, sequence gap detection,
and resync signalling.
"""

from __future__ import annotations
import logging
import time
from collections import defaultdict
from sortedcontainers import SortedDict
from events import CanonicalBookUpdate

log = logging.getLogger("velithm.books")

STALE_THRESHOLD_SEC = 30.0   # mark book stale if no update for this long
MAX_DEPTH_LEVELS    = 200    # keep top N levels per side


class OrderBook:
    """Single (exchange, symbol) order book."""

    def __init__(self, exchange: str, symbol: str):
        self.exchange   = exchange
        self.symbol     = symbol
        self.bids: SortedDict = SortedDict(lambda x: -x)  # descending
        self.asks: SortedDict = SortedDict()               # ascending
        self.last_update: float = 0.0
        self.last_sequence: int | None = None
        self.is_valid   = False
        self.needs_resync = False
        self._update_count = 0

    # ── Snapshot ─────────────────────────────────────────────────────────────

    def apply_snapshot(self, update: CanonicalBookUpdate):
        self.bids.clear()
        self.asks.clear()
        for price, qty in update.bids:
            if qty > 0:
                self.bids[price] = qty
        for price, qty in update.asks:
            if qty > 0:
                self.asks[price] = qty
        self._trim()
        self.last_update    = update.timestamp or time.time()
        self.last_sequence  = update.sequence
        self.is_valid       = True
        self.needs_resync   = False
        self._update_count  = 0
        log.debug("SNAPSHOT %s/%s  bids=%d asks=%d", self.exchange, self.symbol,
                  len(self.bids), len(self.asks))

    # ── Incremental update ────────────────────────────────────────────────────

    def apply_update(self, update: CanonicalBookUpdate):
        if not self.is_valid:
            return  # wait for snapshot first

        # Sequence gap check
        if update.sequence is not None and self.last_sequence is not None:
            if update.sequence <= self.last_sequence:
                return  # duplicate
            if update.sequence > self.last_sequence + 1:
                log.warning("SEQ GAP %s/%s  expected=%d got=%d — flagging resync",
                            self.exchange, self.symbol,
                            self.last_sequence + 1, update.sequence)
                self.needs_resync = True
                self.is_valid     = False
                return

        for price, qty in update.bids:
            if qty == 0:
                self.bids.pop(price, None)
            else:
                self.bids[price] = qty

        for price, qty in update.asks:
            if qty == 0:
                self.asks.pop(price, None)
            else:
                self.asks[price] = qty

        self._trim()
        self.last_update   = update.timestamp or time.time()
        self.last_sequence = update.sequence or self.last_sequence
        self._update_count += 1

    # ── Accessors ─────────────────────────────────────────────────────────────

    def best_bid(self) -> float | None:
        if not self.bids:
            return None
        return next(iter(self.bids))

    def best_ask(self) -> float | None:
        if not self.asks:
            return None
        return next(iter(self.asks))

    def mid(self) -> float | None:
        bb, ba = self.best_bid(), self.best_ask()
        if bb is None or ba is None:
            return None
        return (bb + ba) / 2.0

    def spread(self) -> float | None:
        bb, ba = self.best_bid(), self.best_ask()
        if bb is None or ba is None:
            return None
        return ba - bb

    def spread_bps(self) -> float | None:
        s = self.spread()
        m = self.mid()
        if s is None or m is None or m == 0:
            return None
        return (s / m) * 10_000.0

    def depth_at(self, side: str, levels: int = 10) -> list[tuple[float, float]]:
        book = self.bids if side == "bid" else self.asks
        return list(book.items())[:levels]

    def is_stale(self) -> bool:
        if self.last_update == 0:
            return True
        return (time.time() - self.last_update) > STALE_THRESHOLD_SEC

    # ── Snapshot for persistence ──────────────────────────────────────────────

    def to_snapshot_dict(self) -> dict:
        return {
            "exchange":      self.exchange,
            "symbol":        self.symbol,
            "bids":          list(self.bids.items())[:50],
            "asks":          list(self.asks.items())[:50],
            "best_bid":      self.best_bid(),
            "best_ask":      self.best_ask(),
            "mid":           self.mid(),
            "spread_bps":    self.spread_bps(),
            "last_update":   self.last_update,
            "is_valid":      self.is_valid,
            "update_count":  self._update_count,
        }

    # ── Internal ──────────────────────────────────────────────────────────────

    def _trim(self):
        while len(self.bids) > MAX_DEPTH_LEVELS:
            self.bids.popitem(-1)  # remove worst bid
        while len(self.asks) > MAX_DEPTH_LEVELS:
            self.asks.popitem(-1)  # remove worst ask


# ── BookRegistry ──────────────────────────────────────────────────────────────

class BookRegistry:
    """Container for all (exchange, symbol) order books."""

    def __init__(self):
        self._books: dict[tuple[str, str], OrderBook] = {}

    def get_book(self, exchange: str, symbol: str) -> OrderBook | None:
        return self._books.get((exchange.lower(), symbol.upper()))

    def get_or_create(self, exchange: str, symbol: str) -> OrderBook:
        key = (exchange.lower(), symbol.upper())
        if key not in self._books:
            self._books[key] = OrderBook(exchange.lower(), symbol.upper())
        return self._books[key]

    def apply(self, update: CanonicalBookUpdate):
        book = self.get_or_create(update.exchange, update.symbol)
        if update.is_snapshot:
            book.apply_snapshot(update)
        else:
            book.apply_update(update)

    def all_books(self) -> list[OrderBook]:
        return list(self._books.values())

    def valid_books(self) -> list[OrderBook]:
        return [b for b in self._books.values() if b.is_valid and not b.is_stale()]

    def books_needing_resync(self) -> list[OrderBook]:
        return [b for b in self._books.values() if b.needs_resync]

    def health(self) -> dict:
        total  = len(self._books)
        valid  = sum(1 for b in self._books.values() if b.is_valid)
        stale  = sum(1 for b in self._books.values() if b.is_stale())
        resync = sum(1 for b in self._books.values() if b.needs_resync)
        return {
            "total_books": total, "valid": valid,
            "stale": stale,       "needs_resync": resync,
        }
