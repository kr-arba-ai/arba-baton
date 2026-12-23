import { expect, test } from "vitest";
import { initial } from "./reducer";
import { approval, at, detail, play, spec, step } from "./samples";
import { activity, results, touched, worked } from "./view";

const file = (path: string, action = "created") => ({ kind: "file" as const, path, size: 1, action, at: at(1) });

test("지운 파일은 나온 파일이 아니다", () => {
  expect(touched([file("a.py"), file("b.md"), file("a.py", "deleted"), file("b.md", "changed")])).toEqual(["b.md"]);
});

test("계획에 적힌 결과물을, 마지막 단계의 것부터 앞에 놓는다", () => {
  const steps = [
    step("data", { outputs: ["data.json"] }),
    step("page", { after: ["data"], outputs: ["index.html"] }),
    step("extra", { status: "failed", outputs: ["못 만듦.md"] }),
  ];
  const made = [file("data.json"), file("index.html"), file("scratch.py")];
  expect(results(steps, made)).toEqual({ main: ["index.html", "data.json"], rest: ["scratch.py"] });
  expect(results([step("a")], made).main, "적힌 것이 없으면 만든 것을 모두").toHaveLength(3);
});

test("단계가 일한 시간에서 답을 기다린 시간은 뺀다", () => {
  const now = Date.parse(at(100));
  const asked = approval("p", { step_id: "a", created_at: at(4), decided_at: at(9), status: "decided" });
  expect(worked(step("a"), [asked, approval("other", { step_id: "b", created_at: at(1) })], now)).toBe(5000);
  expect(worked(step("a", { finished_at: null }), [asked], now)).toBe(95_000);
  expect(worked(step("a", { finished_at: null }), [asked, approval("q", { step_id: "a", created_at: at(20) })], now)).toBe(
    15_000,
  );
  expect(worked(step("a", { status: "pending", started_at: null }), [], now)).toBeNull();
});

test("지금 하는 일을 한마디로 말한다", () => {
  const plan = { turn: 1, title: "", summary: "", steps: [spec("a")] };
  let state = play(
    initial(detail()),
    [0, "run.status", { status: "running" }],
    [0, "turn.started", { n: 1, message: "", files: [] }],
    [1, "plan.ready", plan],
    [2, "step.started", { attempt: 1, model: "" }, "a"],
  );
  const now = () => activity(state, state.steps[0] as (typeof state.steps)[0]);
  expect(now()).toBe("생각하는 중");
  state = play(state, [3, "tool.started", { id: "t", name: "read_file", args: { path: "docs/a.md" } }, "a"]);
  expect(now()).toContain("a.md");
  state = play(state, [4, "approval.opened", { id: "p", kind: "tool", title: "", detail: {} }, "a"]);
  expect(now()).toBe("답을 기다리는 중");
  state = play(
    state,
    [5, "approval.decided", { id: "p", kind: "tool", action: "approve" }, "a"],
    [6, "tool.finished", { id: "t", ok: true }, "a"],
  );
  state = play(state, [7, "check.started", { attempt: 1 }, "a"]);
  expect(now()).toBe("결과를 확인하는 중");
  state = play(state, [8, "run.status", { status: "paused" }]);
  expect(now()).toBe("멈춰 있음");
});
