/**
 * useWebSocket.js — Generic auto-reconnecting WebSocket hook
 */
import { useEffect, useRef, useState } from 'react';

export function useWebSocket(url, { onMessage, enabled = true } = {}) {
  const [connected, setConnected] = useState(false);
  const wsRef     = useRef(null);
  const timerRef  = useRef(null);

  useEffect(() => {
    if (!enabled || !url) return;

    const connect = () => {
      const ws = new WebSocket(url);
      wsRef.current = ws;

      ws.onopen  = () => setConnected(true);
      ws.onclose = () => {
        setConnected(false);
        timerRef.current = setTimeout(connect, 3000);
      };
      ws.onerror = () => ws.close();
      ws.onmessage = (e) => {
        try { onMessage && onMessage(JSON.parse(e.data)); }
        catch (_) {}
      };
    };

    connect();
    return () => {
      clearTimeout(timerRef.current);
      wsRef.current?.close();
    };
  }, [url, enabled]);

  return connected;
}
