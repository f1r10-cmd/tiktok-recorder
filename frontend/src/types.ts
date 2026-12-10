export interface Account {
  id: number;
  username: string;
  enabled: boolean;
  note: string | null;
  created_at: string;
  updated_at: string;
  state: string;
  active_recording_id: number | null;
  monitor_status: string;
  monitor_checked_at: string | null;
  monitor_next_check_at: string | null;
  monitor_error: string | null;
}

export interface Recording {
  id: number;
  account_id: number;
  account_username: string | null;
  status: string;
  priority: number;
  trigger: string;
  created_at: string;
  updated_at: string;
  started_at: string | null;
  ended_at: string | null;
  duration_seconds: number | null;
  file_size: number | null;
  process_id: number | null;
  exit_code: number | null;
  error_message: string | null;
  has_output: boolean;
}

export interface RecordingEvent {
  id: number;
  recording_id: number;
  event_type: string;
  message: string | null;
  created_at: string;
}

export interface RecordingFile {
  id: number;
  recording_id: number;
  filename: string;
  media_format: string;
  size_bytes: number | null;
  duration_seconds: number | null;
  validated: boolean;
  created_at: string;
}

export interface RecordingDetail extends Recording {
  events: RecordingEvent[];
  files: RecordingFile[];
}

export interface RecordingList {
  total: number;
  items: Recording[];
}

export interface QueueStatus {
  admission_open: boolean;
  admission_reason: string | null;
  active: number;
  queued: number;
  concurrency_limit: number;
}

export interface HostResources {
  cpu_percent: number;
  memory_percent: number;
  memory_used_mb: number;
  memory_available_mb: number;
  disk_percent: number;
  disk_free_mb: number;
  disk_total_gb: number;
  active_recordings: number;
  queued_recordings: number;
  concurrency_limit: number;
  admission_open: boolean;
  admission_reason: string | null;
}

export interface Overview {
  total_accounts: number;
  enabled_accounts: number;
  active_recordings: number;
  queued_recordings: number;
  completed_recordings: number;
  failed_recordings: number;
  total_recordings: number;
}

export interface ComponentStatus {
  name: string;
  available: boolean;
  detail: string | null;
  version: string | null;
}

export interface DatabaseStatus {
  name: string;
  available: boolean;
  detail: string | null;
  version: string | null;
}

export interface Health {
  status: string;
  version: string;
  database: DatabaseStatus;
  components: ComponentStatus[];
}

export interface SystemSummary {
  recorder_available: boolean;
  backend_status: string;
  database: DatabaseStatus;
  components: ComponentStatus[];
}

export interface Settings {
  max_concurrent_recordings: number;
  cpu_threshold_percent: number;
  mem_threshold_percent: number;
  min_free_ram_mb: number;
  min_free_disk_mb: number;
  stop_timeout_seconds: number;
  recorder_quality: string;
  recorder_max_duration_seconds: number;
  delete_source_after_conversion: boolean;
  auth_enabled: boolean;
  host: string;
  port: number;
}

export interface AuthStatus {
  auth_enabled: boolean;
  username_hint: string | null;
}

export interface LoginResponse {
  access_token: string;
  token_type: string;
  expires_in: number;
  username: string;
}

export interface ImportResult {
  imported: string[];
  skipped_duplicates: string[];
  invalid: string[];
}

export interface MeResponse {
  username: string;
}

export interface OkResponse {
  ok: boolean;
}

export const RECORDING_STATUSES = [
  "QUEUED",
  "STARTING",
  "RECORDING",
  "STOPPING",
  "FINALIZING",
  "VALIDATING",
  "COMPLETED",
  "FAILED",
  "CANCELLED",
  "INTERRUPTED",
] as const;

export const ACTIVE_STATUSES = ["STARTING", "RECORDING", "STOPPING", "FINALIZING", "VALIDATING"];

export const RETRYABLE_STATUSES = ["FAILED", "CANCELLED", "INTERRUPTED", "COMPLETED"];

export const RECORDER_QUALITIES = ["origin", "FULL_HD1", "HD1", "SD1", "SD2"] as const;
