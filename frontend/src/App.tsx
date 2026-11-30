import { useState } from "react";
import { AuthProvider, useAuth } from "./auth";
import { RealtimeProvider } from "./realtime";
import { ToastProvider } from "./components/Toast";
import { Layout } from "./components/Layout";
import type { PageKey } from "./components/Layout";
import { Login } from "./pages/Login";
import { Overview } from "./pages/Overview";
import { Accounts } from "./pages/Accounts";
import { Recordings } from "./pages/Recordings";
import { Queue } from "./pages/Queue";
import { Settings } from "./pages/Settings";
import { getToken } from "./api";

function Dashboard() {
  const { ready, authEnabled, username } = useAuth();
  const [page, setPage] = useState<PageKey>("overview");

  if (!ready) {
    return (
      <div className="boot">
        <span className="spinner" /> Loading&hellip;
      </div>
    );
  }

  const authenticated = !authEnabled || username !== null;
  if (!authenticated) {
    return <Login />;
  }

  return (
    <RealtimeProvider token={authEnabled ? getToken() : null} enabled>
      <Layout page={page} onNavigate={setPage}>
        {page === "overview" ? <Overview /> : null}
        {page === "accounts" ? <Accounts /> : null}
        {page === "recordings" ? <Recordings /> : null}
        {page === "queue" ? <Queue /> : null}
        {page === "settings" ? <Settings /> : null}
      </Layout>
    </RealtimeProvider>
  );
}

export function App() {
  return (
    <ToastProvider>
      <AuthProvider>
        <Dashboard />
      </AuthProvider>
    </ToastProvider>
  );
}
