/**
 * PaperTradingPanel.jsx — Velithm Paper Trading UI
 * =================================================
 * Drop this into your React terminal and import it wherever you want
 * to show the paper trading panel (e.g. in App.jsx or a dedicated route).
 *
 * Usage:
 *   import PaperTradingPanel from './components/PaperTradingPanel';
 *   <PaperTradingPanel apiBase="http://localhost:8000" />
 *
 * Features:
 *   - Live PnL / equity / balance via WebSocket
 *   - Open positions table with unrealized PnL
 *   - Recent orders feed with signal badges
 *   - Manual order entry form
 *   - Reset portfolio button
 *   - Auto-trader status indicator
 */

import React, { useEffect, useRef, useState, useCallback } from 'react';

const SYMBOLS  = ['BTC-USD', 'ETH-USD', 'SOL-USD'];
const EXCHANGES = ['coinbase', 'kraken', 'binance'];

// ── Colour helpers ───────────────────────────────────────────────────────────
const pnlColor  = (v) => (v > 0 ? '#00d4aa' : v < 0 ? '#ff4d6a' : '#888');
const sideColor = (s) => (s === 'buy' ? '#00d4aa' : '#ff4d6a');

const badge = {
  manual:    { bg: '#2a2a3a', color: '#a0a0b0' },
  arbitrage: { bg: '#1a3a2a', color: '#00d4aa' },
  spread:    { bg: '#1a2a3a', color: '#4da6ff' },
};

// ── Styles (inline — no CSS file needed) ────────────────────────────────────
const S = {
  panel: {
    background: '#0f0f1a',
    color: '#e0e0f0',
    fontFamily: "'JetBrains Mono', 'Fira Code', monospace",
    fontSize: '13px',
    padding: '16px',
    borderRadius: '8px',
    border: '1px solid #1e1e2e',
    minWidth: '720px',
    maxWidth: '1100px',
    margin: '0 auto',
  },
  header: {
    display: 'flex',
    alignItems: 'center',
    justifyContent: 'space-between',
    marginBottom: '16px',
    paddingBottom: '10px',
    borderBottom: '1px solid #1e1e2e',
  },
  title: { fontSize: '15px', fontWeight: 700, letterSpacing: '0.05em', color: '#c0c0e0' },
  metricRow: {
    display: 'grid',
    gridTemplateColumns: 'repeat(4, 1fr)',
    gap: '10px',
    marginBottom: '16px',
  },
  metricCard: {
    background: '#13131f',
    borderRadius: '6px',
    padding: '10px 14px',
    border: '1px solid #1e1e2e',
  },
  metricLabel: { fontSize: '10px', color: '#666', letterSpacing: '0.08em', textTransform: 'uppercase' },
  metricValue: { fontSize: '18px', fontWeight: 700, marginTop: '4px' },
  section: { marginBottom: '16px' },
  sectionTitle: {
    fontSize: '11px', color: '#666', letterSpacing: '0.1em',
    textTransform: 'uppercase', marginBottom: '8px',
  },
  table: { width: '100%', borderCollapse: 'collapse' },
  th: {
    textAlign: 'left', padding: '6px 10px',
    borderBottom: '1px solid #1e1e2e',
    fontSize: '10px', color: '#555', letterSpacing: '0.08em', textTransform: 'uppercase',
  },
  td: { padding: '6px 10px', borderBottom: '1px solid #13131f' },
  empty: { color: '#444', padding: '12px 10px', textAlign: 'center' },
  form: {
    display: 'grid',
    gridTemplateColumns: '1fr 1fr 1fr 1fr auto auto',
    gap: '8px',
    alignItems: 'end',
  },
  label: { fontSize: '10px', color: '#555', letterSpacing: '0.08em', display: 'block', marginBottom: '4px' },
  input: {
    background: '#13131f', border: '1px solid #1e1e2e', borderRadius: '4px',
    color: '#e0e0f0', padding: '6px 10px', width: '100%',
    fontFamily: 'inherit', fontSize: '13px',
    outline: 'none',
  },
  select: {
    background: '#13131f', border: '1px solid #1e1e2e', borderRadius: '4px',
    color: '#e0e0f0', padding: '6px 10px', width: '100%',
    fontFamily: 'inherit', fontSize: '13px',
  },
  btnBuy: {
    background: '#004d3a', border: '1px solid #00d4aa', color: '#00d4aa',
    borderRadius: '4px', padding: '6px 18px', cursor: 'pointer',
    fontFamily: 'inherit', fontSize: '13px', fontWeight: 700,
  },
  btnSell: {
    background: '#4d0018', border: '1px solid #ff4d6a', color: '#ff4d6a',
    borderRadius: '4px', padding: '6px 18px', cursor: 'pointer',
    fontFamily: 'inherit', fontSize: '13px', fontWeight: 700,
  },
  btnReset: {
    background: 'transparent', border: '1px solid #333', color: '#666',
    borderRadius: '4px', padding: '5px 12px', cursor: 'pointer',
    fontFamily: 'inherit', fontSize: '12px',
  },
  statusDot: (on) => ({
    display: 'inline-block', width: '7px', height: '7px',
    borderRadius: '50%', background: on ? '#00d4aa' : '#555',
    marginRight: '6px',
  }),
  error: { color: '#ff4d6a', fontSize: '12px', marginTop: '6px' },
};

// ── Utilities ────────────────────────────────────────────────────────────────
const fmt = (n, d = 2) => (typeof n === 'number' ? n.toFixed(d) : '—');
const fmtTime = (ts) => new Date(ts * 1000).toLocaleTimeString();
const signalBadge = (sig) => {
  const b = badge[sig] || badge.manual;
  return (
    <span style={{
      background: b.bg, color: b.color, borderRadius: '3px',
      padding: '1px 6px', fontSize: '10px', fontWeight: 700,
    }}>
      {sig}
    </span>
  );
};

// ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
// Main component
// ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

export default function PaperTradingPanel({ apiBase = 'http://localhost:8000' }) {
  const wsBase = apiBase.replace(/^http/, 'ws');

  // ── State ──────────────────────────────────────────────────────────────────
  const [snapshot, setSnapshot]   = useState(null);
  const [orders, setOrders]       = useState([]);
  const [connected, setConnected] = useState(false);
  const [orderForm, setOrderForm] = useState({
    symbol: 'BTC-USD', side: 'buy', qty: '', exchange: 'coinbase',
  });
  const [formError, setFormError] = useState('');
  const [submitting, setSubmitting] = useState(false);

  const wsRef = useRef(null);

  // ── WebSocket for live PnL ─────────────────────────────────────────────────
  useEffect(() => {
    let ws;
    let reconnectTimer;

    const connect = () => {
      ws = new WebSocket(`${wsBase}/paper/ws`);
      wsRef.current = ws;

      ws.onopen = () => setConnected(true);
      ws.onclose = () => {
        setConnected(false);
        reconnectTimer = setTimeout(connect, 3000);
      };
      ws.onerror = () => ws.close();
      ws.onmessage = (e) => {
        try {
          setSnapshot(JSON.parse(e.data));
        } catch (_) {}
      };
    };

    connect();
    return () => {
      clearTimeout(reconnectTimer);
      ws?.close();
    };
  }, [wsBase]);

  // ── Fetch orders on mount and after each trade ────────────────────────────
  const fetchOrders = useCallback(async () => {
    try {
      const res = await fetch(`${apiBase}/paper/orders?limit=30`);
      const data = await res.json();
      setOrders(data.orders || []);
    } catch (_) {}
  }, [apiBase]);

  useEffect(() => { fetchOrders(); }, [fetchOrders]);

  // ── Place order ───────────────────────────────────────────────────────────
  const placeOrder = async (side) => {
    setFormError('');
    const qty = parseFloat(orderForm.qty);
    if (!qty || qty <= 0) { setFormError('Enter a valid quantity'); return; }
    setSubmitting(true);
    try {
      const res = await fetch(`${apiBase}/paper/order`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          symbol:   orderForm.symbol,
          side,
          qty,
          exchange: orderForm.exchange,
        }),
      });
      const data = await res.json();
      if (!res.ok) { setFormError(data.detail || 'Order failed'); return; }
      setOrderForm((f) => ({ ...f, qty: '' }));
      fetchOrders();
    } catch (err) {
      setFormError('Network error — is the backend running?');
    } finally {
      setSubmitting(false);
    }
  };

  // ── Reset ─────────────────────────────────────────────────────────────────
  const resetPortfolio = async () => {
    if (!window.confirm('Reset paper portfolio to $10,000 USDC?')) return;
    await fetch(`${apiBase}/paper/reset`, { method: 'POST' });
    setOrders([]);
  };

  // ── Render ────────────────────────────────────────────────────────────────
  const snap = snapshot;
  const positions = snap?.positions || [];

  return (
    <div style={S.panel}>
      {/* Header */}
      <div style={S.header}>
        <span style={S.title}>VELITHM · PAPER TRADING</span>
        <div style={{ display: 'flex', alignItems: 'center', gap: '14px' }}>
          <span style={{ fontSize: '11px', color: '#555' }}>
            <span style={S.statusDot(connected)} />
            {connected ? 'LIVE' : 'CONNECTING...'}
          </span>
          <button style={S.btnReset} onClick={resetPortfolio}>Reset Portfolio</button>
        </div>
      </div>

      {/* Metrics */}
      <div style={S.metricRow}>
        <div style={S.metricCard}>
          <div style={S.metricLabel}>Cash (USDC)</div>
          <div style={{ ...S.metricValue, color: '#e0e0f0' }}>
            ${fmt(snap?.balance_usdc)}
          </div>
        </div>
        <div style={S.metricCard}>
          <div style={S.metricLabel}>Total Equity</div>
          <div style={{ ...S.metricValue, color: '#e0e0f0' }}>
            ${fmt(snap?.total_equity)}
          </div>
        </div>
        <div style={S.metricCard}>
          <div style={S.metricLabel}>Unrealized PnL</div>
          <div style={{ ...S.metricValue, color: pnlColor(snap?.unrealized_pnl) }}>
            {snap?.unrealized_pnl >= 0 ? '+' : ''}{fmt(snap?.unrealized_pnl)}
          </div>
        </div>
        <div style={S.metricCard}>
          <div style={S.metricLabel}>Realized PnL</div>
          <div style={{ ...S.metricValue, color: pnlColor(snap?.realized_pnl) }}>
            {snap?.realized_pnl >= 0 ? '+' : ''}{fmt(snap?.realized_pnl)}
          </div>
        </div>
      </div>

      {/* Positions */}
      <div style={S.section}>
        <div style={S.sectionTitle}>Open Positions ({positions.length})</div>
        <table style={S.table}>
          <thead>
            <tr>
              {['Symbol','Exchange','Qty','Avg Cost','Unrealized PnL'].map(h =>
                <th key={h} style={S.th}>{h}</th>
              )}
            </tr>
          </thead>
          <tbody>
            {positions.length === 0 && (
              <tr><td colSpan={5} style={S.empty}>No open positions</td></tr>
            )}
            {positions.map((p) => (
              <tr key={p.symbol}>
                <td style={S.td}>{p.symbol}</td>
                <td style={{ ...S.td, color: '#666' }}>{p.exchange}</td>
                <td style={S.td}>{fmt(p.qty, 6)}</td>
                <td style={S.td}>${fmt(p.avg_cost, 4)}</td>
                <td style={{ ...S.td, color: pnlColor(p.unrealized_pnl) }}>
                  {p.unrealized_pnl >= 0 ? '+' : ''}{fmt(p.unrealized_pnl)}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {/* Order Entry */}
      <div style={S.section}>
        <div style={S.sectionTitle}>Place Order</div>
        <div style={S.form}>
          <div>
            <label style={S.label}>Symbol</label>
            <select
              style={S.select}
              value={orderForm.symbol}
              onChange={(e) => setOrderForm((f) => ({ ...f, symbol: e.target.value }))}
            >
              {SYMBOLS.map((s) => <option key={s}>{s}</option>)}
            </select>
          </div>
          <div>
            <label style={S.label}>Exchange</label>
            <select
              style={S.select}
              value={orderForm.exchange}
              onChange={(e) => setOrderForm((f) => ({ ...f, exchange: e.target.value }))}
            >
              {EXCHANGES.map((ex) => <option key={ex}>{ex}</option>)}
            </select>
          </div>
          <div>
            <label style={S.label}>Quantity (base)</label>
            <input
              style={S.input}
              type="number"
              step="0.0001"
              min="0"
              placeholder="e.g. 0.01"
              value={orderForm.qty}
              onChange={(e) => setOrderForm((f) => ({ ...f, qty: e.target.value }))}
            />
          </div>
          <div style={{ display: 'flex', gap: '8px', alignItems: 'flex-end' }}>
            <div style={{ flex: 1 }} />
          </div>
          <div style={{ display: 'flex', gap: '8px', alignItems: 'flex-end' }}>
            <button
              style={S.btnBuy}
              onClick={() => placeOrder('buy')}
              disabled={submitting}
            >
              BUY
            </button>
            <button
              style={S.btnSell}
              onClick={() => placeOrder('sell')}
              disabled={submitting}
            >
              SELL
            </button>
          </div>
        </div>
        {formError && <div style={S.error}>{formError}</div>}
      </div>

      {/* Order History */}
      <div style={S.section}>
        <div style={S.sectionTitle}>
          Recent Orders ({snap?.trade_count ?? 0} total)
        </div>
        <table style={S.table}>
          <thead>
            <tr>
              {['Time','Symbol','Exchange','Side','Qty','Fill Price','Slippage','Fee','Signal'].map(h =>
                <th key={h} style={S.th}>{h}</th>
              )}
            </tr>
          </thead>
          <tbody>
            {orders.length === 0 && (
              <tr><td colSpan={9} style={S.empty}>No orders yet</td></tr>
            )}
            {orders.map((o) => (
              <tr key={o.order_id}>
                <td style={{ ...S.td, color: '#555' }}>{fmtTime(o.timestamp)}</td>
                <td style={S.td}>{o.symbol}</td>
                <td style={{ ...S.td, color: '#666' }}>{o.exchange}</td>
                <td style={{ ...S.td, color: sideColor(o.side), fontWeight: 700 }}>
                  {o.side.toUpperCase()}
                </td>
                <td style={S.td}>{fmt(o.qty, 6)}</td>
                <td style={S.td}>${fmt(o.fill_price, 4)}</td>
                <td style={{ ...S.td, color: '#888' }}>{fmt(o.slippage_bps, 2)} bps</td>
                <td style={{ ...S.td, color: '#888' }}>${fmt(o.fee_usdc, 4)}</td>
                <td style={S.td}>{signalBadge(o.signal)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
