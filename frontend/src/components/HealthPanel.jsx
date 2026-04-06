/**
 * HealthPanel.jsx — System & feed health monitor
 */
import React, { useState } from 'react';
import { useWebSocket } from '../hooks/useWebSocket';
import { fmt } from '../utils/format';

const dot = (ok) => ({
  display: 'inline-block', width: 8, height: 8, borderRadius: '50%',
  background: ok ? '#00d4aa' : '#ff4d6a', marginRight: 8,
});

const S = {
  grid: { display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(260px, 1fr))', gap: 12 },
  card: { background: '#13131f', border: '1px solid #1e1e2e', borderRadius: 8, padding: '14px 18px' },
  title: { fontSize: 12, fontWeight: 700, color: '#777', letterSpacing: '0.08em', textTransform: 'uppercase', marginBottom: 10 },
  row: { display: 'flex', justifyContent: 'space-between', marginBottom: 5, fontSize: 13 },
  lbl: { color: '#555' },
  val: { color: '#e0e0f0' },
};

export default function HealthPanel({ apiBase }) {
  const wsBase = apiBase.replace(/^http/, 'ws');
  const [health, setHealth] = useState(null);

  useWebSocket(`${wsBase}/ws/health`, {
    onMessage: (msg) => setHealth(msg),
  });

  if (!health) return <div style={{ color: '#444', padding: 20 }}>Connecting...</div>;

  const exchanges = Object.entries(health.observability?.per_exchange || {});
  const books     = health.books || {};
  const obs       = health.observability || {};

  return (
    <div>
      {/* System overview */}
      <div style={{ ...S.card, marginBottom: 14 }}>
        <div style={S.title}>System</div>
        <div style={S.row}>
          <span style={S.lbl}>Status</span>
          <span><span style={dot(health.status === 'ok')} />{health.status || '—'}</span>
        </div>
        <div style={S.row}>
          <span style={S.lbl}>Uptime</span>
          <span style={S.val}>{fmt(obs.uptime_sec, 0)}s</span>
        </div>
        <div style={S.row}>
          <span style={S.lbl}>Total Events</span>
          <span style={S.val}>{obs.total_events || 0}</span>
        </div>
        <div style={S.row}>
          <span style={S.lbl}>Books Valid / Total</span>
          <span style={S.val}>{books.valid} / {books.total_books}</span>
        </div>
        <div style={S.row}>
          <span style={S.lbl}>Stale / Resync</span>
          <span style={{ color: books.stale > 0 ? '#ff4d6a' : '#888' }}>
            {books.stale} / {books.needs_resync}
          </span>
        </div>
      </div>

      {/* Per-exchange */}
      <div style={S.grid}>
        {exchanges.map(([ex, info]) => (
          <div key={ex} style={S.card}>
            <div style={S.title}>
              <span style={dot(!info.stale)} />{ex}
            </div>
            <div style={S.row}>
              <span style={S.lbl}>Last msg</span>
              <span style={{ color: info.stale ? '#ff4d6a' : '#e0e0f0' }}>
                {info.last_event_sec_ago != null ? `${fmt(info.last_event_sec_ago, 1)}s ago` : 'never'}
              </span>
            </div>
            <div style={S.row}>
              <span style={S.lbl}>Events</span>
              <span style={S.val}>{info.total_events || 0}</span>
            </div>
            <div style={S.row}>
              <span style={S.lbl}>Errors</span>
              <span style={{ color: info.errors > 0 ? '#ff4d6a' : '#888' }}>{info.errors}</span>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
