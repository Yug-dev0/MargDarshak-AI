/**
 * Custom hook for WebSocket connection to the backend.
 * Receives live telemetry and incident updates.
 */
import { useEffect, useRef, useState } from 'react';

// Derive the WebSocket URL from the current page origin so the connection goes
// through the Vite dev proxy on whatever port Vite picked. VITE_WS_URL can
// override this in production (e.g. wss://api.margdarshak.gov.in/ws).
function getWsUrl() {
  if (import.meta.env.VITE_WS_URL) return import.meta.env.VITE_WS_URL;
  if (import.meta.env.VITE_API_URL) {
    const baseUrl = import.meta.env.VITE_API_URL.replace(/\/$/, '');
    return baseUrl.replace(/^http/, 'ws') + '/ws';
  }
  const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
  return `${protocol}//${window.location.host}/ws`;
}
const RECONNECT_INTERVAL = 3000;

export function useWebSocket(onMessage) {
  const [isConnected, setIsConnected] = useState(false);
  const onMessageRef = useRef(onMessage);

  // Keep callback ref current without triggering reconnect
  useEffect(() => {
    onMessageRef.current = onMessage;
  }, [onMessage]);

  useEffect(() => {
    let ws;
    let reconnectTimer;
    let closed = false;

    function openSocket() {
      if (closed) return;
      ws = new WebSocket(getWsUrl());

      ws.onopen = () => {
        console.log('[WS] Connected');
        setIsConnected(true);
        if (reconnectTimer) {
          clearTimeout(reconnectTimer);
          reconnectTimer = null;
        }
      };

      ws.onmessage = (event) => {
        try {
          const data = JSON.parse(event.data);
          onMessageRef.current?.(data);
        } catch (err) {
          console.error('[WS] Parse error:', err);
        }
      };

      ws.onclose = () => {
        console.log('[WS] Disconnected — reconnecting...');
        setIsConnected(false);
        if (!closed) {
          reconnectTimer = setTimeout(openSocket, RECONNECT_INTERVAL);
        }
      };

      ws.onerror = (err) => {
        console.error('[WS] Error:', err);
        ws.close();
      };
    }

    openSocket();

    return () => {
      closed = true;
      if (reconnectTimer) clearTimeout(reconnectTimer);
      if (ws) {
        ws.onclose = null; // prevent reconnect on unmount
        ws.close();
      }
    };
  }, []);

  return { isConnected };
}
