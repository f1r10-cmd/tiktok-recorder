import type { ReactNode } from "react";
import { useAuth } from "../auth";
import { useRealtime } from "../realtime";

export type PageKey = "overview" | "accounts" | "recordings" | "queue" | "settings";

const NAV_ITEMS: { key: PageKey; label: string }[] = [
  { key: "overview", label: "Overview" },
  { key: "accounts", label: "Accounts" },
  { key: "recordings", label: "Recordings" },
  { key: "queue", label: "Queue" },
  { key: "settings", label: "Settings" },
];

export function Layout({
  page,
  onNavigate,
  children,
}: {
  page: PageKey;
  onNavigate: (page: PageKey) => void;
  children: ReactNode;
}) {
  const { connected } = useRealtime();
  const { username, logout } = useAuth();

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="brand">TikTok Recorder</div>
        <nav className="nav">
          {NAV_ITEMS.map((item) => (
            <button
              key={item.key}
              type="button"
              className={item.key === page ? "nav-item active" : "nav-item"}
              onClick={() => onNavigate(item.key)}
            >
              {item.label}
            </button>
          ))}
        </nav>
      </aside>
      <div className="main">
        <header className="topbar">
          <div className="topbar-title">Management</div>
          <div className="topbar-right">
            <span className={connected ? "conn conn-live" : "conn conn-polling"}>
              <span className="conn-dot" />
              {connected ? "live" : "polling"}
            </span>
            {username ? <span className="user">{username}</span> : null}
            <button type="button" className="btn btn-ghost btn-sm" onClick={() => void logout()}>
              Logout
            </button>
          </div>
        </header>
        <main className="content">{children}</main>
      </div>
    </div>
  );
}
