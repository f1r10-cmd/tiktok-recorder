import { useEffect, useRef, useState } from "react";
import * as api from "../api";
import type { SettingsPatch } from "../api";
import type { Settings as SettingsModel } from "../types";
import { errorMessage, usePoll } from "../hooks";
import { RECORDER_QUALITIES } from "../types";
import { Card } from "../components/Card";
import { useToast } from "../components/Toast";

type EditableKey =
  | "max_concurrent_recordings"
  | "cpu_threshold_percent"
  | "mem_threshold_percent"
  | "min_free_ram_mb"
  | "min_free_disk_mb"
  | "stop_timeout_seconds"
  | "recorder_max_duration_seconds"
  | "recorder_quality"
  | "delete_source_after_conversion";

const EDITABLE_KEYS: EditableKey[] = [
  "max_concurrent_recordings",
  "cpu_threshold_percent",
  "mem_threshold_percent",
  "min_free_ram_mb",
  "min_free_disk_mb",
  "stop_timeout_seconds",
  "recorder_max_duration_seconds",
  "recorder_quality",
  "delete_source_after_conversion",
];

export function Settings() {
  const toast = useToast();
  const poll = usePoll(() => api.getSettings(), [], 0);

  const [form, setForm] = useState<SettingsModel | null>(null);
  const [baseline, setBaseline] = useState<SettingsModel | null>(null);
  const [saving, setSaving] = useState(false);
  const initializedRef = useRef(false);

  useEffect(() => {
    if (poll.data && !initializedRef.current) {
      setForm(poll.data);
      setBaseline(poll.data);
      initializedRef.current = true;
    }
  }, [poll.data]);

  const setField = <K extends keyof SettingsModel>(key: K, value: SettingsModel[K]) => {
    setForm((prev) => (prev ? { ...prev, [key]: value } : prev));
  };

  const changed: SettingsPatch = {};
  if (form && baseline) {
    for (const key of EDITABLE_KEYS) {
      if (form[key] !== baseline[key]) {
        (changed as Record<string, unknown>)[key] = form[key];
      }
    }
  }
  const changeCount = Object.keys(changed).length;

  const reload = () => {
    initializedRef.current = false;
    poll.reload();
  };

  const save = async () => {
    if (changeCount === 0) {
      toast.push("No changes to save", "info");
      return;
    }
    setSaving(true);
    try {
      const updated = await api.updateSettings(changed);
      setForm(updated);
      setBaseline(updated);
      toast.push("Settings saved", "success");
    } catch (err) {
      toast.push(errorMessage(err), "error");
    } finally {
      setSaving(false);
    }
  };

  return (
    <>
      <h1 className="section-title">Settings</h1>

      <Card
        title="Recorder settings"
        actions={
          <>
            <button type="button" className="btn btn-sm" onClick={reload} disabled={saving}>
              Reload
            </button>
            <button
              type="button"
              className="btn btn-sm btn-primary"
              onClick={() => void save()}
              disabled={saving || changeCount === 0}
            >
              {saving ? <span className="spinner" /> : `Save${changeCount ? ` (${changeCount})` : ""}`}
            </button>
          </>
        }
      >
        {poll.error && !poll.data ? (
          <div className="error-state">
            <span>{poll.error}</span>
            <button type="button" className="btn btn-sm" onClick={poll.reload}>
              Retry
            </button>
          </div>
        ) : !form ? (
          <div className="empty-state">
            <span className="spinner" /> Loading settings&hellip;
          </div>
        ) : (
          <div className="form-grid">
            <div className="field">
              <label htmlFor="s-maxconc">Max concurrent recordings</label>
              <input
                id="s-maxconc"
                type="number"
                value={form.max_concurrent_recordings}
                onChange={(event) =>
                  setField("max_concurrent_recordings", event.target.value === "" ? 0 : Number(event.target.value))
                }
              />
            </div>
            <div className="field">
              <label htmlFor="s-cpu">CPU threshold percent</label>
              <input
                id="s-cpu"
                type="number"
                value={form.cpu_threshold_percent}
                onChange={(event) =>
                  setField("cpu_threshold_percent", event.target.value === "" ? 0 : Number(event.target.value))
                }
              />
            </div>
            <div className="field">
              <label htmlFor="s-mem">Memory threshold percent</label>
              <input
                id="s-mem"
                type="number"
                value={form.mem_threshold_percent}
                onChange={(event) =>
                  setField("mem_threshold_percent", event.target.value === "" ? 0 : Number(event.target.value))
                }
              />
            </div>
            <div className="field">
              <label htmlFor="s-ram">Min free RAM (MB)</label>
              <input
                id="s-ram"
                type="number"
                value={form.min_free_ram_mb}
                onChange={(event) => setField("min_free_ram_mb", event.target.value === "" ? 0 : Number(event.target.value))}
              />
            </div>
            <div className="field">
              <label htmlFor="s-disk">Min free disk (MB)</label>
              <input
                id="s-disk"
                type="number"
                value={form.min_free_disk_mb}
                onChange={(event) =>
                  setField("min_free_disk_mb", event.target.value === "" ? 0 : Number(event.target.value))
                }
              />
            </div>
            <div className="field">
              <label htmlFor="s-stop">Stop timeout (seconds)</label>
              <input
                id="s-stop"
                type="number"
                value={form.stop_timeout_seconds}
                onChange={(event) =>
                  setField("stop_timeout_seconds", event.target.value === "" ? 0 : Number(event.target.value))
                }
              />
            </div>
            <div className="field">
              <label htmlFor="s-maxdur">Recorder max duration (seconds)</label>
              <input
                id="s-maxdur"
                type="number"
                value={form.recorder_max_duration_seconds}
                onChange={(event) =>
                  setField("recorder_max_duration_seconds", event.target.value === "" ? 0 : Number(event.target.value))
                }
              />
            </div>
            <div className="field">
              <label htmlFor="s-quality">Recorder quality</label>
              <select
                id="s-quality"
                value={form.recorder_quality}
                onChange={(event) => setField("recorder_quality", event.target.value)}
              >
                {RECORDER_QUALITIES.map((quality) => (
                  <option key={quality} value={quality}>
                    {quality}
                  </option>
                ))}
              </select>
            </div>
            <div className="field checkbox-field">
              <input
                id="s-delete"
                type="checkbox"
                checked={form.delete_source_after_conversion}
                onChange={(event) => setField("delete_source_after_conversion", event.target.checked)}
              />
              <label htmlFor="s-delete">Delete source after conversion</label>
            </div>
          </div>
        )}
      </Card>

      <Card title="Server (read only)">
        {form ? (
          <div className="form-grid">
            <div className="field">
              <label>Authentication</label>
              <div className="readonly-value">{form.auth_enabled ? "enabled" : "disabled"}</div>
            </div>
            <div className="field">
              <label>Host</label>
              <div className="readonly-value">{form.host}</div>
            </div>
            <div className="field">
              <label>Port</label>
              <div className="readonly-value">{form.port}</div>
            </div>
          </div>
        ) : (
          <div className="empty-state">Not loaded</div>
        )}
      </Card>
    </>
  );
}
