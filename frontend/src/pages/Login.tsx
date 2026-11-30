import { useState } from "react";
import type { FormEvent } from "react";
import { useAuth } from "../auth";
import { errorMessage } from "../hooks";

export function Login() {
  const { login, authEnabled } = useAuth();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await login(username.trim(), password);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="login-screen">
      <div className="login-card">
        <h1>TikTok Recorder</h1>
        <div className="subtitle">Sign in to the management platform</div>

        {!authEnabled ? (
          <div className="notice warn">
            Authentication is disabled on the backend. You can continue to the dashboard directly.
          </div>
        ) : (
          <form className="login-form" onSubmit={submit}>
            <div className="field">
              <label htmlFor="login-username">Username</label>
              <input
                id="login-username"
                type="text"
                autoComplete="username"
                value={username}
                onChange={(event) => setUsername(event.target.value)}
                required
              />
            </div>
            <div className="field">
              <label htmlFor="login-password">Password</label>
              <input
                id="login-password"
                type="password"
                autoComplete="current-password"
                value={password}
                onChange={(event) => setPassword(event.target.value)}
                required
              />
            </div>
            {error ? <div className="error-text">{error}</div> : null}
            <button type="submit" className="btn btn-primary" disabled={busy}>
              {busy ? <span className="spinner" /> : "Sign in"}
            </button>
          </form>
        )}
      </div>
    </div>
  );
}
