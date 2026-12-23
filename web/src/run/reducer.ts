/**
 * 사건을 받아 화면에 그릴 상태를 만든다.
 *
 * 처음에 요약(`GET /runs/{id}`)을 받고, 사건은 1번부터 다시 듣는다. 요약에 이미 들어 있는 사건(`summarySeq`까지)은
 * 진행 기록에만 쌓고 요약은 건드리지 않는다. 그래야 끝난 작업을 열 때 지난 상태로 되돌아갔다 오지 않는다.
 */

import type { Approval, ApprovalKind, Run, RunDetail, RunEvent, Step, StepSpec, Turn, WikiChange, WikiKind } from "@/lib/types";

export type Entry = { at: string } & (
  | { kind: "attempt"; attempt: number; model: string }
  | { kind: "tool"; id: string; name: string; args: Record<string, unknown>; ok?: boolean; output?: string; ms?: number }
  | { kind: "text"; id: string; text: string }
  | { kind: "check"; attempt: number; passed?: boolean; problems: string[] }
  | { kind: "notice"; level: "info" | "warning" | "error"; text: string }
  | { kind: "file"; path: string; size: number; action: string }
  | { kind: "memory"; text: string }
  | { kind: "decision"; id: string; approval: ApprovalKind; title: string; action: string; message: string }
  | { kind: "finish"; status: string; error: string }
);

export interface Typing {
  id: string | null;
  text: string;
  thinking: number;
  /** 모델 서버가 답하지 못해 다시 부르는 중. */
  retrying: boolean;
}

export interface Draft {
  title?: string;
  answer?: string;
  summary?: string;
  steps?: Partial<StepSpec>[];
}

export interface NodeState {
  status: "running" | "ok" | "error" | "waiting";
  ms: number;
  at: string;
}

export interface Review {
  turn: number;
  accepted: boolean;
  summary: string;
  added: string[]; // 이 검토가 더한 단계
}

/** 위키 정리가 어디까지 됐는지. */
export interface Building {
  /** 지금 읽는 문서의 이름과 부분. 긴 문서는 나눠 읽는다 */
  document: string;
  part: number;
  parts: number;
  pages: { title: string; kind: WikiKind; done: boolean }[];
  saved: WikiChange[];
}

/** 총괄과 검토처럼 단계에 속하지 않는 일이 지금 쓰고 있는 글의 자리. */
export const LEAD = "";
/** 그런 일의 기록은 몇 번째 요청의 어느 노드에서 한 일인지에 따라 나눠 모은다. */
export const nodeKey = (turn: number, node: string) => `#${turn}/${node}`;

export interface RunState {
  run: Run;
  turns: Turn[];
  steps: Step[];
  approvals: Approval[];
  reviews: Review[];
  feeds: Record<string, Entry[]>;
  nodes: Record<string, NodeState>;
  /** 전체 그래프가 지금 있는 자리. 동시에 도는 단계(`step`)는 빼고 센다. */
  at: { turn: number; node: string };
  /** 실제로 일한 시간. 답을 기다리거나 멈춰 있던 시간은 빼고 센다. */
  work: { ms: number; since: string | null; last: string };
  typing: Record<string, Typing>;
  draft: Draft | null;
  /** 지식에 물었을 때, 모델이 답하기 전에 찾아 둔 문서 조각과 위키 글의 수 */
  found: { passages: number; pages: number } | null;
  building: Building | null;
  summarySeq: number;
  seq: number;
}

export function initial(detail: RunDetail): RunState {
  return {
    run: detail.run,
    turns: detail.turns,
    steps: detail.steps,
    approvals: detail.approvals,
    reviews: [],
    feeds: {},
    nodes: {},
    at: { turn: 0, node: "" },
    work: { ms: 0, since: null, last: "" },
    typing: {},
    draft: null,
    found: null,
    building: null,
    summarySeq: detail.last_seq,
    seq: 0,
  };
}

/** 쓰던 글이 끝났다는 뜻인 사건. 서버의 recorder.FINAL과 같다. */
const FINAL = new Set(["message", "tool.started", "plan.ready", "step.started", "step.finished", "report.ready"]);

/** 한 번에 받은 사건들을 차례로 적용한다. 바뀐 부분만 새 객체가 되므로 나머지 화면은 다시 그리지 않는다. */
export function reduce(before: RunState, events: RunEvent[]): RunState {
  const state = { ...before };
  const owned = new Set<string>();

  const feed = (stepId: string | null): Entry[] => {
    const owner = stepId ?? nodeKey(state.at.turn, state.at.node);
    if (!owned.has(owner)) {
      owned.add(owner);
      state.feeds = { ...state.feeds, [owner]: [...(state.feeds[owner] ?? [])] };
    }
    return state.feeds[owner] as Entry[];
  };
  const patchStep = (id: string, change: Partial<Step>) => {
    state.steps = state.steps.map((s) => (s.id === id ? { ...s, ...change } : s));
  };
  const patchTurn = (n: number, change: Partial<Turn>) => {
    state.turns = state.turns.map((t) => (t.n === n ? { ...t, ...change } : t));
  };
  const addSteps = (specs: StepSpec[], turn: number) => {
    const last = Math.max(0, ...state.steps.map((s) => s.position));
    const known = new Set(state.steps.map((s) => s.id));
    const fresh = specs.filter((s) => !known.has(s.id)).map((s, i) => ({ ...s, ...BLANK, turn, position: last + i + 1 }));
    state.steps = [...state.steps, ...fresh];
  };

  for (const event of events) {
    const { kind, data } = event;
    const owner = event.step_id ?? LEAD;
    const at = event.at ?? "";
    if (event.seq !== undefined) {
      if (event.seq <= state.seq) continue;
      state.seq = event.seq;
    }
    const live = event.seq === undefined || event.seq > state.summarySeq;
    if (at && kind !== "run.status") state.work = { ...state.work, last: at };
    if (FINAL.has(kind) && state.typing[owner]) {
      const { [owner]: _, ...rest } = state.typing;
      state.typing = rest;
    }

    switch (kind) {
      case "run.status": {
        if (data.status !== "running") state.typing = {};
        const { ms, since, last } = state.work;
        // 서버가 죽었다 살아나면 'running'이 연달아 온다. 앞의 것은 마지막으로 무언가 한 때까지만 센다.
        const until = data.status === "running" ? last : at;
        state.work = {
          ms: ms + (since ? Date.parse(until) - Date.parse(since) : 0),
          since: data.status === "running" ? at : null,
          last: at,
        };
        if (live) {
          const ended = ["done", "failed", "cancelled"].includes(data.status);
          state.run = {
            ...state.run,
            status: data.status,
            error: data.error ?? "",
            started_at: state.run.started_at ?? (data.status === "running" ? at : null),
            finished_at: ended ? at : null,
          };
          if (data.status === "failed" || data.status === "cancelled") {
            state.steps = state.steps.map((s) => (s.status === "running" ? { ...s, status: "cancelled", finished_at: at } : s));
          }
          if (data.status === "cancelled") {
            state.approvals = state.approvals.map((a) => (a.status === "pending" ? { ...a, status: "cancelled" } : a));
          }
        }
        break;
      }

      case "turn.started":
        state.nodes = {};
        state.at = { turn: data.n, node: "" };
        state.draft = null;
        state.found = null;
        if (live) {
          const steps = state.steps.map((s) =>
            s.status === "pending" || s.status === "running" ? { ...s, status: "cancelled" as const } : s,
          );
          state.steps = steps;
          state.run = { ...state.run, turn: data.n, report: "", error: "" };
          const turn = {
            n: data.n,
            message: data.message,
            files: data.files,
            plan: null,
            report: "",
            sources: [],
            created_at: at,
            finished_at: null,
          };
          state.turns = [...state.turns.filter((t) => t.n !== data.n), turn];
        }
        break;

      case "node.started":
        if (data.name !== "step") {
          state.nodes = { ...state.nodes, [data.name]: { status: "running", ms: 0, at } };
          state.at = { turn: state.at.turn, node: data.name };
        }
        if (live) state.run = { ...state.run, phase: data.name };
        break;
      case "node.finished":
        if (data.name !== "step") state.nodes = { ...state.nodes, [data.name]: { status: data.how, ms: data.ms, at } };
        if (data.name === "plan") state.draft = null;
        break;

      case "plan.ready":
        state.draft = null;
        if (live) {
          const plan = { title: data.title, summary: data.summary };
          state.run = { ...state.run, plan, title: data.turn === 1 ? data.title : state.run.title };
          patchTurn(data.turn, { plan });
          state.steps = state.steps.filter((s) => s.turn !== data.turn);
          addSteps(data.steps, data.turn);
        }
        break;

      case "step.started":
        feed(event.step_id).push({ kind: "attempt", attempt: data.attempt, model: data.model, at });
        if (live) {
          const started = state.steps.find((s) => s.id === owner)?.started_at ?? at;
          patchStep(owner, {
            status: "running",
            attempt: data.attempt,
            model: data.model,
            error: "",
            started_at: started,
            finished_at: null,
          });
        }
        break;
      case "check.started":
        feed(event.step_id).push({ kind: "check", attempt: data.attempt, problems: [], at });
        break;
      case "check.failed":
        closeCheck(feed(event.step_id), false, data.problems);
        break;
      case "step.finished":
        closeCheck(feed(event.step_id), data.status === "done", data.problems);
        if (data.status !== "done") feed(event.step_id).push({ kind: "finish", status: data.status, error: data.error, at });
        if (live)
          patchStep(owner, {
            status: data.status,
            output: data.output,
            error: data.error,
            problems: data.problems,
            finished_at: at,
          });
        break;
      case "steps.reset":
        // 검토와 보고도 다시 한다. 단계를 더한 검토는 그 단계가 남아 있으므로 남긴다.
        state.reviews = state.reviews.filter((r) => r.turn !== state.run.turn || r.added.length);
        if (live) {
          for (const id of data.ids) patchStep(id, { ...BLANK });
          state.run = { ...state.run, report: "" };
          patchTurn(state.run.turn, { report: "", finished_at: null });
        }
        break;

      case "review.finished":
        state.reviews = [
          ...state.reviews,
          { turn: data.turn, accepted: data.accepted, summary: data.summary, added: data.steps.map((s: StepSpec) => s.id) },
        ];
        if (live) addSteps(data.steps, data.turn);
        break;
      case "report.ready":
        state.draft = null;
        if (live) {
          state.run = { ...state.run, report: data.report, title: (state.run.turn === 1 && data.title) || state.run.title };
          patchTurn(state.run.turn, { report: data.report, sources: data.sources ?? [], finished_at: at });
        }
        break;

      case "ask.found":
        state.found = data;
        break;
      case "wiki.reading":
        state.building = {
          document: data.title,
          part: data.part,
          parts: data.parts,
          pages: [],
          saved: state.building?.saved ?? [],
        };
        break;
      case "wiki.planned":
        if (state.building) state.building = { ...state.building, pages: data.pages.map((p: object) => ({ ...p, done: false })) };
        break;
      case "wiki.written":
        if (state.building) {
          const pages = state.building.pages.map((p) => (p.title === data.title ? { ...p, done: true } : p));
          state.building = { ...state.building, pages };
        }
        break;
      case "wiki.saved":
        if (state.building) {
          const saved = new Map(state.building.saved.map((p) => [p.id, p]));
          for (const page of data.pages as WikiChange[]) // 이번에 새로 쓴 글은 뒤에서 또 고쳐도 새 글이다
            saved.set(page.id, saved.get(page.id)?.change === "created" ? { ...page, change: "created" } : page);
          state.building = { ...state.building, saved: [...saved.values()] };
        }
        break;

      case "approval.opened":
        if (live) {
          const approval: Approval = {
            id: data.id,
            run_id: state.run.id,
            step_id: event.step_id,
            kind: data.kind,
            title: data.title,
            detail: data.detail,
            status: "pending",
            decision: null,
            created_at: at,
            decided_at: null,
          };
          state.approvals = [...state.approvals.filter((a) => a.id !== data.id), approval];
        }
        break;
      case "approval.decided":
        feed(event.step_id).push({
          kind: "decision",
          id: data.id,
          approval: data.kind,
          title: data.title,
          action: data.action,
          message: data.message,
          at,
        });
        if (live) {
          const decision = { action: data.action, message: data.message };
          state.approvals = state.approvals.map((a) =>
            a.id === data.id ? { ...a, status: "decided", decision, decided_at: at } : a,
          );
        }
        break;

      case "tool.started":
        feed(event.step_id).push({ kind: "tool", id: data.id, name: data.name, args: data.args, at });
        break;
      case "tool.finished": {
        const entries = feed(event.step_id);
        const index = entries.findLastIndex((e) => e.kind === "tool" && e.id === data.id);
        const done = { ok: data.ok as boolean, output: data.output as string, ms: data.ms as number | undefined };
        const open = entries[index];
        if (open?.kind === "tool") entries[index] = { ...open, ...done };
        else entries.push({ kind: "tool", id: data.id, name: data.name, args: data.args ?? {}, at, ...done }); // 제공자가 직접 실행한 도구
        break;
      }
      case "message":
        feed(event.step_id).push({ kind: "text", id: data.id, text: data.text, at });
        break;
      case "notice":
        feed(event.step_id).push({ kind: "notice", level: data.level, text: data.text, at });
        break;
      case "file":
        feed(event.step_id).push({ kind: "file", path: data.path, size: data.size, action: data.action, at });
        break;
      case "memory":
        feed(event.step_id).push({ kind: "memory", text: data.text, at });
        break;

      case "typing":
        state.typing = { ...state.typing, [owner]: data };
        break;
      case "retrying":
      case "thinking":
      case "delta": {
        const now = state.typing[owner];
        const typing = {
          ...(now?.id === data.id && now ? now : { id: data.id, text: "", thinking: 0 }),
          retrying: kind === "retrying",
        };
        if (kind === "thinking") typing.thinking = data.tokens;
        if (kind === "delta") typing.text += data.text;
        state.typing = { ...state.typing, [owner]: typing };
        break;
      }
      case "draft":
        state.draft = data;
        break;
      case "usage":
        state.run = { ...state.run, ...data };
        break;
    }
  }
  return state;
}

/** 아직 결과가 없는 마지막 확인에 결과를 적는다. */
function closeCheck(entries: Entry[], passed: boolean, problems: string[]) {
  const index = entries.findLastIndex((e) => e.kind === "check" && e.passed === undefined);
  const open = entries[index];
  if (open?.kind === "check") entries[index] = { ...open, passed, problems };
}

const BLANK = {
  status: "pending" as const,
  attempt: 0,
  model: "",
  output: "",
  error: "",
  problems: [],
  started_at: null,
  finished_at: null,
};
