import { expect, test } from "vitest";
import { initial, LEAD, nodeKey, type RunState, reduce } from "./reducer";
import { approval, at, type Beat, detail, events, play, spec, step } from "./samples";

const PLAN = { turn: 1, title: "비교표", summary: "둘을 비교한다", steps: [spec("a"), spec("b", ["a"])] };

/** 계획부터 보고까지: a는 한 번 다시 했고, 검토가 c를 더했다. */
const STORY: Beat[] = [
  [0, "run.status", { status: "running" }],
  [0, "turn.started", { n: 1, message: "비교해 줘", files: [] }],
  [0, "node.started", { name: "plan" }],
  [2, "plan.ready", PLAN],
  [2, "node.finished", { name: "plan", how: "ok", ms: 2000 }],
  [3, "step.started", { attempt: 1, model: "m" }, "a"],
  [4, "tool.started", { id: "t1", name: "write_file", args: { path: "a.md" } }, "a"],
  [5, "tool.finished", { id: "t1", name: "write_file", ok: true, output: "썼다", ms: 900 }, "a"],
  [6, "check.started", { attempt: 1 }, "a"],
  [7, "check.failed", { problems: ["표가 없다"] }, "a"],
  [8, "step.started", { attempt: 2, model: "m" }, "a"],
  [9, "check.started", { attempt: 2 }, "a"],
  [10, "step.finished", { status: "done", output: "a 끝", error: "", problems: [] }, "a"],
  [10, "step.started", { attempt: 1, model: "m" }, "b"],
  [12, "step.finished", { status: "done", output: "b 끝", error: "", problems: [] }, "b"],
  [13, "review.finished", { turn: 1, accepted: false, summary: "출처가 빠졌다", steps: [spec("c")] }],
  [14, "step.started", { attempt: 1, model: "m" }, "c"],
  [15, "step.finished", { status: "done", output: "c 끝", error: "", problems: [] }, "c"],
  [16, "review.finished", { turn: 1, accepted: true, summary: "됐다", steps: [] }],
  [17, "report.ready", { report: "다 했습니다", title: "둘 비교" }],
  [18, "run.status", { status: "done" }],
];

const statuses = (state: RunState) => Object.fromEntries(state.steps.map((s) => [s.id, `${s.status} ${s.attempt}`]));

test("사건만으로 작업의 처음부터 끝까지를 그린다", () => {
  const state = play(initial(detail()), ...STORY);
  expect(state.run).toMatchObject({ status: "done", title: "둘 비교", report: "다 했습니다", turn: 1, finished_at: at(18) });
  expect(state.turns).toMatchObject([{ n: 1, report: "다 했습니다", plan: { title: "비교표" } }]);
  expect(statuses(state)).toEqual({ a: "done 2", b: "done 1", c: "done 1" });
  expect(state.steps.map((s) => s.position)).toEqual([1, 2, 3]);
  expect(state.reviews.map((r) => [r.accepted, r.added])).toEqual([
    [false, ["c"]],
    [true, []],
  ]);
  const checks = state.feeds.a?.flatMap((e) => (e.kind === "check" ? [[e.passed, e.problems]] : []));
  expect(checks).toEqual([
    [false, ["표가 없다"]],
    [true, []],
  ]);
  expect(state.steps[0]?.started_at, "다시 해도 처음 시작한 때를 지킨다").toBe(at(3));
});

test("한꺼번에 받든 하나씩 받든, 두 번 받든 결과가 같다", () => {
  const start = initial(detail());
  const all = events(STORY);
  const once = reduce(start, all);
  expect(all.reduce((state, event) => reduce(state, [event]), start)).toEqual(once);
  expect(reduce(once, all)).toEqual(once);
});

test("요약에 이미 든 사건은 기록에만 쌓는다", () => {
  const done = play(initial(detail()), ...STORY);
  const saved = detail(done.run, { turns: done.turns, steps: done.steps, last_seq: STORY.length });
  const half = play(initial(saved), ...STORY.slice(0, 9));
  expect(half.run, "끝난 작업을 여는 동안 지난 상태로 되돌아가 보이면 안 된다").toEqual(done.run);
  expect(half.steps).toEqual(done.steps);
  expect(half.feeds.a?.length).toBe(3);
  expect(play(half, ...STORY.slice(9)).feeds).toEqual(done.feeds);
});

test("실패한 단계를 다시 하면 보고와 마지막 검토도 다시 한다", () => {
  const state = play(initial(detail()), ...STORY, [20, "steps.reset", { ids: ["b"] }]);
  expect(statuses(state)).toEqual({ a: "done 2", b: "pending 0", c: "done 1" });
  expect([state.run.report, state.turns[0]?.report, state.turns[0]?.finished_at]).toEqual(["", "", null]);
  expect(
    state.reviews.map((r) => r.added),
    "단계를 더한 검토는 그 단계와 함께 남는다",
  ).toEqual([["c"]]);
});

test("기다리거나 멈춘 시간은 일한 시간이 아니다", () => {
  const state = play(
    initial(detail()),
    [0, "run.status", { status: "running" }],
    [10, "run.status", { status: "waiting" }],
    [500, "run.status", { status: "running" }],
    [505, "message", { id: "m", text: "하는 중" }],
    // 여기서 서버가 죽었다. 다시 켜져 'running'이 이어서 온다
    [900, "run.status", { status: "running" }],
    [920, "run.status", { status: "done" }],
  );
  expect(state.work).toMatchObject({ ms: 35_000, since: null });
});

test("쓰는 중인 글은 이어 붙이고, 다 쓰면 지운다", () => {
  const live = (kind: string, data: object) => ({ kind, data, step_id: "a" });
  let state = play(initial(detail()), ...STORY.slice(0, 6));
  state = reduce(state, [live("retrying", { id: "m1" })]);
  expect(state.typing.a).toEqual({ id: "m1", text: "", thinking: 0, retrying: true });
  state = reduce(state, [live("thinking", { id: "m1", tokens: 120 }), live("delta", { id: "m1", text: "안" })]);
  state = reduce(state, [live("delta", { id: "m1", text: "녕" })]);
  expect(state.typing.a).toEqual({ id: "m1", text: "안녕", thinking: 120, retrying: false });
  state = reduce(state, [live("delta", { id: "m2", text: "새 글" })]);
  expect(state.typing.a?.text).toBe("새 글");
  state = play(state, [6, "message", { id: "m2", text: "새 글입니다" }, "a"]);
  expect(state.typing.a).toBeUndefined();
  expect(state.feeds.a?.at(-1)).toMatchObject({ kind: "text", text: "새 글입니다" });
});

test("바뀌지 않은 부분은 같은 객체로 남는다", () => {
  const before = play(initial(detail()), ...STORY.slice(0, 8));
  const after = reduce(before, [{ kind: "delta", data: { id: "m", text: "가" }, step_id: "a" }]);
  for (const key of ["run", "turns", "steps", "feeds", "approvals", "nodes"] as const) expect(after[key]).toBe(before[key]);
  const next = play(before, [9, "notice", { level: "info", text: "알림" }, "b"]);
  expect(next.feeds.a).toBe(before.feeds.a);
  expect(before.feeds.b, "받은 상태를 고치지 않는다").toBeUndefined();
});

test("승인은 열리고 닫히며, 취소하면 함께 닫힌다", () => {
  const ask = { id: "p1", kind: "tool", title: "명령", detail: { tool: "run_command" } };
  let state = play(initial(detail()), ...STORY.slice(0, 6), [5, "approval.opened", ask, "a"]);
  expect(state.approvals).toMatchObject([{ id: "p1", status: "pending", step_id: "a" }]);
  state = play(
    state,
    [9, "approval.decided", { ...ask, action: "approve", message: "" }, "a"],
    [9, "approval.opened", { ...ask, id: "p2" }, "a"],
  );
  expect(state.approvals.map((a) => a.status)).toEqual(["decided", "pending"]);
  state = play(state, [12, "run.status", { status: "cancelled" }]);
  expect(state.approvals.map((a) => a.status)).toEqual(["decided", "cancelled"]);
  expect(statuses(state)).toEqual({ a: "cancelled 1", b: "pending 0" });
});

test("단계 밖의 일은 요청과 노드별로 나눠 모은다", () => {
  const state = play(
    initial(detail()),
    [0, "turn.started", { n: 1, message: "", files: [] }],
    [0, "node.started", { name: "plan" }],
    [1, "tool.finished", { id: "w1", name: "web_search", args: { query: "langgraph" }, ok: true, output: "3건" }],
    [2, "node.started", { name: "review" }],
    [3, "message", { id: "m", text: "훑어봄" }],
  );
  expect(state.feeds[nodeKey(1, "plan")]).toMatchObject([{ kind: "tool", name: "web_search", ok: true }]);
  expect(state.feeds[nodeKey(1, "review")]).toMatchObject([{ kind: "text", text: "훑어봄" }]);
  expect(state.feeds[LEAD]).toBeUndefined();
});

test("이어서 요청하면 남아 있던 단계는 접고 새로 시작한다", () => {
  const saved = detail(
    { status: "failed", turn: 1, report: "", error: "한도" },
    { steps: [step("a"), step("b", { status: "pending" })], approvals: [approval("p", { status: "decided" })] },
  );
  const state = play(initial(saved), [30, "turn.started", { n: 2, message: "이어서", files: [] }]);
  expect(state.steps.map((s) => s.status)).toEqual(["done", "cancelled"]);
  expect(state.run).toMatchObject({ turn: 2, error: "" });
});

test("지식에 물은 답과 근거는 물음마다 남는다", () => {
  const source = { n: 1, document_id: "d1", position: 0, title: "휴가 규정", heading: "연차", content: "15일이다." };
  const state = play(
    initial(detail({ source: "ask" })),
    [0, "turn.started", { n: 1, message: "연차는 며칠이야?", files: [] }],
    [1, "ask.found", { passages: 3, pages: 1 }],
    [2, "report.ready", { report: "15일입니다 [1].", sources: [source] }],
    [3, "run.status", { status: "done" }],
  );
  expect(state.found).toEqual({ passages: 3, pages: 1 });
  const next = play(state, [9, "turn.started", { n: 2, message: "그럼 신청은?", files: [] }]);
  expect(next.found, "앞의 물음에서 찾은 것이다").toBeNull();
  expect(next.turns).toMatchObject([
    { report: "15일입니다 [1].", sources: [source] },
    { report: "", sources: [] },
  ]);
});

test("위키 정리는 읽는 문서와 쓰는 글, 지금까지 바뀐 것을 보여 준다", () => {
  const page = (id: string, change: string) => ({ id, title: id, kind: "concept", change });
  let state = play(
    initial(detail({ source: "wiki" })),
    [0, "turn.started", { n: 1, message: "문서 1개를 위키로 정리", files: [] }],
    [1, "wiki.reading", { document: "d1", title: "휴가 규정", part: 0, parts: 2 }],
    [
      2,
      "wiki.planned",
      {
        document: "d1",
        pages: [
          { title: "연차", kind: "concept", known: false },
          { title: "반차", kind: "concept", known: true },
        ],
      },
    ],
    [3, "wiki.written", { title: "반차", kind: "concept" }],
  );
  expect(state.building).toMatchObject({ document: "휴가 규정", part: 0, parts: 2, saved: [] });
  expect(state.building?.pages.map((p) => p.done)).toEqual([false, true]);
  state = play(
    state,
    [4, "wiki.saved", { document: "d1", pages: [page("연차", "created"), page("반차", "updated")] }],
    [5, "wiki.reading", { document: "d1", title: "휴가 규정", part: 1, parts: 2 }],
    [6, "wiki.saved", { document: "d1", pages: [page("연차", "updated"), page("반차", "proposed")] }],
  );
  expect(state.building?.pages, "다음 부분에서 쓸 글은 아직 정하지 않았다").toEqual([]);
  expect(state.building?.saved.map((p) => [p.id, p.change])).toEqual([
    ["연차", "created"],
    ["반차", "proposed"],
  ]);
});
