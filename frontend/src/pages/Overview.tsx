import * as api from "../api";
import { usePoll, formatMb } from "../hooks";
import { Card } from "../components/Card";
import { ResourceBar } from "../components/ResourceBar";

function StatCard({
  label,
  value,
  tone,
}: {
  label: string;
  value: number | string;
  tone?: "ok" | "info" | "warn" | "bad";
}) {
  return (
    <div className={tone ? `stat-card ${tone}` : "stat-card"}>
      <div className="stat-value">{value}</div>
      <div className="stat-label">{label}</div>
    </div>
  );
}

export function Overview() {
  const overview = usePoll(() => api.getOverview(), [], 15000);
  const resources = usePoll(() => api.getHostResources(), [], 5000);
  const summary = usePoll(() => api.getSystemSummary(), [], 30000);

  return (
    <>
      <h1 className="section-title">Overview</h1>

      {overview.error ? (
        <div className="error-state">
          <span>{overview.error}</span>
          <button type="button" className="btn btn-sm" onClick={overview.reload}>
            Retry
          </button>
        </div>
      ) : null}

      <div className="stat-grid">
        <StatCard label="Total accounts" value={overview.data?.total_accounts ?? "\u2014"} />
        <StatCard label="Enabled accounts" value={overview.data?.enabled_accounts ?? "\u2014"} tone="ok" />
        <StatCard label="Active recordings" value={overview.data?.active_recordings ?? "\u2014"} tone="info" />
        <StatCard label="Queued" value={overview.data?.queued_recordings ?? "\u2014"} />
        <StatCard label="Completed" value={overview.data?.completed_recordings ?? "\u2014"} tone="ok" />
        <StatCard label="Failed" value={overview.data?.failed_recordings ?? "\u2014"} tone="bad" />
        <StatCard label="Total recordings" value={overview.data?.total_recordings ?? "\u2014"} />
      </div>

      <div className="grid-2">
        <Card
          title="Host resources"
          actions={
            resources.error ? (
              <button type="button" className="btn btn-sm" onClick={resources.reload}>
                Retry
              </button>
            ) : null
          }
        >
          {resources.error && !resources.data ? (
            <div className="error-text">{resources.error}</div>
          ) : resources.data ? (
            <>
              <ResourceBar label="CPU" percent={resources.data.cpu_percent} />
              <ResourceBar
                label="Memory"
                percent={resources.data.memory_percent}
                detail={`${formatMb(resources.data.memory_used_mb)} used / ${formatMb(
                  resources.data.memory_available_mb,
                )} available`}
              />
              <ResourceBar
                label="Disk"
                percent={resources.data.disk_percent}
                detail={`${formatMb(resources.data.disk_free_mb)} free of ${resources.data.disk_total_gb.toFixed(
                  1,
                )} GB`}
              />
              <div className="resource">
                <div className="resource-head">
                  <span className="resource-label">Active recordings</span>
                  <span className="resource-value">
                    {resources.data.active_recordings} / {resources.data.concurrency_limit}
                  </span>
                </div>
                <div className="resource-detail">
                  Queued: {resources.data.queued_recordings} &middot; Admission{" "}
                  {resources.data.admission_open ? "open" : "closed"}
                  {!resources.data.admission_open && resources.data.admission_reason
                    ? ` (${resources.data.admission_reason})`
                    : ""}
                </div>
              </div>
            </>
          ) : (
            <div className="empty-state">
              <span className="spinner" /> Loading resources&hellip;
            </div>
          )}
        </Card>

        <Card
          title="System status"
          actions={
            summary.error ? (
              <button type="button" className="btn btn-sm" onClick={summary.reload}>
                Retry
              </button>
            ) : null
          }
        >
          {summary.error && !summary.data ? (
            <div className="error-text">{summary.error}</div>
          ) : summary.data ? (
            <div className="sys-list">
              <div className="sys-item">
                <span className={summary.data.recorder_available ? "dot dot-ok" : "dot dot-bad"} />
                <span className="sys-name">Recorder</span>
                <span className="sys-detail">
                  {summary.data.recorder_available ? "available" : "unavailable"}
                </span>
                <span className="sys-version">backend {summary.data.backend_status}</span>
              </div>
              <div className="sys-item">
                <span className={summary.data.database.available ? "dot dot-ok" : "dot dot-bad"} />
                <span className="sys-name">Database</span>
                <span className="sys-detail">{summary.data.database.name}</span>
                <span className="sys-version">{summary.data.database.version ?? ""}</span>
              </div>
              {summary.data.database.detail ? (
                <div className="sys-item">
                  <span className="dot" style={{ visibility: "hidden" }} />
                  <span className="sys-detail" style={{ minWidth: 100 }}>
                    {summary.data.database.detail}
                  </span>
                </div>
              ) : null}
              {summary.data.components.map((component) => (
                <div className="sys-item" key={component.name}>
                  <span className={component.available ? "dot dot-ok" : "dot dot-bad"} />
                  <span className="sys-name">{component.name}</span>
                  <span className="sys-detail">{component.detail ?? ""}</span>
                  <span className="sys-version">{component.version ?? ""}</span>
                </div>
              ))}
            </div>
          ) : (
            <div className="empty-state">
              <span className="spinner" /> Loading system status&hellip;
            </div>
          )}
        </Card>
      </div>
    </>
  );
}
