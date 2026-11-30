import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import type { ReactNode } from "react";
import * as api from "./api";

interface AuthContextValue {
  ready: boolean;
  authEnabled: boolean;
  username: string | null;
  login: (username: string, password: string) => Promise<void>;
  logout: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [ready, setReady] = useState(false);
  const [authEnabled, setAuthEnabled] = useState(false);
  const [username, setUsername] = useState<string | null>(api.getStoredUsername());

  useEffect(() => {
    api.setUnauthorizedHandler(() => {
      api.clearToken();
      api.clearStoredUsername();
      setUsername(null);
    });

    let cancelled = false;
    void (async () => {
      try {
        const status = await api.getAuthStatus();
        if (cancelled) return;
        setAuthEnabled(status.auth_enabled);

        if (!status.auth_enabled) {
          api.clearToken();
          api.clearStoredUsername();
          setUsername(null);
          return;
        }

        if (!api.getToken()) {
          setUsername(null);
          return;
        }

        try {
          const me = await api.getMe();
          if (cancelled) return;
          api.storeUsername(me.username);
          setUsername(me.username);
        } catch {
          if (cancelled) return;
          api.clearToken();
          api.clearStoredUsername();
          setUsername(null);
        }
      } catch {
        if (cancelled) return;
        // Status endpoint unreachable: fall back to anonymous access so the UI still loads.
        setAuthEnabled(false);
        setUsername(null);
      } finally {
        if (!cancelled) setReady(true);
      }
    })();

    return () => {
      cancelled = true;
      api.setUnauthorizedHandler(null);
    };
  }, []);

  const login = useCallback(async (user: string, password: string) => {
    const result = await api.login(user, password);
    api.setToken(result.access_token);
    api.storeUsername(result.username);
    setUsername(result.username);
  }, []);

  const logout = useCallback(async () => {
    try {
      await api.logout();
    } catch {
      /* ignore logout failures - we clear local state regardless */
    }
    api.clearToken();
    api.clearStoredUsername();
    setUsername(null);
  }, []);

  const value = useMemo<AuthContextValue>(
    () => ({ ready, authEnabled, username, login, logout }),
    [ready, authEnabled, username, login, logout],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const context = useContext(AuthContext);
  if (!context) {
    throw new Error("useAuth must be used within an AuthProvider");
  }
  return context;
}
