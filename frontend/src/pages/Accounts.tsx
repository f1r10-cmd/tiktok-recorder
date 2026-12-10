import { useEffect, useRef, useState } from "react";
import * as api from "../api";
import type { Account, ImportResult, Recording } from "../types";
import { errorMessage, formatDateTime, formatDuration, usePoll } from "../hooks";
import { Card } from "../components/Card";
import { DataTable, type Column } from "../components/Table";
import { StatusBadge } from "../components/StatusBadge";
import { Modal } from "../components/Modal";
import { ConfirmDialog } from "../components/ConfirmDialog";
import { useToast } from "../components/Toast";

const PAGE_SIZE = 25;

function AccountHistory({ accountId }: { accountId: number }) {
  const list = usePoll(() => api.getAccountRecordings(accountId, { limit: 100 }), [accountId], 10000);

  if (list.loading && !list.data) {
    return (
      <div className="empty-state">
        <span className="spinner" /> Loading history&hellip;
      </div>
    );
  }
  if (list.error && !list.data) {
    return (
      <div className="error-state">
        <span>{list.error}</span>
        <button type="button" className="btn btn-sm" onClick={list.reload}>
          Retry
        </button>
      </div>
    );
  }
  const items = list.data?.items ?? [];
  if (items.length === 0) {
    return <div className="empty-state">No recordings for this account yet</div>;
  }

  const columns: Column<Recording>[] = [
    { key: "id", header: "ID", render: (row) => row.id },
    { key: "status", header: "Status", render: (row) => <StatusBadge status={row.status} /> },
    { key: "created", header: "Created", render: (row) => formatDateTime(row.created_at) },
    { key: "duration", header: "Duration", render: (row) => formatDuration(row.duration_seconds) },
    { key: "error", header: "Error", className: "cell-error", render: (row) => row.error_message ?? "" },
  ];

  return (
    <DataTable columns={columns} rows={items} rowKey={(row) => row.id} empty="No recordings" />
  );
}

export function Accounts() {
  const toast = useToast();

  const [searchInput, setSearchInput] = useState("");
  const [search, setSearch] = useState("");
  const [enabledFilter, setEnabledFilter] = useState<"all" | "enabled" | "disabled">("all");
  const [offset, setOffset] = useState(0);

  useEffect(() => {
    const id = window.setTimeout(() => {
      setSearch(searchInput.trim());
      setOffset(0);
    }, 300);
    return () => window.clearTimeout(id);
  }, [searchInput]);

  const list = usePoll(
    () =>
      api.getAccounts({
        search: search || undefined,
        enabled: enabledFilter === "all" ? undefined : enabledFilter === "enabled",
        limit: PAGE_SIZE,
        offset,
      }),
    [search, enabledFilter, offset],
  );
  const accounts = list.data ?? [];

  const [addOpen, setAddOpen] = useState(false);
  const [addUsername, setAddUsername] = useState("");
  const [addNote, setAddNote] = useState("");
  const [addEnabled, setAddEnabled] = useState(true);
  const [addBusy, setAddBusy] = useState(false);

  const [editTarget, setEditTarget] = useState<Account | null>(null);
  const [editUsername, setEditUsername] = useState("");
  const [editNote, setEditNote] = useState("");
  const [editEnabled, setEditEnabled] = useState(true);
  const [editBusy, setEditBusy] = useState(false);

  const [deleteTarget, setDeleteTarget] = useState<Account | null>(null);
  const [historyTarget, setHistoryTarget] = useState<Account | null>(null);

  const [importText, setImportText] = useState("");
  const [importBusy, setImportBusy] = useState(false);
  const [importResult, setImportResult] = useState<ImportResult | null>(null);
  const fileRef = useRef<HTMLInputElement>(null);

  const reload = list.reload;

  const runAction = async (fn: () => Promise<unknown>, success: string) => {
    try {
      await fn();
      toast.push(success, "success");
      reload();
    } catch (err) {
      toast.push(errorMessage(err), "error");
    }
  };

  const openAdd = () => {
    setAddUsername("");
    setAddNote("");
    setAddEnabled(true);
    setAddOpen(true);
  };

  const submitAdd = async () => {
    if (!addUsername.trim()) {
      toast.push("Username is required", "error");
      return;
    }
    setAddBusy(true);
    try {
      await api.createAccount({
        username: addUsername.trim(),
        enabled: addEnabled,
        note: addNote.trim() ? addNote.trim() : null,
      });
      toast.push("Account created", "success");
      setAddOpen(false);
      reload();
    } catch (err) {
      toast.push(errorMessage(err), "error");
    } finally {
      setAddBusy(false);
    }
  };

  const openEdit = (account: Account) => {
    setEditTarget(account);
    setEditUsername(account.username);
    setEditNote(account.note ?? "");
    setEditEnabled(account.enabled);
  };

  const submitEdit = async () => {
    if (!editTarget) return;
    if (!editUsername.trim()) {
      toast.push("Username is required", "error");
      return;
    }
    setEditBusy(true);
    try {
      await api.updateAccount(editTarget.id, {
        username: editUsername.trim(),
        note: editNote.trim() ? editNote.trim() : null,
        enabled: editEnabled,
      });
      toast.push("Account updated", "success");
      setEditTarget(null);
      reload();
    } catch (err) {
      toast.push(errorMessage(err), "error");
    } finally {
      setEditBusy(false);
    }
  };

  const submitImportText = async () => {
    const usernames = importText
      .split(/[\n,;]+/)
      .map((entry) => entry.trim())
      .filter((entry) => entry.length > 0);
    if (usernames.length === 0) {
      toast.push("Enter at least one username", "error");
      return;
    }
    setImportBusy(true);
    try {
      const result = await api.importAccounts(usernames);
      setImportResult(result);
      toast.push(`Imported ${result.imported.length} account(s)`, "success");
      reload();
    } catch (err) {
      toast.push(errorMessage(err), "error");
    } finally {
      setImportBusy(false);
    }
  };

  const submitImportFile = async (file: File) => {
    setImportBusy(true);
    try {
      const result = await api.importAccountsFile(file);
      setImportResult(result);
      toast.push(`Imported ${result.imported.length} account(s) from file`, "success");
      reload();
    } catch (err) {
      toast.push(errorMessage(err), "error");
    } finally {
      setImportBusy(false);
      if (fileRef.current) fileRef.current.value = "";
    }
  };

  const columns: Column<Account>[] = [
    { key: "id", header: "ID", render: (row) => row.id },
    { key: "username", header: "Username", className: "mono", render: (row) => row.username },
    { key: "state", header: "State", render: (row) => <StatusBadge status={row.state} /> },
    { key: "monitor", header: "Live monitor", render: (row) => (
      <div title={row.monitor_error ?? ""}>
        <StatusBadge status={row.monitor_status} />
        {row.monitor_checked_at && <div>Last: {formatDateTime(row.monitor_checked_at)}</div>}
        {row.monitor_next_check_at && <div>Next: {formatDateTime(row.monitor_next_check_at)}</div>}
        {row.monitor_error && <div>{row.monitor_error}</div>}
      </div>
    ) },

    {
      key: "enabled",
      header: "Enabled",
      render: (row) => (
        <span className={row.enabled ? "badge badge-completed" : "badge badge-cancelled"}>
          {row.enabled ? "enabled" : "disabled"}
        </span>
      ),
    },
    { key: "note", header: "Note", render: (row) => row.note ?? "\u2014" },
    { key: "created", header: "Created", render: (row) => formatDateTime(row.created_at) },
    {
      key: "actions",
      header: "Actions",
      render: (row) => (
        <div className="btn-row">
          <button type="button" className="btn btn-sm" onClick={() => openEdit(row)}>
            Edit
          </button>
          <button
            type="button"
            className="btn btn-sm"
            onClick={() =>
              void runAction(
                () => api.updateAccount(row.id, { enabled: !row.enabled }),
                row.enabled ? "Account disabled" : "Account enabled",
              )
            }
          >
            {row.enabled ? "Disable" : "Enable"}
          </button>
          <button
            type="button"
            className="btn btn-sm btn-primary"
            disabled={row.state !== "idle"}
            onClick={() => void runAction(() => api.createRecording(row.id), `Recording queued for ${row.username}`)}
          >
            Start recording
          </button>
          <button type="button" className="btn btn-sm" onClick={() => setHistoryTarget(row)}>
            History
          </button>
          <button type="button" className="btn btn-sm btn-danger" onClick={() => setDeleteTarget(row)}>
            Delete
          </button>
        </div>
      ),
    },
  ];

  return (
    <>
      <h1 className="section-title">Accounts</h1>

      <Card
        title="Import accounts"
        actions={
          <button
            type="button"
            className="btn btn-sm btn-ghost"
            onClick={() => {
              setImportText("");
              setImportResult(null);
            }}
          >
            Clear
          </button>
        }
      >
        <div className="form-grid">
          <div className="field full">
            <label htmlFor="import-text">Usernames (one per line, or comma separated)</label>
            <textarea
              id="import-text"
              value={importText}
              onChange={(event) => setImportText(event.target.value)}
              placeholder="user_one&#10;user_two"
            />
          </div>
          <div className="field">
            <label>Import from text</label>
            <button type="button" className="btn" disabled={importBusy} onClick={() => void submitImportText()}>
              {importBusy ? <span className="spinner" /> : "Import list"}
            </button>
          </div>
          <div className="field">
            <label htmlFor="import-file">Import from file (.txt / .csv)</label>
            <input
              id="import-file"
              type="file"
              accept=".txt,.csv"
              ref={fileRef}
              disabled={importBusy}
              onChange={(event) => {
                const file = event.target.files?.[0];
                if (file) void submitImportFile(file);
              }}
            />
          </div>
        </div>
        {importResult ? (
          <div className="subsection">
            <div className="subsection-title">Last import result</div>
            <div className="meta-grid">
              <div className="meta-item">
                <div className="meta-label">Imported</div>
                <div className="meta-value">{importResult.imported.length}</div>
              </div>
              <div className="meta-item">
                <div className="meta-label">Skipped duplicates</div>
                <div className="meta-value">{importResult.skipped_duplicates.length}</div>
              </div>
              <div className="meta-item">
                <div className="meta-label">Invalid</div>
                <div className="meta-value">{importResult.invalid.length}</div>
              </div>
            </div>
          </div>
        ) : null}
      </Card>

      <Card
        title="Accounts"
        actions={
          <button type="button" className="btn btn-sm btn-primary" onClick={openAdd}>
            Add account
          </button>
        }
      >
        <div className="filter-bar" style={{ marginBottom: 14 }}>
          <div className="field">
            <label htmlFor="account-search">Search</label>
            <input
              id="account-search"
              type="text"
              value={searchInput}
              placeholder="username"
              onChange={(event) => setSearchInput(event.target.value)}
            />
          </div>
          <div className="field">
            <label htmlFor="account-filter">Enabled</label>
            <select
              id="account-filter"
              value={enabledFilter}
              onChange={(event) => {
                setEnabledFilter(event.target.value as "all" | "enabled" | "disabled");
                setOffset(0);
              }}
            >
              <option value="all">All</option>
              <option value="enabled">Enabled</option>
              <option value="disabled">Disabled</option>
            </select>
          </div>
          <button type="button" className="btn" onClick={reload}>
            Refresh
          </button>
        </div>

        {list.error && !list.data ? (
          <div className="error-state">
            <span>{list.error}</span>
            <button type="button" className="btn btn-sm" onClick={reload}>
              Retry
            </button>
          </div>
        ) : (
          <>
            <DataTable
              columns={columns}
              rows={accounts}
              rowKey={(row) => row.id}
              loading={list.loading && !list.data}
              empty="No accounts yet"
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
                {offset + 1} &ndash; {offset + accounts.length}
              </span>
              <button
                type="button"
                className="btn btn-sm"
                disabled={accounts.length < PAGE_SIZE}
                onClick={() => setOffset(offset + PAGE_SIZE)}
              >
                Next
              </button>
            </div>
          </>
        )}
      </Card>

      {addOpen ? (
        <Modal title="Add account" onClose={() => setAddOpen(false)}>
          <div className="form-grid">
            <div className="field full">
              <label htmlFor="add-username">Username</label>
              <input
                id="add-username"
                type="text"
                value={addUsername}
                onChange={(event) => setAddUsername(event.target.value)}
              />
            </div>
            <div className="field full">
              <label htmlFor="add-note">Note</label>
              <input
                id="add-note"
                type="text"
                value={addNote}
                onChange={(event) => setAddNote(event.target.value)}
              />
            </div>
            <div className="field checkbox-field">
              <input
                id="add-enabled"
                type="checkbox"
                checked={addEnabled}
                onChange={(event) => setAddEnabled(event.target.checked)}
              />
              <label htmlFor="add-enabled">Enabled</label>
            </div>
          </div>
          <div className="modal-footer" style={{ padding: "16px 0 0", border: "none" }}>
            <button type="button" className="btn btn-ghost" onClick={() => setAddOpen(false)} disabled={addBusy}>
              Cancel
            </button>
            <button type="button" className="btn btn-primary" onClick={() => void submitAdd()} disabled={addBusy}>
              {addBusy ? <span className="spinner" /> : "Create"}
            </button>
          </div>
        </Modal>
      ) : null}

      {editTarget ? (
        <Modal title={`Edit ${editTarget.username}`} onClose={() => setEditTarget(null)}>
          <div className="form-grid">
            <div className="field full">
              <label htmlFor="edit-username">Username</label>
              <input
                id="edit-username"
                type="text"
                value={editUsername}
                onChange={(event) => setEditUsername(event.target.value)}
              />
            </div>
            <div className="field full">
              <label htmlFor="edit-note">Note</label>
              <input
                id="edit-note"
                type="text"
                value={editNote}
                onChange={(event) => setEditNote(event.target.value)}
              />
            </div>
            <div className="field checkbox-field">
              <input
                id="edit-enabled"
                type="checkbox"
                checked={editEnabled}
                onChange={(event) => setEditEnabled(event.target.checked)}
              />
              <label htmlFor="edit-enabled">Enabled</label>
            </div>
          </div>
          <div className="modal-footer" style={{ padding: "16px 0 0", border: "none" }}>
            <button type="button" className="btn btn-ghost" onClick={() => setEditTarget(null)} disabled={editBusy}>
              Cancel
            </button>
            <button type="button" className="btn btn-primary" onClick={() => void submitEdit()} disabled={editBusy}>
              {editBusy ? <span className="spinner" /> : "Save"}
            </button>
          </div>
        </Modal>
      ) : null}

      {historyTarget ? (
        <Modal title={`History: ${historyTarget.username}`} onClose={() => setHistoryTarget(null)} wide>
          <AccountHistory accountId={historyTarget.id} />
        </Modal>
      ) : null}

      <ConfirmDialog
        open={deleteTarget !== null}
        title="Delete account"
        message={`Delete ${deleteTarget?.username ?? ""}? This cannot be undone.`}
        confirmLabel="Delete"
        danger
        onCancel={() => setDeleteTarget(null)}
        onConfirm={async () => {
          const target = deleteTarget;
          setDeleteTarget(null);
          if (target) await runAction(() => api.deleteAccount(target.id), "Account deleted");
        }}
      />
    </>
  );
}
