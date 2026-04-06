export const fmt    = (n, d = 2) => (typeof n === 'number' ? n.toFixed(d) : '—');
export const fmtK   = (n) => n >= 1000 ? `${(n/1000).toFixed(1)}k` : fmt(n, 2);
export const pnlClr = (v) => (v > 0 ? '#00d4aa' : v < 0 ? '#ff4d6a' : '#888');
export const fmtTs  = (ts) => new Date(ts * 1000).toLocaleTimeString();
export const fmtBps = (v) => `${fmt(v, 2)} bps`;
