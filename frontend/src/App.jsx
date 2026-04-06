/**
 * App.jsx — Velithm Terminal
 * Main tabbed terminal layout connecting all panels.
 */
import React, { useState, Component } from 'react';

// ── Error boundary — catches crashes in panels so the whole app doesn't blank ─
class PanelBoundary extends Component {
  constructor(props) { super(props); this.state = { error: null }; }
  static getDerivedStateFromError(error) { return { error }; }
  render() {
    if (this.state.error) {
      return (
        <div style={{ color: '#ff4d6a', padding: 24, fontFamily: 'monospace', fontSize: 13 }}>
          Panel error: {this.state.error.message}
          <br />
          <button
            onClick={() => this.setState({ error: null })}
            style={{ marginTop: 12, background: 'none', border: '1px solid #ff4d6a', color: '#ff4d6a', padding: '4px 12px', cursor: 'pointer', fontFamily: 'inherit' }}
          >
            Retry
          </button>
        </div>
      );
    }
    return this.props.children;
  }
}

import MarketOverview    from './components/MarketOverview';
import OrderBookPanel    from './components/OrderBookPanel';
import ArbitragePanel    from './components/ArbitragePanel';
import DepthPanel        from './components/DepthPanel';
import SlippagePanel     from './components/SlippagePanel';
import HealthPanel       from './components/HealthPanel';
import PaperTradingPanel from './components/PaperTradingPanel';

// If VITE_API_BASE is set in a .env file it takes precedence, otherwise default to localhost
const API_BASE = (typeof import.meta.env !== 'undefined' && import.meta.env.VITE_API_BASE)
  ? import.meta.env.VITE_API_BASE
  : 'http://localhost:8000';

const TABS = [
  { id: 'overview',  label: 'Market Overview' },
  { id: 'orderbook', label: 'Order Book' },
  { id: 'arbitrage', label: 'Arbitrage' },
  { id: 'depth',     label: 'Depth' },
  { id: 'slippage',  label: 'Slippage' },
  { id: 'paper',     label: 'Paper Trading' },
  { id: 'health',    label: 'Health' },
];

const S = {
  root: {
    minHeight: '100vh',
    background: '#0a0a12',
    color: '#e0e0f0',
    fontFamily: "'JetBrains Mono', 'Fira Code', 'Cascadia Code', monospace",
  },
  topbar: {
    display: 'flex', alignItems: 'center', justifyContent: 'space-between',
    padding: '0 24px', height: 52,
    background: '#0f0f1a', borderBottom: '1px solid #1e1e2e',
  },
  logo: { fontSize: 16, fontWeight: 800, letterSpacing: '0.12em', color: '#00d4aa' },
  subtitle: { fontSize: 11, color: '#333', marginTop: 2, letterSpacing: '0.06em' },
  tabs: {
    display: 'flex', padding: '0 24px', gap: 2,
    background: '#0d0d1a', borderBottom: '1px solid #1e1e2e',
  },
  tab: (active) => ({
    padding: '10px 18px',
    fontSize: 12,
    fontWeight: active ? 700 : 400,
    color: active ? '#00d4aa' : '#555',
    cursor: 'pointer',
    letterSpacing: '0.06em',
    userSelect: 'none',
    transition: 'color 0.15s',
    fontFamily: 'inherit',
    background: 'none',
    border: 'none',
    borderBottom: active ? '2px solid #00d4aa' : '2px solid transparent',
    outline: 'none',
  }),
  content: { padding: '24px' },
};

export default function App() {
  const [tab, setTab] = useState('overview');

  const renderTab = () => {
    switch (tab) {
      case 'overview':  return <MarketOverview    apiBase={API_BASE} />;
      case 'orderbook': return <OrderBookPanel    apiBase={API_BASE} />;
      case 'arbitrage': return <ArbitragePanel    apiBase={API_BASE} />;
      case 'depth':     return <DepthPanel        apiBase={API_BASE} />;
      case 'slippage':  return <SlippagePanel     apiBase={API_BASE} />;
      case 'paper':     return <PaperTradingPanel apiBase={API_BASE} />;
      case 'health':    return <HealthPanel       apiBase={API_BASE} />;
      default:          return null;
    }
  };

  return (
    <div style={S.root}>
      {/* Top bar */}
      <div style={S.topbar}>
        <div>
          <div style={S.logo}>VELITHM</div>
          <div style={S.subtitle}>REAL-TIME LIQUIDITY INTELLIGENCE</div>
        </div>
        <div style={{ fontSize: 11, color: '#333' }}>
          {API_BASE}
        </div>
      </div>

      {/* Tabs */}
      <div style={S.tabs}>
        {TABS.map(t => (
          <button
            key={t.id}
            style={S.tab(tab === t.id)}
            onClick={() => setTab(t.id)}
          >
            {t.label}
            {t.id === 'paper' && (
              <span style={{
                marginLeft: 6, background: '#003a28', color: '#00d4aa',
                fontSize: 9, borderRadius: 3, padding: '1px 5px', fontWeight: 700,
              }}>LIVE</span>
            )}
          </button>
        ))}
      </div>

      {/* Content */}
      <div style={S.content}>
        <PanelBoundary key={tab}>
          {renderTab()}
        </PanelBoundary>
      </div>
    </div>
  );
}
