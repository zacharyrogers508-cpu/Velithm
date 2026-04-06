/**
 * OrderBookPanel.jsx — Live order book viewer
 */
import React, { useState } from 'react';
import { useWebSocket } from '../hooks/useWebSocket';
import { fmt } from '../utils/format';

const SYMBOLS   = ['BTC-USD', 'ETH-USD', 'SOL-USD'];
const EXCHANGES = ['coinbase', 'kraken', 'binance'];

const S = {
  controls: { display: 'flex', gap: 10, marginBottom: 14 },
  sel: {
    background: '#13131f', border: '1px solid #1e1e2e', borderRadius: 4,
    color: '#e0e0f0', padding: '5px 10px', fontFamily: 'inherit', fontSize: 13,
  },
  grid: { display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12 },
  side: { background: '#13131f', border: '1px solid #1e1e2e', borderRadius: 6, overflow: 'hidden' },
  hdr:  (color) => ({ padding: '8px 12px', background: color, fontSize: 11, fontWeight: 700, letterSpacing: '0.08em', color: '#fff' }),
  row:  { display: 'flex', justifyContent: 'space-between', padding: '4px 12px', fontSize: 13 },
  price:(c) => ({ color: c, fontWeight: 600, fontVariantNumeric: 'tabular-nums' }),
  qty:  { color: '#666' },
  mid:  { textAlign: 'center', padding: '10px', color: '#e0e0f0', fontWeight: 700, fontSize: 16, borderTop: '1px solid #1e1e2e', borderBottom: '1px solid #1e1e2e' },
};

export default function OrderBookPanel({ apiBase }) {
  const wsBase = apiBase.replace(/^http/, 'ws');
  const [symbol,   setSymbol]   = useState('BTC-USD');
  const [exchange, setExchange] = useState('coinbase');
  const [books,    setBooks]    = useState([]);

  useWebSocket(`${wsBase}/ws/books`, {
    onMessage: (msg) => setBooks(msg.books || []),
  });

  const book = books.find(b => b.symbol === symbol && b.exchange === exchange);
  const bids = (book?.bids || []).slice(0, 12);
  const asks = (book?.asks || []).slice(0, 12);
  const mid  = book?.mid;

  return (
    <div>
      <div style={S.controls}>
        <select style={S.sel} value={symbol}   onChange={e => setSymbol(e.target.value)}>
          {SYMBOLS.map(s => <option key={s}>{s}</option>)}
        </select>
        <select style={S.sel} value={exchange} onChange={e => setExchange(e.target.value)}>
          {EXCHANGES.map(e => <option key={e}>{e}</option>)}
        </select>
      </div>

      {mid && <div style={S.mid}>${fmt(mid, 4)}</div>}

      <div style={S.grid}>
        <div style={S.side}>
          <div style={S.hdr('#003a28')}>BIDS</div>
          {bids.map(([p, q], i) => (
            <div key={i} style={S.row}>
              <span style={S.price('#00d4aa')}>${fmt(p, 4)}</span>
              <span style={S.qty}>{fmt(q, 6)}</span>
            </div>
          ))}
        </div>
        <div style={S.side}>
          <div style={S.hdr('#3a0018')}>ASKS</div>
          {asks.map(([p, q], i) => (
            <div key={i} style={S.row}>
              <span style={S.price('#ff4d6a')}>${fmt(p, 4)}</span>
              <span style={S.qty}>{fmt(q, 6)}</span>
            </div>
          ))}
        </div>
      </div>

      {!book && (
        <div style={{ color: '#444', padding: 20, textAlign: 'center' }}>
          No book data for {symbol} / {exchange}
        </div>
      )}
    </div>
  );
}
