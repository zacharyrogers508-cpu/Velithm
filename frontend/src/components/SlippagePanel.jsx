/**
 * SlippagePanel.jsx — Execution cost / slippage estimator
 */
import React, { useState, useEffect } from 'react';
import { fmt } from '../utils/format';

const S = {
  controls: { display: 'flex', gap: 10, alignItems: 'center', marginBottom: 14 },
  lbl: { color: '#555', fontSize: 12 },
  input: { background: '#13131f', border: '1px solid #1e1e2e', borderRadius: 4, color: '#e0e0f0', padding: '5px 10px', fontFamily: 'inherit', fontSize: 13, width: 120 },
  table: { width: '100%', borderCollapse: 'collapse' },
  th: { textAlign: 'left', padding: '6px 12px', borderBottom: '1px solid #1e1e2e', fontSize: 10, color: '#555', letterSpacing: '0.08em', textTransform: 'uppercase' },
  td: { padding: '7px 12px', borderBottom: '1px solid #13131f', fontSize: 13 },
};

export default function SlippagePanel({ apiBase }) {
  const [notional, setNotional] = useState(10000);
  const [data,     setData]     = useState([]);
  const [loading,  setLoading]  = useState(false);

  const fetch_ = async () => {
    setLoading(true);
    try {
      const res = await fetch(`${apiBase}/marketslippage?notional=${notional}`);
      const json = await res.json();
      setData(json.slippage || []);
    } catch (_) {}
    setLoading(false);
  };

  useEffect(() => { fetch_(); }, [notional, apiBase]);
  useEffect(() => {
    const t = setInterval(fetch_, 5000);
    return () => clearInterval(t);
  }, [notional, apiBase]);

  return (
    <div>
      <div style={S.controls}>
        <span style={S.lbl}>Notional (USDC)</span>
        <input
          style={S.input}
          type="number"
          value={notional}
          onChange={e => setNotional(Number(e.target.value))}
        />
        {loading && <span style={{ color: '#444', fontSize: 12 }}>updating...</span>}
      </div>
      <table style={S.table}>
        <thead>
          <tr>
            {['Exchange','Symbol','Buy Slippage','Sell Slippage','Avg Fill Buy','Avg Fill Sell'].map(h => (
              <th key={h} style={S.th}>{h}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {data.length === 0 && (
            <tr><td colSpan={6} style={{ color: '#444', padding: 20, textAlign: 'center' }}>No data</td></tr>
          )}
          {data.map((d, i) => (
            <tr key={i}>
              <td style={{ ...S.td, color: '#777' }}>{d.exchange}</td>
              <td style={{ ...S.td, fontWeight: 700 }}>{d.symbol}</td>
              <td style={{ ...S.td, color: d.buy_slippage_bps < 5 ? '#00d4aa' : '#ffdd00' }}>
                {fmt(d.buy_slippage_bps, 2)} bps
              </td>
              <td style={{ ...S.td, color: d.sell_slippage_bps < 5 ? '#00d4aa' : '#ffdd00' }}>
                {fmt(d.sell_slippage_bps, 2)} bps
              </td>
              <td style={S.td}>${fmt(d.avg_fill_buy, 4)}</td>
              <td style={S.td}>${fmt(d.avg_fill_sell, 4)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
