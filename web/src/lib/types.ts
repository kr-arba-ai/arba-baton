/** 서버(`/api`)가 주고받는 값의 모양. */

export type RunStatus = "queued" | "running" | "waiting" | "paused" | "done" | "failed" | "cancelled";
export type StepStatus = "pending" | "running" | "done" | "failed" | "skipped" | "cancelled";
/** 모델이 답하기 전에 생각하는 정도. 얕은 것부터 */
export type Level = "none" | "minimal" | "low" | "medium" | "high" | "xhigh" | "max";
/** 빈 글은 고르지 않았다는 뜻이다. 모델에 정해 둔 대로 한다 */
export type Effort = "" | Level;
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
  /** 답에 단 근거. 지식에 물었을 때만 있다 */
  sources: Source[];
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
  effort: Effort;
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
  /** 웹 페이지를 등록했으면 그 주소 */
  source: string;
  /** 위키에 반영했는지. 빈 글이면 아직, `waiting`이면 차례를 기다린다 */
  wiki: "" | "waiting" | "done";
  /** 이 문서의 요약 글 */
  page_id: string | null;
  summary: string | null;
}

/** 문서를 등록하고 받는 답. `same_name`은 이름이 같은 다른 문서다. */
export interface AddedDocument {
  id: string;
  title: string;
  created: boolean;
  updated?: boolean;
  same_name: { id: string; title: string; created_at: string }[];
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

/** 글에 단 근거 하나. 그 문서를 지웠거나 그 부분이 바뀌었으면 `document_id`가 없다. */
export interface Source {
  n: number;
  document_id: string | null;
  position: number;
  title: string;
  heading: string;
  content: string;
}

export type WikiKind = "summary" | "concept" | "entity" | "howto" | "answer";

export interface WikiRef {
  id: string;
  title: string;
  kind: WikiKind;
  summary: string;
}

export interface WikiRow extends WikiRef {
  aliases: string[];
  version: number;
  /** 사람이 고친 글 */
  edited: boolean;
  /** 모델이 새 내용을 제안했다 */
  proposed: boolean;
  updated_at: string;
  /** 이 글로 이어진 글의 수 */
  links: number;
  /** 근거로 삼은 문서의 수 */
  documents: number;
}

export interface WikiChange {
  id: string;
  title: string;
  kind: WikiKind;
  change: "created" | "updated" | "proposed";
}

export interface WikiTrouble {
  page_id: string;
  title: string;
  kind: "proposal" | "conflict" | "gone" | "broken" | "alone";
  text: string;
}

export interface Wiki {
  pages: WikiRow[];
  log: { id: number; run_id: string | null; title: string; pages: WikiChange[]; created_at: string }[];
  troubles: WikiTrouble[];
  /** 마지막 정리 */
  run: Pick<Run, "id" | "status" | "error" | "model"> | null;
}

export interface WikiText {
  title: string;
  kind: WikiKind;
  summary: string;
  aliases: string[];
  body: string;
}

export interface WikiPage extends WikiText {
  id: string;
  version: number;
  edited: boolean;
  proposal: (WikiText & { sources: Source[]; reason: string }) | null;
  updated_at: string;
  sources: Source[];
  links: WikiRef[];
  backlinks: WikiRef[];
  revisions: { version: number; title: string; reason: string; author: "model" | "person"; created_at: string }[];
}

/** 전에 물은 것 */
export interface Asked {
  id: string;
  title: string;
  status: RunStatus;
  created_at: string;
}

export interface Memory {
  id: string;
  text: string;
  run_id: string;
  at: string;
}

export interface Model {
  id: string;
  name: string;
  /** 고를 수 있는 정도. 비어 있으면 고를 수 없는 모델이다 */
  efforts: Level[];
  /** 고르지 않았을 때의 정도. 제공자가 알려 주지 않으면 빈 글 */
  effort: Effort;
  /** 확인이나 요약처럼 가벼운 일을 맡았을 때, 고르지 않았으면 쓸 정도 */
  light_effort: Effort;
  price: { input: number; output: number } | null;
}

export interface Provider {
  id: string;
  name: string;
  needs: string;
  ready: boolean;
  detail: string;
  web: boolean;
  models: Model[];
}

export interface Settings {
  default_model: string;
  light_model: string;
  /** 가벼운 모델이 생각할 정도. 빈 글이면 그 모델의 `light_effort` */
  light_effort: Effort;
  fallback_models: string[];
  /** 대신 쓸 때 생각할 정도. 여기에 없는 모델은 평소대로 */
  fallback_efforts: Record<string, Level>;
  /** 모델마다 정해 둔, 평소 생각할 정도 */
  efforts: Record<string, Level>;
  options: RunOptions;
  /** 지식에 답하고 위키를 정리하는 모델. 빈 글이면 기본 모델 */
  knowledge_model: string;
  knowledge_effort: Effort;
  /** 문서를 등록하면 바로 위키에 반영한다 */
  wiki_auto: boolean;
  /** 위키를 쓸 때 지킬 것 */
  wiki_rules: string;
  prices: Record<string, { input: number; output: number; cache_read?: number | null }>;
  about: {
    schema: string;
    data_dir: string;
    embedding_model: string;
    embedding_error: string;
    embedded: number;
    chunks: number;
    vector: boolean;
    version: string;
  };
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
  nodes: { id: string; name: string }[];
  edges: { source: string; target: string; conditional: boolean }[];
  mermaid: string;
}

export interface Graphs {
  /** 작업, 위키 정리, 지식에 묻기 */
  graphs: Record<"run" | "wiki" | "ask", GraphShape>;
  versions: Record<string, string>;
}
