/** 시험에서 쓰는 작업 하나. */

import type { Approval, Run, RunDetail, RunEvent, Step, StepSpec } from "@/lib/types";
import { type RunState, reduce } from "./reducer";

/** 시작하고 `seconds` 초 뒤 */
export const at = (seconds: number) => new Date(Date.UTC(2026, 0, 2, 3, 0, seconds)).toISOString();

export const spec = (id: string, after: string[] = [], outputs: string[] = []): StepSpec => ({
  id,
  title: `${id} 하기`,
  role: "writer",
  instruction: "",
  after,
  outputs,
  done_when: "",
});

export const step = (id: string, more: Partial<Step> = {}): Step => ({
  ...spec(id),
  turn: 1,
  position: 1,
  status: "done",
  attempt: 1,
  model: "",
  output: "",
  error: "",
  problems: [],
  started_at: at(0),
  finished_at: at(10),
  ...more,
});

export const approval = (id: string, more: Partial<Approval> = {}): Approval => ({
  id,
  run_id: "r1",
  step_id: null,
  kind: "tool",
  title: "",
  detail: {},
  status: "pending",
  decision: null,
  created_at: at(0),
  decided_at: null,
  ...more,
});

export function detail(run: Partial<Run> = {}, more: Partial<RunDetail> = {}): RunDetail {
  return {
    run: {
      id: "r1",
      title: "첫 줄",
      status: "queued",
      phase: "",
      model: "demo:team",
      options: {
        model: "demo:team",
        effort: "",
        approval: "all",
        max_parallel: 3,
        budget_usd: null,
        review: true,
        web: false,
        knowledge: true,
        privacy: true,
      },
      plan: null,
      report: "",
      error: "",
      turn: 0,
      source: "web",
      parent_id: null,
      forked_from: null,
      created_at: at(0),
      started_at: null,
      finished_at: null,
      updated_at: at(0),
      waiting_for: 0,
      model_calls: 0,
      input_tokens: 0,
      cached_tokens: 0,
      output_tokens: 0,
      cost_usd: 0,
      ...run,
    },
    turns: [],
    steps: [],
    approvals: [],
    last_seq: 0,
    ...more,
  };
}

/** [몇 초 뒤, 사건 이름, 내용, 어느 단계]. 저장되는 사건이라 번호가 붙는다. */
export type Beat = [seconds: number, kind: string, data?: unknown, stepId?: string];

export const events = (beats: Beat[], from = 1): RunEvent[] =>
  beats.map(([seconds, kind, data = {}, stepId], i) => ({ seq: from + i, kind, data, step_id: stepId ?? null, at: at(seconds) }));

export const play = (state: RunState, ...beats: Beat[]) => reduce(state, events(beats, state.seq + 1));
