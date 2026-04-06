/**
 * MarketOverview.jsx — Live per-symbol market overview cards
 */
import React, { useState } from 'react';
import { useWebSocket } from '../hooks/useWebSocket';
import { fmt, fmtBps, pnlClr } from '../utils/format';

const S = {
  grid: { display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(280px, 1fr))', gap: 12 },
  card: { background: '#13131f', border: '1px solid #1e1e2e', borderRadius: 8, padding: '14px 18px' },
  sym:  { fontSize: 14, fontWeight: 700, color: '#c0c0e0', marginBottom: 10 },
  row:  { display: 'flex', justifyContent: 'space-between', marginBottom: 4, fontSize: 13 },
  lbl:  { color: '#555', fontSize: 11, letterSpacing: '0.06em' },
  val:  { color: '#e0e0f0' },
  dot:  (ok) => ({ display: 'inline-block', width: 7, height: 7, borderRadius: '50%', background: ok ? '#00d4aa' : '#ff4d6a', marginRight: 6 }),
};

export default function MarketOverview({ apiBase }) {
  const wsBase = apiBase.replace(/^http/, 'ws');
  const [data, setData] = useState([]);

  useWebSocket(`${wsBase}/ws/overview`, {
    onMessage: (msg) => setData(msg.overview || []),
  });

  if (!data.length) return <div style={{ color: '#444', padding: 20 }}>Waiting for data...</div>;

  return (
    <div style={S.grid}>
      {data.map((sym) => (
        <div key={sym.symbol} style={S.card}>
          <div style={S.sym}>{sym.symbol}</div>
          {sym.exchanges.map((ex) => (
            <div key={ex.exchange} style={{ marginBottom: 10 }}>
              <div style={{ ...S.row, marginBottom: 6 }}>
                <span style={{ color: '#777', fontSize: 12 }}>
                  <span style={S.dot(!ex.stale)} />
                  {ex.exchange}
                </span>
                <span style={{ color: '#e0e0f0', fontWeight: 600 }}>
                  ${fmt(ex.mid, 4)}
                </span>
              </div>
              <div style={S.row}>
                <span style={S.lbl}>SPREAD</span>
                <span style={{ color: ex.spread_bps < 3 ? '#00d4aa' : '#e0e0f0' }}>
                  {fmtBps(ex.spread_bps)}
                </span>
              </div>
            </div>
          ))}
        </div>
      ))}
    </div>
  );
}
