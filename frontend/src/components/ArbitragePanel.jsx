/**
 * ArbitragePanel.jsx — Live cross-exchange arbitrage opportunities
 */
import React, { useState } from 'react';
import { useWebSocket } from '../hooks/useWebSocket';
import { fmt, fmtTs } from '../utils/format';

const S = {
  table: { width: '100%', borderCollapse: 'collapse' },
  th: { textAlign: 'left', padding: '6px 12px', borderBottom: '1px solid #1e1e2e', fontSize: 10, color: '#555', letterSpacing: '0.08em', textTransform: 'uppercase' },
  td: { padding: '8px 12px', borderBottom: '1px solid #13131f', fontSize: 13 },
  badge: (edge) => ({
    display: 'inline-block', borderRadius: 4, padding: '2px 8px',
    fontSize: 11, fontWeight: 700,
    background: edge >= 20 ? '#002a1a' : edge >= 10 ? '#1a2a00' : '#1a1a00',
    color:      edge >= 20 ? '#00d4aa' : edge >= 10 ? '#aaff00' : '#ffdd00',
  }),
  empty: { color: '#444', padding: '24px', textAlign: 'center' },
  dot: { display: 'inline-block', width: 7, height: 7, borderRadius: '50%', background: '#00d4aa', marginRight: 6 },
};

export default function ArbitragePanel({ apiBase }) {
  const wsBase = apiBase.replace(/^http/, 'ws');
  const [opps, setOpps] = useState([]);
  const connected = useWebSocket(`${wsBase}/ws/arbitrage`, {
    onMessage: (msg) => setOpps(msg.opportunities || []),
  });

  return (
    <div>
      <div style={{ marginBottom: 12, fontSize: 12, color: '#555' }}>
        <span style={S.dot} />{connected ? 'LIVE' : 'CONNECTING'} — updates every 2s
      </div>
      <table style={S.table}>
        <thead>
          <tr>
            {['Symbol','Buy On','Ask','Sell On','Bid','Edge','Time'].map(h => (
              <th key={h} style={S.th}>{h}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {opps.length === 0 && (
            <tr><td colSpan={7} style={S.empty}>No arbitrage opportunities above threshold</td></tr>
          )}
          {opps.map((o, i) => (
            <tr key={i}>
              <td style={{ ...S.td, fontWeight: 700 }}>{o.symbol}</td>
              <td style={{ ...S.td, color: '#00d4aa' }}>{o.buy_exchange}</td>
              <td style={S.td}>${fmt(o.buy_price, 4)}</td>
              <td style={{ ...S.td, color: '#ff4d6a' }}>{o.sell_exchange}</td>
              <td style={S.td}>${fmt(o.sell_price, 4)}</td>
              <td style={S.td}><span style={S.badge(o.edge_bps)}>{fmt(o.edge_bps, 2)} bps</span></td>
              <td style={{ ...S.td, color: '#555' }}>{fmtTs(o.timestamp)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
