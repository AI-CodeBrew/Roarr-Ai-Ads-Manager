// Thin fetch wrapper + API types. All calls go to /api on the same origin (cookie session).

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
    public detail: unknown,
  ) {
    super(message);
  }
}

function messageFrom(detail: unknown, fallback: string): string {
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail) && detail[0]?.msg) return String(detail[0].msg).replace(/^Value error, /, "");
  return fallback;
}

export async function api<T>(path: string, init: RequestInit & { json?: unknown } = {}): Promise<T> {
  const { json, headers, ...rest } = init;
  const res = await fetch(`/api${path}`, {
    credentials: "same-origin",
    headers: { ...(json !== undefined ? { "Content-Type": "application/json" } : {}), ...headers },
    body: json !== undefined ? JSON.stringify(json) : rest.body,
    ...rest,
  });
  if (res.status === 204) return undefined as T;
  const body = await res.json().catch(() => null);
  if (!res.ok) {
    const detail = body?.detail;
    throw new ApiError(res.status, messageFrom(detail, `Request failed (${res.status})`), detail);
  }
  return body as T;
}

// ---- types ---------------------------------------------------------------

export interface Me {
  user: { id: string; name: string; email: string };
  organizations: { id: string; name: string; role: string }[];
  workspaces: { id: string; name: string; organization_id: string; role: string; permissions?: Permissions }[];
}

/** What a member may do, area by area (backend: services/permissions.py). */
export type AccessLevel = "none" | "read" | "write";
export type AccessArea = "chat" | "approvals" | "integrations" | "knowledge" | "usage";
export type Permissions = Record<AccessArea, AccessLevel>;

export interface ConnectorField {
  name: string;
  label: string;
  secret: boolean;
  placeholder: string;
  /** Display-only value injected by the API (store name / ad account name). */
  value?: string;
}

export interface ConnectorHealth {
  checked_at?: string;
  token_name?: string;
  account_name?: string;
  granted?: string[];
  warnings?: string[];
  error?: string;
}

export interface Connector {
  provider: "shopify" | "meta";
  name: string;
  description: string;
  fields: ConnectorField[];
  status: "connected" | "needs_reconnect" | "disconnected";
  config: Record<string, string>;
  health?: ConnectorHealth | null;
  secret_hints: Record<string, string>;
  updated_at: string | null;
}

export interface ConversationSummary {
  id: string;
  title: string;
  agent: string;
  model: string | null;
  created_at: string;
  updated_at: string | null;
  running?: boolean;
}

export interface OrganizationDetail {
  id: string;
  name: string;
  role: string;
  created_at: string | null;
  workspaces: { id: string; name: string; organization_id: string; created_at: string | null; role?: string; member_count?: number }[];
}

export interface Member {
  id: string;
  name: string;
  email: string;
  role: "owner" | "admin" | "member" | "viewer";
  /** Their access differs from the role's preset. */
  custom: boolean;
  permissions: Permissions;
  active: boolean;
  /** The account was created by this organization's admins (so they can reset or delete it). */
  managed: boolean;
  /** You may change this member's access or remove them. */
  can_manage: boolean;
  /** You may also rename, deactivate or reset the password of their account. */
  can_manage_account: boolean;
  joined_at: string;
}

export interface MemoryFile {
  name: "agents" | "store-profile";
  label: string;
  path: string;
  exists: boolean;
  content: string;
  modified_at: string | null;
}

export interface Todo {
  content: string;
  status: "pending" | "in_progress" | "completed";
}

export type ToolStatus = "running" | "done" | "error" | "cancelled" | "awaiting_approval" | "awaiting_answer";

export type Part =
  | { type: "text"; text: string }
  | { type: "reasoning"; text: string }
  | { type: "tool"; id: string; name: string; args: Record<string, unknown>; status: ToolStatus; output: string | null }
  | {
      type: "subagent";
      id: string;
      subagent_type: string;
      description: string;
      status: ToolStatus;
      output: string | null;
      parts: Part[];
    }
  | {
      type: "approval";
      approval_id: string;
      action_requests: ActionRequest[];
      review_configs: ReviewConfig[];
      status: string;
      note?: string;
    }
  | {
      type: "question";
      question_id: string;
      questions: QuestionSpec[];
      status: "pending" | "answered" | "skipped" | "replied";
      answers: QuestionAnswer[] | null;
    }
  | { type: "asset"; asset: AssetRef; created: boolean }
  | ({ type: "attachment" } & Attachment)
  | { type: "error"; message: string };

/** A file the merchant attached to a message (an image or a video), as returned by the upload. */
export interface Attachment {
  file_id: string;
  kind: "image" | "video";
  filename: string;
  content_type: string;
  size_bytes: number;
  url: string;
  width?: number;
  height?: number;
  duration?: number;
  poster_url?: string;
}

export const ATTACH_TYPES: Record<string, "image" | "video"> = {
  "image/png": "image",
  "image/jpeg": "image",
  "image/webp": "image",
  "image/gif": "image",
  "video/mp4": "video",
  "video/quicktime": "video",
  "video/webm": "video",
};
export const ATTACH_LIMITS = { image: 20 * 1024 * 1024, video: 200 * 1024 * 1024, count: 10 };

/** Upload one file for a message. XHR rather than fetch, for upload progress. */
export function uploadAttachment(
  workspaceId: string,
  file: File,
  onProgress: (fraction: number) => void,
): { done: Promise<Attachment>; abort: () => void } {
  const xhr = new XMLHttpRequest();
  const done = new Promise<Attachment>((resolve, reject) => {
    xhr.open("POST", `/api/workspaces/${workspaceId}/uploads?filename=${encodeURIComponent(file.name)}`);
    xhr.withCredentials = true;
    xhr.setRequestHeader("Content-Type", file.type || "application/octet-stream");
    xhr.upload.onprogress = (e) => {
      if (e.lengthComputable) onProgress(e.loaded / e.total);
    };
    xhr.onload = () => {
      let body: { detail?: unknown } | null = null;
      try {
        body = JSON.parse(xhr.responseText);
      } catch {
        body = null;
      }
      if (xhr.status >= 200 && xhr.status < 300) resolve(body as unknown as Attachment);
      else reject(new ApiError(xhr.status, messageFrom(body?.detail, `Upload failed (${xhr.status})`), body?.detail));
    };
    xhr.onerror = () => reject(new ApiError(0, "Upload failed: check your connection", null));
    xhr.onabort = () => reject(new ApiError(0, "Upload cancelled", null));
    xhr.send(file);
  });
  return { done, abort: () => xhr.abort() };
}

/** One version of an asset, as carried in run events and transcript parts. */
export interface AssetRef {
  id: string;
  kind: "image" | "document" | "video";
  title: string;
  version: number;
  file_id: string;
  url: string;
  content_type: string;
  filename: string;
}

export interface AssetVersion {
  version: number;
  file_id: string;
  url: string;
  content_type: string;
  filename: string;
  size_bytes?: number;
  created_at?: string | null;
  prompt?: string;
}

/** Something the agent made (an image, a document). Shown in the asset panel, never inline. */
export interface Asset {
  id: string;
  kind: "image" | "document" | "video";
  title: string;
  current_version: number;
  created_at?: string | null;
  updated_at?: string | null;
  versions: AssetVersion[];
}

export interface QuestionSpec {
  question: string;
  header: string;
  options: { label: string; description: string }[];
  multi_select?: boolean;
}

export interface QuestionAnswer {
  selected: string[];
  other?: string | null;
  skipped?: boolean;
}

export interface ActionRequest {
  name: string;
  args: Record<string, unknown>;
  description?: string;
}
export interface ReviewConfig {
  action_name: string;
  allowed_decisions: ("approve" | "edit" | "reject")[];
}

export interface Message {
  id: string;
  role: "user" | "assistant";
  content: string;
  parts: Part[];
  meta: { todos?: Todo[] | null; status?: string; usage?: Usage; model?: string };
  run_id: string | null;
  created_at: string;
}

export interface Usage {
  input_tokens: number;
  output_tokens: number;
  model_calls: number;
  cost_usd?: number;
  model_cost_usd?: number;
  tool_cost_usd?: number;
  cache_read_tokens?: number;
  context_tokens?: number;
  context_window?: number | null;
}

export interface ConversationUsage {
  cost_usd: number;
  input_tokens: number;
  output_tokens: number;
  model_calls: number;
  context_tokens: number;
  context_window: number | null;
  model: string | null;
}

export interface WorkspaceUsage {
  credits_granted: number;
  credits_used: number;
  credits_remaining: number;
  credits_used_30d: number;
  credits_used_total: number;
  runs_30d: number;
  runs_total?: number;
  by_model_30d?: { model: string; credits: number; runs: number; input_tokens: number; output_tokens: number }[];
  // Legacy admin-only fields (not returned to merchants anymore)
  cost_usd_total?: number;
  cost_usd_30d?: number;
}

export interface Run {
  id: string;
  conversation_id: string;
  status: "queued" | "running" | "interrupted" | "completed" | "failed" | "cancelled";
  kind: string;
  error: string | null;
}

export interface Approval {
  id: string;
  kind: "approval" | "question";
  questions: QuestionSpec[];
  run_id: string;
  action_requests: ActionRequest[];
  review_configs: ReviewConfig[];
  status: string;
}

export interface ConversationDetail extends ConversationSummary {
  messages: Message[];
  active_run: Run | null;
  pending_approvals: Approval[];
  pending_questions: Approval[];
  usage: ConversationUsage;
  assets: Asset[];
}

export type RunEvent = { type: string; agent?: string; [key: string]: unknown };

export interface ModelOption {
  id: string; // "provider:model"
  name: string;
  note: string;
  available: boolean;
  unavailable_reason: string | null;
  context_window: number;
  price: { input: number; output: number };
}

export interface ModelProvider {
  id: string;
  name: string;
  status: "ready" | "missing_key" | "invalid_key" | "unverified";
  env_var: string | null;
  message: string;
  default: string;
  models: ModelOption[];
}

export interface ModelCatalog {
  default: string;
  providers: ModelProvider[];
}
