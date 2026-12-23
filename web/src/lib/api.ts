import type * as T from "./types";

export class ApiError extends Error {
  status: number;
  problems: string[];

  constructor(status: number, message: string, problems: string[] = []) {
    super(message);
    this.status = status;
    this.problems = problems;
  }
}

/** 접속 키가 필요하다는 답을 받으면 부른다. 로그인 화면을 띄우는 쪽이 정한다. */
export const session = { onExpired: () => {} };

async function request<R = void>(method: string, path: string, body?: unknown): Promise<R> {
  const init: RequestInit = { method };
  if (body instanceof FormData) init.body = body;
  else if (body !== undefined) {
    init.body = JSON.stringify(body);
    init.headers = { "content-type": "application/json" };
  }
  let response: Response;
  try {
    response = await fetch(`/api${path}`, init);
  } catch {
    throw new ApiError(0, "서버에 연결할 수 없습니다. 서버가 켜져 있는지 확인하세요.");
  }
  if (response.ok) {
    const text = await response.text();
    return (text ? JSON.parse(text) : undefined) as R;
  }
  const answer = await response.json().catch(() => null);
  if (response.status === 401 && path !== "/login") session.onExpired();
  throw new ApiError(response.status, explain(answer?.detail, response.status), answer?.problems);
}

/** FastAPI는 값이 틀리면 `detail`에 틀린 칸의 목록을 준다. */
function explain(detail: unknown, status: number): string {
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) return detail.map((d) => `${d.loc?.slice(1).join(".")}: ${d.msg}`).join("\n");
  return status >= 500 ? "서버에서 오류가 났습니다. 서버 기록을 확인하세요." : `요청이 거절됐습니다 (${status})`;
}

const get = <R>(path: string) => request<R>("GET", path);
const post = <R = void>(path: string, body?: unknown) => request<R>("POST", path, body);
const put = (path: string, body: unknown) => request("PUT", path, body);
const patch = (path: string, body: unknown) => request("PATCH", path, body);
const remove = (path: string) => request("DELETE", path);

function query(values: Record<string, string | number | undefined | null>): string {
  const given = Object.entries(values).filter(([, v]) => v !== undefined && v !== null && v !== "");
  return given.length ? `?${new URLSearchParams(given.map(([k, v]) => [k, String(v)]))}` : "";
}

function form(files: File[]): FormData {
  const data = new FormData();
  for (const file of files) data.append("files", file);
  return data;
}

export const fileUrl = (runId: string, path: string, download = false) =>
  `/api/runs/${runId}/files/${path.split("/").map(encodeURIComponent).join("/")}${download ? "?download=true" : ""}`;

export const api = {
  login: (token: string) => post("/login", { token }),

  runs: (filter: { text?: string; status?: string; before?: string; limit?: number } = {}) =>
    get<T.RunRow[]>(`/runs${query(filter)}`),
  run: (id: string) => get<T.RunDetail>(`/runs/${id}`),
  createRun: (message: string, options: T.RunOptions, files: string[]) =>
    post<{ id: string }>("/runs", { message, options, files }),
  sendMessage: (id: string, message: string, files: string[]) => post(`/runs/${id}/messages`, { message, files }),
  renameRun: (id: string, title: string) => patch(`/runs/${id}`, { title }),
  deleteRun: (id: string) => remove(`/runs/${id}`),
  control: (id: string, action: "pause" | "resume" | "retry" | "cancel") => post(`/runs/${id}/${action}`),
  checkpoints: (id: string) => get<T.Checkpoint[]>(`/runs/${id}/checkpoints`),
  fork: (id: string, checkpointId: string, options: T.RunOptions | null) =>
    post<{ id: string }>(`/runs/${id}/fork`, { checkpoint_id: checkpointId, options }),
  calls: (id: string) => get<T.CallRow[]>(`/runs/${id}/calls`),
  call: (id: string) => get<T.CallDetail>(`/calls/${id}`),
  files: (id: string) => get<T.FileInfo[]>(`/runs/${id}/files`),
  openFolder: (id: string) => post(`/runs/${id}/open`),
  upload: (files: File[]) => post<{ id: string; name: string; size: number }[]>("/uploads", form(files)),

  approvals: () => get<T.Approval[]>("/approvals"),
  decide: (id: string, decision: T.Decision) => post(`/approvals/${id}`, decision),

  documents: () => get<T.KnowledgeDocument[]>("/documents"),
  uploadDocuments: (files: File[]) => post<T.AddedDocument[]>("/documents/upload", form(files)),
  writeDocument: (title: string, text: string) => post<T.AddedDocument>("/documents", { title, text }),
  linkDocument: (url: string) => post<T.AddedDocument>("/documents/link", { url }),
  chunks: (id: string) => get<T.Chunk[]>(`/documents/${id}`),
  deleteDocument: (id: string) => remove(`/documents/${id}`),
  searchDocuments: (q: string) => get<T.Found[]>(`/documents/search${query({ q })}`),
  memories: () => get<T.Memory[]>("/memories"),
  deleteMemory: (id: string) => remove(`/memories/${id}`),

  ask: (question: string) => post<{ id: string }>("/ask", { question }),
  asked: () => get<T.Asked[]>("/ask"),
  wiki: () => get<T.Wiki>("/wiki"),
  buildWiki: (documents: string[] | null) => post<{ id: string }>("/wiki/build", { documents }),
  wikiPage: (id: string) => get<T.WikiPage>(`/wiki/pages/${id}`),
  createPage: (page: T.WikiText) => post<{ id: string }>("/wiki/pages", page),
  savePage: (id: string, version: number, page: T.WikiText) => put(`/wiki/pages/${id}`, { ...page, version }),
  deletePage: (id: string) => remove(`/wiki/pages/${id}`),
  revision: (id: string, version: number) => get<T.WikiText>(`/wiki/pages/${id}/revisions/${version}`),
  restorePage: (id: string, version: number) => post(`/wiki/pages/${id}/restore`, { version }),
  decideProposal: (id: string, accept: boolean) => post(`/wiki/pages/${id}/proposal`, { accept }),
  keepAnswer: (runId: string, turn: number) => post<{ id: string }>("/wiki/answers", { run_id: runId, turn }),

  team: () => get<T.Team>("/agents"),
  createAgent: (agent: T.Agent) => post<{ id: string }>("/agents", agent),
  saveAgent: (agent: T.Agent) => put(`/agents/${agent.id}`, agent),
  resetAgent: (id: string) => remove(`/agents/${id}`),
  mcpServers: () => get<T.McpServer[]>("/mcp-servers"),
  addMcpServer: (server: Partial<T.McpServer>) => post<{ id: string }>("/mcp-servers", server),
  saveMcpServer: (server: T.McpServer) => put(`/mcp-servers/${server.id}`, server),
  checkMcpServer: (id: string) => post(`/mcp-servers/${id}/check`),
  deleteMcpServer: (id: string) => remove(`/mcp-servers/${id}`),

  evalSets: () => get<T.EvalSetRow[]>("/evals"),
  evalSet: (id: string) => get<T.EvalSetDetail>(`/evals/${id}`),
  createEvalSet: (set: { name: string; description: string; cases: T.EvalCase[] }) => post<{ id: string }>("/evals", set),
  createExampleSet: () => post<{ id: string }>("/evals/example"),
  saveEvalSet: (id: string, set: { name: string; description: string; cases: T.EvalCase[] }) => put(`/evals/${id}`, set),
  deleteEvalSet: (id: string) => remove(`/evals/${id}`),
  startEval: (id: string, body: { label: string; options: T.RunOptions; repeat: number }) =>
    post<{ id: string }>(`/evals/${id}/runs`, body),
  cancelEval: (id: string) => post(`/evals/runs/${id}/cancel`),
  deleteEval: (id: string) => remove(`/evals/runs/${id}`),

  health: () => get<{ version: string; busy: number }>("/health"),
  settings: () => get<T.Settings>("/settings"),
  saveSettings: (values: Partial<Omit<T.Settings, "about">>) => patch("/settings", values),
  models: (fresh = false) => get<T.Provider[]>(`/models${fresh ? "?fresh=true" : ""}`),
  usage: (days: number) => get<T.UsageReport>(`/usage${query({ days })}`),
  graph: () => get<T.GraphShape>("/graph"),
};
