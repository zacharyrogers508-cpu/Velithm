# Velithm — Real-Time Liquidity Intelligence Platform

Velithm ingests live order book data from Coinbase, Kraken, and Binance, computes cross-exchange analytics (spread, depth, arbitrage, slippage), and serves a React terminal with full paper auto-trading.

---

## Project Structure

```
velithm/
├── backend/
│   ├── main.py               ← Start here — full orchestrator
│   ├── api.py                ← FastAPI REST endpoints
│   ├── dashboard.py          ← WebSocket streaming endpoints
│   ├── collectors.py         ← Coinbase / Kraken / Binance WS collectors
│   ├── book_registry.py      ← In-memory order book engine
│   ├── events.py             ← Canonical event schema
│   ├── exchange_messages.py  ← Raw message parsers
│   ├── analytics.py          ← Spread, depth, arbitrage, slippage
│   ├── observability.py      ← Health tracking and metrics
│   ├── paper_trading.py      ← Paper portfolio engine (Redis-backed)
│   ├── paper_api.py          ← Paper trading REST + WebSocket API
│   ├── auto_trader.py        ← Auto paper-trading signal engine
│   ├── requirements.txt
│   └── .env.example
└── frontend/
    ├── src/
    │   ├── App.jsx                        ← Tabbed terminal layout
    │   ├── main.jsx
    │   ├── components/
    │   │   ├── MarketOverview.jsx         ← Per-symbol exchange cards
    │   │   ├── OrderBookPanel.jsx         ← Live order book viewer
    │   │   ├── ArbitragePanel.jsx         ← Cross-exchange arb monitor
    │   │   ├── DepthPanel.jsx             ← Liquidity depth & imbalance
    │   │   ├── SlippagePanel.jsx          ← Execution cost estimator
    │   │   ├── PaperTradingPanel.jsx      ← Paper trading UI
    │   │   └── HealthPanel.jsx            ← System health monitor
    │   ├── hooks/
    │   │   └── useWebSocket.js            ← Auto-reconnecting WS hook
    │   └── utils/
    │       └── format.js                  ← Number/time formatters
    ├── index.html
    ├── package.json
    └── vite.config.js
```

---

## Prerequisites

- **Python 3.11+**
- **Node.js 18+**
- **Redis** running locally (`redis-server`)
- ClickHouse is **optional** — the backend runs without it

---

## Quick Start

### 1. Start Redis
```bash
redis-server
```

### 2. Set up and run the backend
```bash
cd velithm/backend

# Install dependencies
pip install -r requirements.txt

# Copy env config
cp .env.example .env
# Edit .env if needed (defaults work for local Redis)

# Run
python main.py
```

Backend starts at **http://localhost:8000**

### 3. Run the frontend
```bash
cd velithm/frontend

# Install
npm install

# Run dev server
npm run dev
```

Terminal opens at **http://localhost:5173**

---

## API Reference

### REST
| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/health` | System + feed health |
| GET | `/books` | All order book snapshots |
| GET | `/marketoverview` | Per-symbol summary |
| GET | `/marketbook` | Best bid/ask per exchange |
| GET | `/marketdepth` | Depth banding metrics |
| GET | `/marketarbitrage?min_edge_bps=3` | Arbitrage opportunities |
| GET | `/marketslippage?notional=10000` | Execution cost estimates |
| POST | `/paper/order` | Place paper trade |
| GET | `/paper/positions` | Open positions |
| GET | `/paper/orders` | Order history |
| GET | `/paper/pnl` | Portfolio snapshot |
| POST | `/paper/reset` | Reset to $10,000 USDC |

### WebSocket
| URL | Interval | Data |
|-----|----------|------|
| `ws://localhost:8000/ws/overview` | 1s | Market overview |
| `ws://localhost:8000/ws/books` | 1s | All book snapshots |
| `ws://localhost:8000/ws/arbitrage` | 2s | Arb opportunities |
| `ws://localhost:8000/ws/depth` | 2s | Depth metrics |
| `ws://localhost:8000/ws/health` | 5s | System health |
| `ws://localhost:8000/paper/ws` | 1s | Live PnL stream |

---

## Paper Trading

Starts automatically with the backend. Default config:
- **Starting balance**: $10,000 USDC
- **Auto-scan interval**: every 5 seconds
- **Arbitrage trigger**: edge > 8 bps
- **Spread trigger**: spread < 3 bps with no open position
- **Max per trade**: $500 USDC
- **Cooldown**: 30s per symbol
- **Reserve**: $500 USDC always kept in cash

All state is in Redis — survives backend restarts.  
Override any config via `.env` variables (see `.env.example`).

---

## Symbols Tracked

- `BTC-USD`
- `ETH-USD`
- `SOL-USD`

To add more, edit `SYMBOLS` in `backend/main.py`.

---

## Exchange Data Sources

| Exchange | Book feed | Trade feed |
|----------|-----------|------------|
| Coinbase | Advanced Trade WS — `level2` channel | `market_trades` channel |
| Kraken | WS v2 — `book` channel | `trade` channel |
| Binance | Combined stream `@depth@100ms` | `@trade` stream |

All feeds are public and require no API keys.
