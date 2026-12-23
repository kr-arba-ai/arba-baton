import { createContext, use, useMemo } from "react";
import { between, duration } from "@/lib/format";
import { useNow } from "@/lib/hooks";
import type { Approval, Step } from "@/lib/types";
import type { FileLinks } from "@/parts/markdown";
import { doing } from "@/parts/tools";
import type { Entry, RunState } from "./reducer";
import { useRun } from "./store";

export type Tab = "graph" | "files" | "trace" | "points";

/** 작업 화면에서 지금 무엇을 보고 있는지. */
export interface View {
  tab: Tab;
  showTab: (tab: Tab) => void;
  /** 사용자가 고른 단계. 고르지 않았으면 지금 일하는 단계를 따라간다. */
  step: string | null;
  selectStep: (id: string | null) => void;
  file: string | null;
  openFile: (path: string) => void;
}

export const ViewContext = createContext<View | null>(null);

export function useView(): View {
  const view = use(ViewContext);
  if (!view) throw new Error("ViewContext 밖에서 썼습니다");
  return view;
}

/** 작업에서 나온 파일들. 글에 적힌 파일 이름을 눌러 열 때 쓴다. */
export function useFileLinks(open: View["openFile"]): FileLinks {
  const turns = useRun((s) => s.turns);
  const steps = useRun((s) => s.steps);
  const feeds = useRun((s) => s.feeds);
  return useMemo(() => {
    const paths = new Set([
      ...turns.flatMap((t) => t.files),
      ...steps.flatMap((s) => (s.status === "done" ? s.outputs : [])),
      ...touched(Object.values(feeds).flat()),
    ]);
    const find = (name: string) => {
      if (paths.has(name)) return name;
      const same = [...paths].filter((p) => p.endsWith(`/${name}`));
      return same.length === 1 ? same[0] : undefined;
    };
    return { find, open };
  }, [turns, steps, feeds, open]);
}

/** 기록에 남은, 만들거나 고친 파일. 나중에 지운 것은 뺀다. */
export function touched(entries: Entry[]): string[] {
  const paths = new Set<string>();
  for (const e of entries) if (e.kind === "file") e.action === "deleted" ? paths.delete(e.path) : paths.add(e.path);
  return [...paths];
}

const CHIPS = 6;

/** 요청 하나에서 나온 파일: 앞에 내놓을 결과물과 나머지. 계획에 적힌 파일이 결과물이고, 뒤에 이어 쓰는 단계가 없는 것이 앞에 온다. */
export function results(steps: Step[], entries: Entry[]): { main: string[]; rest: string[] } {
  const files = touched(entries);
  const used = new Set(steps.flatMap((s) => s.after));
  const done = steps.filter((s) => s.status === "done");
  const planned = [...done.filter((s) => !used.has(s.id)), ...done.filter((s) => used.has(s.id))].flatMap((s) => s.outputs);
  const main = [...new Set(planned.length ? planned : files)].slice(0, CHIPS);
  return { main, rest: files.filter((path) => !main.includes(path)) };
}

export const isActive = (state: RunState) => ["queued", "running", "waiting"].includes(state.run.status);

export const isWaiting = (state: RunState, stepId: string) =>
  state.approvals.some((a) => a.status === "pending" && a.step_id === stepId);

/** 따로 고르지 않았을 때 보여 줄 단계: 답을 기다리는 것, 일하는 것, 마지막에 끝난 것 순서. */
function following(state: RunState): Step | undefined {
  const steps = state.steps.filter((s) => s.turn === state.run.turn);
  const pool = steps.length ? steps : state.steps;
  return (
    pool.find((s) => isWaiting(state, s.id)) ??
    pool.find((s) => s.status === "running") ??
    pool
      .filter((s) => s.finished_at)
      .sort((a, b) => (a.finished_at as string).localeCompare(b.finished_at as string))
      .at(-1) ??
    pool[0]
  );
}

export function useShownStep(): Step | undefined {
  const { step } = useView();
  return useRun((state) => state.steps.find((s) => s.id === step) ?? following(state));
}

/** 단계가 실제로 일한 시간(ms). 사용자의 답을 기다린 시간은 뺀다. 시작하지 않았으면 null. */
export function worked(step: Step, approvals: Approval[], now: number): number | null {
  if (!step.started_at || step.status === "pending") return null;
  const mine = approvals.filter((a) => a.step_id === step.id && a.created_at >= (step.started_at as string));
  const asking = mine.find((a) => a.status === "pending");
  const waited = mine.reduce((ms, a) => ms + (a.decided_at ? between(a.created_at, a.decided_at) : 0), 0);
  return Math.max(0, between(step.started_at, step.finished_at ?? asking?.created_at ?? null, now) - waited);
}

/** `worked`를 글로. 일하는 동안에는 1초마다 바뀐다. */
export function useWorked(step: Step | undefined): string {
  const approvals = useRun((s) => s.approvals);
  const now = useNow(useRun((s) => step?.status === "running" && isActive(s)));
  const ms = step ? worked(step, approvals, now) : null;
  return ms === null ? "" : duration(ms);
}

/** 모델 서버가 답하지 못해 다시 부르는 동안 보여 줄 말. 몇 분 걸리기도 한다. */
export const RETRYING = "모델 서버가 답하지 않아 다시 시도하는 중";

/** 단계가 지금 하는 일을 한마디로. */
export function activity(state: RunState, step: Step): string {
  if (isWaiting(state, step.id)) return "답을 기다리는 중";
  if (step.status !== "running") return "";
  if (!isActive(state)) return "멈춰 있음";
  if (state.typing[step.id]?.retrying) return RETRYING;
  if (state.typing[step.id]?.text) return "글을 쓰는 중";
  const last = state.feeds[step.id]?.at(-1);
  if (last?.kind === "tool" && last.ok === undefined) return doing(last.name, last.args);
  if (last?.kind === "check" && last.passed === undefined) return "결과를 확인하는 중";
  return "생각하는 중";
}
