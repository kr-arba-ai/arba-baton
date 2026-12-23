/** 서버(`/api`)가 주고받는 값의 모양. */

export type RunStatus = "queued" | "running" | "waiting" | "paused" | "done" | "failed" | "cancelled";
export type StepStatus = "pending" | "running" | "done" | "failed" | "skipped" | "cancelled";
export type Effort = "" | "low" | "medium" | "high" | "xhigh" | "max";
export type ApprovalMode = "all" | "risky" | "none";

export interface RunOptions {
  model: string;
  effort: Effort;
  approval: ApprovalMode;
  max_parallel: number;
  budget_usd: number | null;
  review: boolean;
  web: boolean;
  knowledge: boolean;
  privacy: boolean;
}

export interface Usage {
  model_calls: number;
  input_tokens: number;
  cached_tokens: number;
  output_tokens: number;
  cost_usd: number;
}

export interface Run extends Usage {
  id: string;
  title: string;
  status: RunStatus;
  phase: string;
  model: string;
  options: RunOptions;
  plan: { title: string; summary: string } | null;
  report: string;
  error: string;
  turn: number;
  source: string;
  parent_id: string | null;
  forked_from: { checkpoint_id: string; phase: string } | null;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  updated_at: string;
  waiting_for: number;
}

export interface RunRow extends Run {
  steps: number;
  steps_done: number;
}

export interface Turn {
  n: number;
  message: string;
  files: string[];
  plan: { title: string; summary: string } | null;
  report: string;
  created_at: string;
  finished_at: string | null;
}

export interface StepSpec {
  id: string;
  title: string;
  role: string;
  instruction: string;
  after: string[];
  outputs: string[];
  done_when: string;
}

export interface Step extends StepSpec {
  turn: number;
  position: number;
  status: StepStatus;
  attempt: number;
  model: string;
  output: string;
  error: string;
  problems: string[];
  started_at: string | null;
  finished_at: string | null;
}

export type ApprovalKind = "plan" | "tool" | "question" | "budget";
export type Action = "approve" | "edit" | "reject" | "answer";

export interface ApprovalDetail {
  // plan
  title?: string;
  summary?: string;
  steps?: StepSpec[];
  // tool
  tool?: string;
  args?: Record<string, unknown>;
  grant?: string;
  // question
  choices?: string[];
  // budget
  limit?: number;
  spent?: number;
}

export interface Decision {
  action: Action;
  message?: string;
  args?: Record<string, unknown>;
  steps?: StepSpec[];
  limit?: number;
  always?: boolean;
}

export interface Approval {
  id: string;
  run_id: string;
  step_id: string | null;
  kind: ApprovalKind;
  title: string;
  detail: ApprovalDetail;
  status: "pending" | "decided" | "cancelled";
  decision: Decision | null;
  created_at: string;
  decided_at: string | null;
  run_title?: string;
}

export interface RunDetail {
  run: Run;
  turns: Turn[];
  steps: Step[];
  approvals: Approval[];
  last_seq: number;
}

/** 실시간 사건. `seq`가 없는 것은 저장되지 않는 것(쓰는 중인 글자 등)이다. */
export interface RunEvent {
  seq?: number;
  kind: string;
  step_id: string | null;
  // biome-ignore lint/suspicious/noExplicitAny: 사건마다 모양이 다르고 run/reducer.ts 한 곳에서만 푼다
  data: any;
  at?: string;
  run_id?: string;
  source?: string;
}

export interface FileInfo {
  path: string;
  size: number;
  modified: number;
  type: string;
}

export interface CallRow {
  id: string;
  step_id: string | null;
  node: string;
  role: string;
  model: string;
  status: "ok" | "error" | "cancelled";
  error: string;
  input_tokens: number;
  cached_tokens: number;
  output_tokens: number;
  thinking_tokens: number;
  cost_usd: number | null;
  first_token_ms: number | null;
  duration_ms: number;
  created_at: string;
}

export interface CallMessage {
  type: string;
  text: string;
  name?: string;
  tools?: { name: string; args: Record<string, unknown> }[];
  info?: Record<string, unknown>;
}

export interface CallDetail extends CallRow {
  request: CallMessage[];
  response: Partial<CallMessage>;
}

export interface Checkpoint {
  id: string;
  at: string;
  turn: number;
  phase: string;
  next: string[];
  steps: number;
  done: string[];
}

export interface Agent {
  id: string;
  name: string;
  summary: string;
  prompt: string;
  tools: string[];
  model: string;
  effort: Effort;
  enabled: boolean;
  builtin: boolean;
  position: number;
  changed: boolean;
  staff: boolean;
}

export interface Team {
  agents: Agent[];
  toolsets: Record<string, string>;
}

export interface McpServer {
  id: string;
  name: string;
  config: { command?: string; args?: string[]; env?: Record<string, string>; url?: string; headers?: Record<string, string> };
  trust: "ask" | "readonly" | "always";
  enabled: boolean;
  tools: { name: string; description: string; read_only: boolean }[];
  error: string;
  checked_at: string | null;
}

export interface KnowledgeDocument {
  id: string;
  title: string;
  media_type: string;
  size: number;
  status: "indexing" | "ready" | "failed";
  error: string;
  chunk_count: number;
  created_at: string;
}

export interface Chunk {
  id: number;
  position: number;
  heading: string;
  content: string;
  token_count: number;
}

export interface Found extends Omit<Chunk, "token_count"> {
  document_id: string;
  title: string;
  score: number;
}

export interface Memory {
  id: string;
  text: string;
  run_id: string;
  at: string;
}

export interface Provider {
  id: string;
  name: string;
  needs: string;
  ready: boolean;
  detail: string;
  web: boolean;
  models: { id: string; name: string; price: { input: number; output: number } | null }[];
}

export interface Settings {
  default_model: string;
  light_model: string;
  fallback_models: string[];
  effort: Exclude<Effort, "">;
  options: RunOptions;
  prices: Record<string, { input: number; output: number; cache_read?: number | null }>;
  about: { schema: string; data_dir: string; embedding_model: string; vector: boolean; version: string };
}

export type Check =
  | { type: "contains"; text: string }
  | { type: "not_contains"; text: string }
  | { type: "regex"; pattern: string }
  | { type: "file"; path: string; text: string }
  | { type: "judge"; criterion: string };

export interface EvalCase {
  id: string;
  name: string;
  goal: string;
  checks: Check[];
}

export interface EvalSetRow {
  id: string;
  name: string;
  description: string;
  created_at: string;
  cases: number;
  last_run_id: string | null;
  last_model: string | null;
  last_at: string | null;
  last_status: string | null;
  last_passed: number | null;
}

export interface EvalResult {
  eval_run_id: string;
  case_id: string;
  trial: number;
  run_id: string | null;
  status: "pending" | "running" | "passed" | "failed" | "error";
  score: number;
  checks: { passed: boolean; reason: string; check?: Check }[];
  cost_usd: number;
  duration_ms: number;
}

export interface EvalRun {
  id: string;
  label: string;
  model: string;
  options: RunOptions;
  status: "running" | "done" | "cancelled";
  created_at: string;
  finished_at: string | null;
  results: EvalResult[];
}

export interface EvalSetDetail {
  set: { id: string; name: string; description: string };
  cases: EvalCase[];
  runs: EvalRun[];
}

export interface UsageRow {
  key: string;
  calls: number;
  errors: number;
  input_tokens: number;
  cached_tokens: number;
  output_tokens: number;
  cost_usd: number;
}

export interface UsageReport {
  total: Omit<UsageRow, "key"> & { p50_ms: number | null; p95_ms: number | null; p50_first_ms: number | null; runs: number };
  by_day: UsageRow[];
  by_model: UsageRow[];
  by_role: UsageRow[];
  by_run: (Omit<UsageRow, "key"> & { id: string; title: string })[];
}

export interface GraphShape {
  versions: Record<string, string>;
  nodes: { id: string; name: string }[];
  edges: { source: string; target: string; conditional: boolean }[];
  mermaid: string;
}
