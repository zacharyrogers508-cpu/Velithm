/**
 * DepthPanel.jsx — Liquidity depth and imbalance metrics
 */
import React, { useState } from 'react';
import { useWebSocket } from '../hooks/useWebSocket';
import { fmt } from '../utils/format';

const imbalanceColor = (v) => {
  if (v > 0.2)  return '#00d4aa';
  if (v < -0.2) return '#ff4d6a';
  return '#888';
};

const S = {
  table: { width: '100%', borderCollapse: 'collapse' },
  th: { textAlign: 'left', padding: '6px 12px', borderBottom: '1px solid #1e1e2e', fontSize: 10, color: '#555', letterSpacing: '0.08em', textTransform: 'uppercase' },
  td: { padding: '7px 12px', borderBottom: '1px solid #13131f', fontSize: 13 },
  bar: (pct, color) => ({
    display: 'inline-block', width: `${Math.min(Math.abs(pct) * 100, 100)}%`,
    height: 6, background: color, borderRadius: 3, minWidth: 2,
  }),
};

export default function DepthPanel({ apiBase }) {
  const wsBase = apiBase.replace(/^http/, 'ws');
  const [depth, setDepth] = useState([]);

  useWebSocket(`${wsBase}/ws/depth`, {
    onMessage: (msg) => setDepth(msg.depth || []),
  });

  if (!depth.length) return <div style={{ color: '#444', padding: 20 }}>Waiting for depth data...</div>;

  return (
    <table style={S.table}>
      <thead>
        <tr>
          {['Exchange','Symbol','Mid','Bid 1%','Ask 1%','Bid 2%','Ask 2%','Imbalance'].map(h => (
            <th key={h} style={S.th}>{h}</th>
          ))}
        </tr>
      </thead>
      <tbody>
        {depth.map((d, i) => (
          <tr key={i}>
            <td style={{ ...S.td, color: '#777' }}>{d.exchange}</td>
            <td style={{ ...S.td, fontWeight: 700 }}>{d.symbol}</td>
            <td style={S.td}>${fmt(d.mid, 4)}</td>
            <td style={{ ...S.td, color: '#00d4aa' }}>{fmt(d.bid_depth_1pct, 4)}</td>
            <td style={{ ...S.td, color: '#ff4d6a' }}>{fmt(d.ask_depth_1pct, 4)}</td>
            <td style={{ ...S.td, color: '#00d4aa' }}>{fmt(d.bid_depth_2pct, 4)}</td>
            <td style={{ ...S.td, color: '#ff4d6a' }}>{fmt(d.ask_depth_2pct, 4)}</td>
            <td style={S.td}>
              <span style={{ color: imbalanceColor(d.imbalance), fontWeight: 700 }}>
                {d.imbalance >= 0 ? '+' : ''}{fmt(d.imbalance, 3)}
              </span>
              <div style={{ marginTop: 3 }}>
                <div style={S.bar(d.imbalance, d.imbalance >= 0 ? '#00d4aa' : '#ff4d6a')} />
              </div>
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
