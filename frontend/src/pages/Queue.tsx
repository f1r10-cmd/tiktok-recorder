import { useState } from "react";
import * as api from "../api";
import type { Recording } from "../types";
import { errorMessage, formatDateTime, usePoll } from "../hooks";
import { Card } from "../components/Card";
import { DataTable, type Column } from "../components/Table";
import { StatusBadge } from "../components/StatusBadge";
import { ConfirmDialog } from "../components/ConfirmDialog";
import { useToast } from "../components/Toast";

export function Queue() {
  const toast = useToast();
  const status = usePoll(() => api.getQueueStatus(), [], 5000);
  const queue = usePoll(() => api.getQueue(), [], 5000);

  const [drafts, setDrafts] = useState<Record<number, number>>({});
  const [cancelTarget, setCancelTarget] = useState<Recording | null>(null);

  const rows = queue.data ?? [];

  const runAction = async (fn: () => Promise<unknown>, success: string) => {
    try {
      await fn();
      toast.push(success, "success");
      queue.reload();
      status.reload();
    } catch (err) {
      toast.push(errorMessage(err), "error");
    }
  };

  const savePriority = async (recording: Recording) => {
    const value = drafts[recording.id] ?? recording.priority;
    await runAction(() => api.updateRecordingPriority(recording.id, value), "Priority updated");
    setDrafts((prev) => {
      const next = { ...prev };
      delete next[recording.id];
      return next;
    });
  };

  const columns: Column<Recording>[] = [
    { key: "position", header: "#", render: (row) => rows.indexOf(row) + 1 },
    { key: "id", header: "ID", render: (row) => row.id },
    { key: "account", header: "Account", render: (row) => row.account_username ?? `#${row.account_id}` },
    { key: "status", header: "Status", render: (row) => <StatusBadge status={row.status} /> },
    { key: "priority", header: "Priority", render: (row) => row.priority },
    { key: "trigger", header: "Trigger", render: (row) => row.trigger },
    { key: "created", header: "Created", render: (row) => formatDateTime(row.created_at) },
    {
      key: "actions",
      header: "Actions",
      render: (row) => (
        <div className="btn-row">
          <input
            type="number"
            style={{ width: 72 }}
            value={drafts[row.id] ?? row.priority}
            onChange={(event) =>
              setDrafts((prev) => ({
                ...prev,
                [row.id]: event.target.value === "" ? 0 : Number(event.target.value),
              }))
            }
          />
          <button
            type="button"
            className="btn btn-sm"
            disabled={drafts[row.id] === undefined}
            onClick={() => void savePriority(row)}
          >
            Save
          </button>
          <button type="button" className="btn btn-sm btn-danger" onClick={() => setCancelTarget(row)}>
            Cancel
          </button>
        </div>
      ),
    },
  ];

  return (
    <>
      <h1 className="section-title">Queue</h1>

      <Card
        title="Admission status"
        actions={
          <button
            type="button"
            className="btn btn-sm"
            onClick={() => {
              status.reload();
              queue.reload();
            }}
          >
            Refresh
          </button>
        }
      >
        {status.error && !status.data ? (
          <div className="error-text">{status.error}</div>
        ) : status.data ? (
          <div className="stat-grid">
            <div className={status.data.admission_open ? "stat-card ok" : "stat-card bad"}>
              <div className="stat-value">{status.data.admission_open ? "OPEN" : "CLOSED"}</div>
              <div className="stat-label">Admission</div>
            </div>
            <div className="stat-card info">
              <div className="stat-value">{status.data.active}</div>
              <div className="stat-label">Active</div>
            </div>
            <div className="stat-card">
              <div className="stat-value">{status.data.queued}</div>
              <div className="stat-label">Queued</div>
            </div>
            <div className="stat-card">
              <div className="stat-value">{status.data.concurrency_limit}</div>
              <div className="stat-label">Concurrency limit</div>
            </div>
          </div>
        ) : (
          <div className="empty-state">
            <span className="spinner" /> Loading queue status&hellip;
          </div>
        )}
        {status.data && !status.data.admission_open && status.data.admission_reason ? (
          <div className="notice warn" style={{ marginTop: 14 }}>
            Admission closed: {status.data.admission_reason}
          </div>
        ) : null}
      </Card>

      <Card title="Queued recordings" actions={<span className="user">{rows.length} item(s)</span>}>
        {queue.error && !queue.data ? (
          <div className="error-state">
            <span>{queue.error}</span>
            <button type="button" className="btn btn-sm" onClick={queue.reload}>
              Retry
            </button>
          </div>
        ) : (
          <DataTable
            columns={columns}
            rows={rows}
            rowKey={(row) => row.id}
            loading={queue.loading && !queue.data}
            empty="Queue is empty"
          />
        )}
      </Card>

      <ConfirmDialog
        open={cancelTarget !== null}
        title="Cancel recording"
        message={`Cancel queued recording #${cancelTarget?.id ?? ""}?`}
        confirmLabel="Cancel recording"
        danger
        onCancel={() => setCancelTarget(null)}
        onConfirm={async () => {
          const target = cancelTarget;
          setCancelTarget(null);
          if (target) await runAction(() => api.cancelRecording(target.id), "Recording cancelled");
        }}
      />
    </>
  );
}
