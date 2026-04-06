"""
events.py — Canonical event schema for Velithm
================================================
All exchange messages are normalized into these types before
being processed by BookRegistry or analytics.
"""

from __future__ import annotations
from dataclasses import dataclass, field
from typing import Literal, Optional


@dataclass
class CanonicalBookUpdate:
    """Incremental or snapshot order book update."""
    exchange: str
    symbol: str          # canonical form e.g. "BTC-USD"
    bids: list[tuple[float, float]]   # [(price, qty), ...]
    asks: list[tuple[float, float]]
    is_snapshot: bool = False
    sequence: Optional[int] = None
    timestamp: float = 0.0
    event_type: Literal["book_update"] = "book_update"


@dataclass
class CanonicalTrade:
    """A single executed trade from an exchange feed."""
    exchange: str
    symbol: str
    price: float
    qty: float
    side: Literal["buy", "sell"]
    trade_id: str
    timestamp: float
    event_type: Literal["trade"] = "trade"


@dataclass
class CanonicalHeartbeat:
    """Feed heartbeat / keepalive."""
    exchange: str
    timestamp: float
    event_type: Literal["heartbeat"] = "heartbeat"


# Union type for the handler signature
CanonicalEvent = CanonicalBookUpdate | CanonicalTrade | CanonicalHeartbeat
