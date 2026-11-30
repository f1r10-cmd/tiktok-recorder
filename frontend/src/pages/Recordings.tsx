import { useEffect, useState } from "react";
import type { ReactNode } from "react";
import * as api from "../api";
import type { Recording, RecordingDetail } from "../types";
import { ACTIVE_STATUSES, RECORDING_STATUSES, RETRYABLE_STATUSES } from "../types";
import { errorMessage, formatBytes, formatDateTime, formatDuration, usePoll } from "../hooks";
import { Card } from "../components/Card";
import { DataTable, type Column } from "../components/Table";
import { StatusBadge } from "../components/StatusBadge";
import { Modal } from "../components/Modal";
import { ConfirmDialog } from "../components/ConfirmDialog";
import { useToast } from "../components/Toast";

const PAGE_SIZE = 25;

function StopPropagation({ children }: { children: ReactNode }) {
  return <div onClick={(event) => event.stopPropagation()}>{children}</div>;
}

function RecordingDetailView({
  id,
  onMutated,
}: {
  id: number;
  onMutated: () => void;
}) {
  const toast = useToast();
  const detail = usePoll(() => api.getRecording(id), [id], 10000);

  const removeFile = async () => {
    try {
      await api.deleteRecordingFile(id);
      toast.push("Recording file deleted", "success");
      detail.reload();
      onMutated();
    } catch (err) {
      toast.push(errorMessage(err), "error");
    }
  };

  if (detail.loading && !detail.data) {
    return (
      <div className="empty-state">
        <span className="spinner" /> Loading recording&hellip;
      </div>
    );
  }
  if (detail.error && !detail.data) {
    return (
      <div className="error-state">
        <span>{detail.error}</span>
        <button type="button" className="btn btn-sm" onClick={detail.reload}>
          Retry
        </button>
      </div>
    );
  }

  const data: RecordingDetail | null = detail.data;
  if (!data) return null;

  const meta: { label: string; value: ReactNode }[] = [
    { label: "Recording ID", value: data.id },
    { label: "Account", value: data.account_username ?? `#${data.account_id}` },
    { label: "Status", value: <StatusBadge status={data.status} /> },
    { label: "Priority", value: data.priority },
    { label: "Trigger", value: data.trigger },
    { label: "Process ID", value: data.process_id ?? "\u2014" },
    { label: "Exit code", value: data.exit_code ?? "\u2014" },
    { label: "Duration", value: formatDuration(data.duration_seconds) },
    { label: "File size", value: formatBytes(data.file_size) },
    { label: "Created", value: formatDateTime(data.created_at) },
    { label: "Started", value: formatDateTime(data.started_at) },
    { label: "Ended", value: formatDateTime(data.ended_at) },
  ];

  return (
    <>
      <div className="meta-grid">
        {meta.map((item) => (
          <div className="meta-item" key={item.label}>
            <div className="meta-label">{item.label}</div>
            <div className="meta-value">{item.value}</div>
          </div>
        ))}
      </div>

      {data.error_message ? (
        <div className="error-state" style={{ marginBottom: 16 }}>
          <span>{data.error_message}</span>
        </div>
      ) : null}

      <div className="subsection">
        <div className="subsection-title">Files</div>
        {data.files.length === 0 ? (
          <div className="empty-state">No output files</div>
        ) : (
          <DataTable
            columns={[
              { key: "filename", header: "Filename", className: "mono", render: (row) => row.filename },
              { key: "format", header: "Format", render: (row) => row.media_format },
              { key: "size", header: "Size", render: (row) => formatBytes(row.size_bytes) },
              { key: "duration", header: "Duration", render: (row) => formatDuration(row.duration_seconds) },
              { key: "validated", header: "Validated", render: (row) => (row.validated ? "yes" : "no") },
              { key: "created", header: "Created", render: (row) => formatDateTime(row.created_at) },
              {
                key: "actions",
                header: "Actions",
                render: () => (
                  <div className="btn-row">
                    <a className="btn btn-sm" href={api.recordingDownloadUrl(id)} download>
                      Download
                    </a>
                    <button type="button" className="btn btn-sm btn-danger" onClick={() => void removeFile()}>
                      Delete file
                    </button>
                  </div>
                ),
              },
            ]}
            rows={data.files}
            rowKey={(row) => row.id}
            empty="No output files"
          />
        )}
      </div>

      <div className="subsection">
        <div className="subsection-title">Events</div>
        {data.events.length === 0 ? (
          <div className="empty-state">No events recorded</div>
        ) : (
          <div className="timeline">
            {data.events.map((event) => (
              <div className="timeline-item" key={event.id}>
                <span className="timeline-type">{event.event_type}</span>
                <span className="timeline-time">{formatDateTime(event.created_at)}</span>
                {event.message ? <div className="timeline-msg">{event.message}</div> : null}
              </div>
            ))}
          </div>
        )}
      </div>
    </>
  );
}

type PendingAction =
  | { kind: "stop"; recording: Recording }
  | { kind: "cancel"; recording: Recording }
  | { kind: "deleteFile"; recording: Recording }
  | null;

export function Recordings() {
  const toast = useToast();

  const [status, setStatus] = useState("all");
  const [accountInput, setAccountInput] = useState("");
  const [accountSearch, setAccountSearch] = useState("");
  const [offset, setOffset] = useState(0);
  const [priorityDraft, setPriorityDraft] = useState<Record<number, number>>({});
  const [detailId, setDetailId] = useState<number | null>(null);
  const [pending, setPending] = useState<PendingAction>(null);

  useEffect(() => {
    const handle = window.setTimeout(() => {
      setAccountSearch(accountInput.trim());
      setOffset(0);
    }, 300);
    return () => window.clearTimeout(handle);
  }, [accountInput]);

  const list = usePoll(
    () =>
      api.getRecordings({
        status: status === "all" ? undefined : status,
        search: accountSearch || undefined,
        limit: PAGE_SIZE,
        offset,
      }),
    [status, accountSearch, offset],
  );

  const rows = list.data?.items ?? [];
  const total = list.data?.total ?? 0;

  const runAction = async (fn: () => Promise<unknown>, success: string) => {
    try {
      await fn();
      toast.push(success, "success");
      list.reload();
    } catch (err) {
      toast.push(errorMessage(err), "error");
    }
  };

  const savePriority = async (recording: Recording) => {
    const value = priorityDraft[recording.id] ?? recording.priority;
    await runAction(() => api.updateRecordingPriority(recording.id, value), "Priority updated");
    setPriorityDraft((prev) => {
      const next = { ...prev };
      delete next[recording.id];
      return next;
    });
  };

  const columns: Column<Recording>[] = [
    { key: "id", header: "ID", render: (row) => row.id },
    { key: "account", header: "Account", render: (row) => row.account_username ?? `#${row.account_id}` },
    { key: "status", header: "Status", render: (row) => <StatusBadge status={row.status} /> },
    {
      key: "priority",
      header: "Priority",
      render: (row) => (
        <StopPropagation>
          <div className="btn-row" style={{ flexWrap: "nowrap" }}>
            <input
              type="number"
              style={{ width: 72 }}
              value={priorityDraft[row.id] ?? row.priority}
              disabled={row.status !== "QUEUED"}
              onChange={(event) =>
                setPriorityDraft((prev) => ({
                  ...prev,
                  [row.id]: event.target.value === "" ? 0 : Number(event.target.value),
                }))
              }
            />
            <button
              type="button"
              className="btn btn-sm"
              disabled={row.status !== "QUEUED" || priorityDraft[row.id] === undefined}
              onClick={() => void savePriority(row)}
            >
              Save
            </button>
          </div>
        </StopPropagation>
      ),
    },
    { key: "created", header: "Created", render: (row) => formatDateTime(row.created_at) },
    { key: "started", header: "Started", render: (row) => formatDateTime(row.started_at) },
    { key: "ended", header: "Ended", render: (row) => formatDateTime(row.ended_at) },
    { key: "duration", header: "Duration", render: (row) => formatDuration(row.duration_seconds) },
    { key: "size", header: "Size", render: (row) => formatBytes(row.file_size) },
    { key: "exit", header: "Exit", render: (row) => row.exit_code ?? "\u2014" },
    { key: "error", header: "Error", className: "cell-error", render: (row) => row.error_message ?? "" },
    {
      key: "actions",
      header: "Actions",
      render: (row) => (
        <StopPropagation>
          <div className="btn-row">
            <button
              type="button"
              className="btn btn-sm"
              disabled={row.status !== "QUEUED"}
              onClick={() => void runAction(() => api.startRecording(row.id), "Recording started")}
            >
              Start
            </button>
            <button
              type="button"
              className="btn btn-sm"
              disabled={!ACTIVE_STATUSES.includes(row.status)}
              onClick={() => setPending({ kind: "stop", recording: row })}
            >
              Stop
            </button>
            <button
              type="button"
              className="btn btn-sm"
              disabled={row.status !== "QUEUED"}
              onClick={() => setPending({ kind: "cancel", recording: row })}
            >
              Cancel
            </button>
            <button
              type="button"
              className="btn btn-sm"
              disabled={!RETRYABLE_STATUSES.includes(row.status)}
              onClick={() => void runAction(() => api.retryRecording(row.id), "Recording retried")}
            >
              Retry
            </button>
            {row.has_output ? (
              <>
                <a className="btn btn-sm" href={api.recordingDownloadUrl(row.id)} download>
                  Download MP3
                </a>
                <button
                  type="button"
                  className="btn btn-sm btn-danger"
                  onClick={() => setPending({ kind: "deleteFile", recording: row })}
                >
                  Delete file
                </button>
              </>
            ) : null}
          </div>
        </StopPropagation>
      ),
    },
  ];

  return (
    <>
      <h1 className="section-title">Recordings</h1>

      <Card title="Recordings">
        <div className="filter-bar" style={{ marginBottom: 14 }}>
          <div className="field">
            <label htmlFor="rec-status">Status</label>
            <select
              id="rec-status"
              value={status}
              onChange={(event) => {
                setStatus(event.target.value);
                setOffset(0);
              }}
            >
              <option value="all">All</option>
              {RECORDING_STATUSES.map((value) => (
                <option key={value} value={value}>
                  {value}
                </option>
              ))}
            </select>
          </div>
          <div className="field">
            <label htmlFor="rec-account">Account</label>
            <input
              id="rec-account"
              type="text"
              value={accountInput}
              placeholder="username"
              onChange={(event) => setAccountInput(event.target.value)}
            />
          </div>
          <button type="button" className="btn" onClick={list.reload}>
            Refresh
          </button>
        </div>

        {list.error && !list.data ? (
          <div className="error-state">
            <span>{list.error}</span>
            <button type="button" className="btn btn-sm" onClick={list.reload}>
              Retry
            </button>
          </div>
        ) : (
          <>
            <DataTable
              columns={columns}
              rows={rows}
              rowKey={(row) => row.id}
              loading={list.loading && !list.data}
              empty="No recordings found"
              onRowClick={(row) => setDetailId(row.id)}
            />
            <div className="pagination">
              <button
                type="button"
                className="btn btn-sm"
                disabled={offset === 0}
                onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))}
              >
                Previous
              </button>
              <span>
                {total === 0 ? 0 : offset + 1} &ndash; {offset + rows.length} of {total}
              </span>
              <button
                type="button"
                className="btn btn-sm"
                disabled={offset + rows.length >= total}
                onClick={() => setOffset(offset + PAGE_SIZE)}
              >
                Next
              </button>
            </div>
          </>
        )}
      </Card>

      {detailId !== null ? (
        <Modal title={`Recording #${detailId}`} onClose={() => setDetailId(null)} wide>
          <RecordingDetailView id={detailId} onMutated={list.reload} />
        </Modal>
      ) : null}

      <ConfirmDialog
        open={pending?.kind === "stop"}
        title="Stop recording"
        message={`Stop recording #${pending?.recording.id ?? ""}? The recorder will finalize the current output.`}
        confirmLabel="Stop"
        danger
        onCancel={() => setPending(null)}
        onConfirm={async () => {
          const target = pending;
          setPending(null);
          if (target && target.kind === "stop") {
            await runAction(() => api.stopRecording(target.recording.id), "Stop requested");
          }
        }}
      />

      <ConfirmDialog
        open={pending?.kind === "cancel"}
        title="Cancel recording"
        message={`Cancel queued recording #${pending?.recording.id ?? ""}?`}
        confirmLabel="Cancel recording"
        danger
        onCancel={() => setPending(null)}
        onConfirm={async () => {
          const target = pending;
          setPending(null);
          if (target && target.kind === "cancel") {
            await runAction(() => api.cancelRecording(target.recording.id), "Recording cancelled");
          }
        }}
      />

      <ConfirmDialog
        open={pending?.kind === "deleteFile"}
        title="Delete file"
        message={`Delete the output file for recording #${pending?.recording.id ?? ""}? This cannot be undone.`}
        confirmLabel="Delete file"
        danger
        onCancel={() => setPending(null)}
        onConfirm={async () => {
          const target = pending;
          setPending(null);
          if (target && target.kind === "deleteFile") {
            await runAction(() => api.deleteRecordingFile(target.recording.id), "File deleted");
          }
        }}
      />
    </>
  );
}
