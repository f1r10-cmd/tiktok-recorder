import { createContext, useContext, useEffect, useRef, useState } from "react";
import type { ReactNode } from "react";

const IGNORED_EVENT_TYPES = new Set(["ping", "connection.ready"]);
const MAX_BACKOFF_MS = 30000;
const POLL_FALLBACK_MS = 5000;

interface RealtimeContextValue {
  connected: boolean;
  lastEvent: number;
}

const RealtimeContext = createContext<RealtimeContextValue>({ connected: false, lastEvent: 0 });

export function RealtimeProvider({
  token,
  enabled,
  children,
}: {
  token: string | null;
  enabled: boolean;
  children: ReactNode;
}) {
  const [connected, setConnected] = useState(false);
  const [lastEvent, setLastEvent] = useState(0);

  const socketRef = useRef<WebSocket | null>(null);
  const attemptsRef = useRef(0);
  const timerRef = useRef<number | null>(null);
  const closedRef = useRef(false);

  useEffect(() => {
    if (!enabled) {
      setConnected(false);
      return;
    }

    closedRef.current = false;

    function schedule(): void {
      if (closedRef.current) return;
      const attempt = attemptsRef.current;
      attemptsRef.current += 1;
      const delay = Math.min(MAX_BACKOFF_MS, 1000 * Math.pow(2, attempt));
      timerRef.current = window.setTimeout(connect, delay);
    }

    function connect(): void {
      if (closedRef.current) return;
      const protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
      const url = `${protocol}//${window.location.host}/ws/events?token=${encodeURIComponent(token ?? "")}`;

      let socket: WebSocket;
      try {
        socket = new WebSocket(url);
      } catch {
        schedule();
        return;
      }

      socketRef.current = socket;

      socket.onopen = () => {
        attemptsRef.current = 0;
        setConnected(true);
      };

      socket.onmessage = (event) => {
        let eventType: string | null = null;
        try {
          const payload = JSON.parse(String(event.data)) as { type?: string };
          eventType = typeof payload?.type === "string" ? payload.type : null;
        } catch {
          eventType = null;
        }
        if (eventType && IGNORED_EVENT_TYPES.has(eventType)) return;
        setLastEvent((count) => count + 1);
      };

      socket.onclose = () => {
        setConnected(false);
        schedule();
      };

      socket.onerror = () => {
        try {
          socket.close();
        } catch {
          /* ignore */
        }
      };
    }

    connect();

    return () => {
      closedRef.current = true;
      if (timerRef.current !== null) {
        window.clearTimeout(timerRef.current);
        timerRef.current = null;
      }
      const socket = socketRef.current;
      socketRef.current = null;
      if (socket) {
        try {
          socket.close();
        } catch {
          /* ignore */
        }
      }
      setConnected(false);
    };
  }, [enabled, token]);

  // Polling fallback: while the socket is not connected, nudge subscribers every 5s.
  useEffect(() => {
    if (connected || !enabled) return;
    const id = window.setInterval(() => setLastEvent((count) => count + 1), POLL_FALLBACK_MS);
    return () => window.clearInterval(id);
  }, [connected, enabled]);

  return (
    <RealtimeContext.Provider value={{ connected, lastEvent }}>
      {children}
    </RealtimeContext.Provider>
  );
}

export function useRealtime(): RealtimeContextValue {
  return useContext(RealtimeContext);
}
