"""
observability.py — Metrics and health tracking
===============================================
Tracks per-collector message rates, error counts, stale feed detection,
and exposes a structured health report consumed by /health endpoint.
"""

from __future__ import annotations
import time
import logging
from collections import defaultdict, deque

log = logging.getLogger("velithm.obs")

STALE_FEED_SEC = 30.0   # alert if no message from collector in this window


class ObservabilityCollector:
    def __init__(self):
        self._event_counts:    dict[str, int]   = defaultdict(int)
        self._error_counts:    dict[str, int]   = defaultdict(int)
        self._last_event_ts:   dict[str, float] = {}
        self._arb_alerts:      deque            = deque(maxlen=100)
        self._start_time:      float            = time.time()
        self._total_events:    int              = 0

    # ── Recording ────────────────────────────────────────────────────────────

    def record_event(self, exchange: str, event_type: str):
        key = f"{exchange}:{event_type}"
        self._event_counts[key]  += 1
        self._last_event_ts[exchange] = time.time()
        self._total_events += 1

    def record_error(self, exchange: str, reason: str):
        self._error_counts[exchange] += 1
        log.warning("Observability error [%s]: %s", exchange, reason)

    def record_arb_alert(self, alert: dict):
        self._arb_alerts.appendleft({**alert, "recorded_at": time.time()})

    # ── Stale feed check ─────────────────────────────────────────────────────

    def check_stale_feeds(self, exchanges: list[str]) -> list[str]:
        stale = []
        now   = time.time()
        for ex in exchanges:
            last = self._last_event_ts.get(ex)
            if last is None or (now - last) > STALE_FEED_SEC:
                stale.append(ex)
        return stale

    # ── Health report ────────────────────────────────────────────────────────

    def health_report(self, exchanges: list[str]) -> dict:
        now    = time.time()
        uptime = now - self._start_time

        per_exchange = {}
        for ex in exchanges:
            last = self._last_event_ts.get(ex)
            per_exchange[ex] = {
                "last_event_sec_ago": round(now - last, 1) if last else None,
                "stale":              (last is None or (now - last) > STALE_FEED_SEC),
                "total_events":       sum(v for k, v in self._event_counts.items()
                                          if k.startswith(ex + ":")),
                "errors":             self._error_counts.get(ex, 0),
            }

        return {
            "uptime_sec":      round(uptime, 1),
            "total_events":    self._total_events,
            "per_exchange":    per_exchange,
            "recent_arb_alerts": list(self._arb_alerts)[:10],
        }
