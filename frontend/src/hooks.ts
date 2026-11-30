import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError } from "./api";
import { useRealtime } from "./realtime";

export function errorMessage(error: unknown): string {
  if (error instanceof ApiError) return error.message;
  if (error instanceof Error) return error.message;
  return String(error);
}

export interface PollResult<T> {
  data: T | null;
  loading: boolean;
  error: string | null;
  reload: () => void;
}

/**
 * Fetches on mount, whenever `deps` change, whenever a realtime event arrives,
 * and on an optional interval. Realtime / interval refreshes are silent (no spinner).
 */
export function usePoll<T>(
  fetcher: () => Promise<T>,
  deps: unknown[] = [],
  intervalMs = 0,
): PollResult<T> {
  const { lastEvent } = useRealtime();
  const [data, setData] = useState<T | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const fetcherRef = useRef(fetcher);
  const mountedRef = useRef(true);

  useEffect(() => {
    fetcherRef.current = fetcher;
  });

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
    };
  }, []);

  const run = useCallback(async (silent: boolean) => {
    if (!silent) setLoading(true);
    try {
      const result = await fetcherRef.current();
      if (!mountedRef.current) return;
      setData(result);
      setError(null);
    } catch (err) {
      if (!mountedRef.current) return;
      setError(errorMessage(err));
    } finally {
      if (mountedRef.current && !silent) setLoading(false);
    }
  }, []);

  // Initial load and dependency changes.
  useEffect(() => {
    void run(false);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps);

  // Realtime change signal (silent).
  useEffect(() => {
    if (lastEvent === 0) return;
    void run(true);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [lastEvent]);

  // Optional explicit polling interval (silent).
  useEffect(() => {
    if (!intervalMs) return;
    const id = window.setInterval(() => {
      void run(true);
    }, intervalMs);
    return () => window.clearInterval(id);
  }, [intervalMs, run]);

  const reload = useCallback(() => {
    void run(false);
  }, [run]);

  return { data, loading, error, reload };
}

export function formatDateTime(value: string | null | undefined): string {
  if (!value) return "\u2014";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleString();
}

export function formatTime(value: string | null | undefined): string {
  if (!value) return "\u2014";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleTimeString();
}

export function formatDuration(seconds: number | null | undefined): string {
  if (seconds === null || seconds === undefined) return "\u2014";
  const total = Math.max(0, Math.floor(seconds));
  const hours = Math.floor(total / 3600);
  const minutes = Math.floor((total % 3600) / 60);
  const secs = total % 60;
  if (hours > 0) {
    return `${hours}:${String(minutes).padStart(2, "0")}:${String(secs).padStart(2, "0")}`;
  }
  return `${minutes}:${String(secs).padStart(2, "0")}`;
}

export function formatBytes(bytes: number | null | undefined): string {
  if (bytes === null || bytes === undefined) return "\u2014";
  if (bytes < 1024) return `${bytes} B`;
  const units = ["KB", "MB", "GB", "TB"];
  let value = bytes / 1024;
  let index = 0;
  while (value >= 1024 && index < units.length - 1) {
    value /= 1024;
    index += 1;
  }
  return `${value.toFixed(1)} ${units[index]}`;
}

export function formatMb(megabytes: number | null | undefined): string {
  if (megabytes === null || megabytes === undefined) return "\u2014";
  if (megabytes >= 1024) return `${(megabytes / 1024).toFixed(1)} GB`;
  return `${Math.round(megabytes)} MB`;
}
