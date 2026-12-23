import { CornerDownRight } from "lucide-react";
import { type ReactNode, useEffect, useRef, useState } from "react";
import { cn } from "@/lib/cn";
import { modelName } from "@/lib/format";
import type { Step } from "@/lib/types";
import { AgentMark, useAgentName } from "@/parts/agent";
import { Inline, Markdown } from "@/parts/markdown";
import { STEP_STATUS, StepMark } from "@/parts/status";
import { Segmented } from "@/ui/form";
import { Feed } from "./feed";
import { useRun } from "./store";
import { FileChip } from "./thread";
import { activity, isActive, isWaiting, useShownStep, useView, useWorked } from "./view";

type Part = "work" | "ask" | "result";

/** 고른 단계의 진행, 지시, 결과. */
export function StepDetail() {
  const step = useShownStep();
  if (!step) return null;
  return <Detail key={step.id} step={step} />;
}

function Detail({ step }: { step: Step }) {
  const { step: chosen, selectStep } = useView();
  const agentName = useAgentName();
  const waiting = useRun((s) => isWaiting(s, step.id));
  const now = useRun((s) => activity(s, step));
  const active = useRun(isActive);
  const running = step.status === "running" && active;
  const time = useWorked(step);
  const [picked, setPicked] = useState<Part | null>(null);
  // 고르지 않았으면 때에 맞는 것을 보여 준다: 시작 전에는 지시, 하는 동안에는 진행, 끝나면 결과
  const part = picked ?? (step.status === "pending" ? "ask" : step.status === "done" && step.output ? "result" : "work");
  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <header className="flex items-center gap-3 px-4 pt-3.5 pb-2.5">
        <AgentMark id={step.role} className="size-8 rounded-[10px]" />
        <div className="min-w-0 flex-1">
          <h2 className="truncate font-semibold text-sm">{step.title}</h2>
          <p className="tabular flex items-center gap-1.5 truncate text-ink-3 text-xs">
            <StepMark status={waiting ? "waiting" : step.status} className="size-3.5 [&_svg]:size-2.5" />
            {[agentName(step.role), now || STEP_STATUS[step.status], time, step.model && modelName(step.model)]
              .filter(Boolean)
              .join(" · ")}
          </p>
        </div>
        {chosen && active && (
          <button type="button" onClick={() => selectStep(null)} className="shrink-0 text-blue text-xs hover:underline">
            지금 하는 일 따라가기
          </button>
        )}
        <Segmented
          label="볼 것"
          value={part}
          onChange={setPicked}
          choices={[
            { value: "work", label: "진행" },
            { value: "ask", label: "지시" },
            { value: "result", label: "결과", disabled: !step.output },
          ]}
        />
      </header>
      {part === "work" && <Work step={step} live={running} />}
      {part === "ask" && <Ask step={step} />}
      {part === "result" && <Result step={step} />}
    </div>
  );
}

const Scroll = ({ children }: { children: ReactNode }) => (
  <div className="min-h-0 flex-1 overflow-y-auto px-4 pt-1 pb-5">{children}</div>
);

function Work({ step, live }: { step: Step; live: boolean }) {
  const entries = useRun((s) => s.feeds[step.id]);
  const typing = useRun((s) => s.typing[step.id]);
  const box = useRef<HTMLDivElement>(null);
  const content = useRef<HTMLDivElement>(null);
  const following = useRef(true);
  useEffect(() => {
    if (!content.current || !live) return;
    const observer = new ResizeObserver(() => {
      if (following.current && box.current) box.current.scrollTop = box.current.scrollHeight;
    });
    observer.observe(content.current);
    return () => observer.disconnect();
  }, [live]);
  return (
    <div
      ref={box}
      onScroll={(e) => {
        const el = e.currentTarget;
        following.current = el.scrollHeight - el.scrollTop - el.clientHeight < 40;
      }}
      className="min-h-0 flex-1 overflow-y-auto px-4 pt-1 pb-5"
    >
      <div ref={content}>
        {entries?.length || typing ? (
          <Feed entries={entries} typing={typing} live={live} />
        ) : (
          <p className="py-6 text-center text-ink-3 text-sm">
            {step.status === "pending" ? "앞 단계가 끝나면 시작합니다" : "남은 기록이 없습니다"}
          </p>
        )}
      </div>
    </div>
  );
}

function Ask({ step }: { step: Step }) {
  const steps = useRun((s) => s.steps);
  const { selectStep } = useView();
  const before = steps.filter((s) => step.after.includes(s.id));
  return (
    <Scroll>
      <Markdown text={step.instruction} className="text-sm" />
      <dl className="mt-5 space-y-4 text-sm">
        {step.done_when && (
          <Item name="다 됐다고 볼 기준">
            <Inline text={step.done_when} />
          </Item>
        )}
        {step.outputs.length > 0 && (
          <Item name="만들 파일">
            <span className="flex flex-wrap gap-2 pt-1">
              {step.outputs.map((path) => (
                <code key={path} className="rounded-md border border-line bg-sunken px-2 py-0.5 font-mono text-xs">
                  {path}
                </code>
              ))}
            </span>
          </Item>
        )}
        {before.length > 0 && (
          <Item name="먼저 끝나야 하는 단계">
            {before.map((s) => (
              <button
                key={s.id}
                type="button"
                onClick={() => selectStep(s.id)}
                className="flex items-center gap-1.5 text-left hover:underline"
              >
                <CornerDownRight className="size-3.5 text-ink-3" /> {s.title}
              </button>
            ))}
          </Item>
        )}
      </dl>
    </Scroll>
  );
}

const Item = ({ name, children }: { name: string; children: ReactNode }) => (
  <div>
    <dt className="font-medium text-ink-3 text-xs">{name}</dt>
    <dd className="mt-0.5">{children}</dd>
  </div>
);

function Result({ step }: { step: Step }) {
  return (
    <Scroll>
      {step.problems.length > 0 && (
        <div className={cn("mb-4 rounded-lg border border-amber-line bg-amber-soft px-4 py-3 text-sm")}>
          <p className="font-medium text-amber">확인에서 남은 점</p>
          <ul className="mt-1 list-disc pl-4 text-ink-2">
            {step.problems.map((p) => (
              <li key={p}>
                <Inline text={p} />
              </li>
            ))}
          </ul>
        </div>
      )}
      <Markdown text={step.output} className="text-sm" />
      {step.outputs.length > 0 && (
        <div className="mt-5 flex flex-wrap gap-2">
          {step.outputs.map((path) => (
            <FileChip key={path} path={path} />
          ))}
        </div>
      )}
    </Scroll>
  );
}
