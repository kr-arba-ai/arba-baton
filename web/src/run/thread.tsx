import { useMutation } from "@tanstack/react-query";
import {
  ArrowDown,
  BookPlus,
  ChevronDown,
  ChevronRight,
  CircleAlert,
  CircleCheck,
  CirclePause,
  CircleSlash,
  FileText,
  Play,
  RotateCcw,
  Sparkles,
} from "lucide-react";
import { memo, type ReactNode, useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { useNavigate } from "react-router";
import { toast } from "sonner";
import { useShallow } from "zustand/react/shallow";
import { documentUrl } from "@/knowledge/urls";
import { api } from "@/lib/api";
import { cn } from "@/lib/cn";
import { tokens } from "@/lib/format";
import type { Step, StepSpec, Turn } from "@/lib/types";
import { AgentMark, useAgentName } from "@/parts/agent";
import { CopyButton } from "@/parts/code";
import { Inline, Markdown } from "@/parts/markdown";
import { StepMark } from "@/parts/status";
import { doing } from "@/parts/tools";
import { Button, IconButton } from "@/ui/button";
import { Feed } from "./feed";
import { type Draft, LEAD, nodeKey, type RunState } from "./reducer";
import { useRun } from "./store";
import { activity, isActive, isWaiting, RETRYING, results, useShownStep, useView, useWorked } from "./view";

/** 요청과 그 답. 새 글이 이어지면 맨 아래를 따라간다. */
export function Thread() {
  const turns = useRun((s) => s.turns);
  const active = useRun(isActive);
  const box = useRef<HTMLDivElement>(null);
  const content = useRef<HTMLDivElement>(null);
  const following = useRef(active);
  const [away, setAway] = useState(false);

  const toBottom = useCallback((behavior: ScrollBehavior = "auto") => {
    box.current?.scrollTo({ top: box.current.scrollHeight, behavior });
  }, []);
  useLayoutEffect(() => {
    // 끝난 작업을 열면 마지막 요청부터 보여 준다. 맨 아래로 가면 긴 보고서의 끝부터 보게 된다.
    if (following.current) toBottom();
    else content.current?.querySelector("[data-turn]:last-of-type")?.scrollIntoView();
  }, [toBottom]);
  useEffect(() => {
    if (!content.current) return;
    const observer = new ResizeObserver(() => following.current && toBottom());
    observer.observe(content.current);
    return () => observer.disconnect();
  }, [toBottom]);
  useEffect(() => {
    if (active) following.current = true; // 새 요청을 보냈다
  }, [active]);

  const onScroll = () => {
    const el = box.current;
    if (!el) return;
    const left = el.scrollHeight - el.scrollTop - el.clientHeight;
    following.current = left < 40;
    setAway(left > 300);
  };
  return (
    <div className="relative min-h-0 flex-1">
      <div ref={box} onScroll={onScroll} className="h-full overflow-y-auto">
        <div ref={content} className="mx-auto w-full max-w-3xl px-5 py-6">
          {turns.map((turn) => (
            <TurnView key={turn.n} turn={turn} last={turn.n === turns.length} />
          ))}
          <Ending />
        </div>
      </div>
      {away && active && (
        <button
          type="button"
          onClick={() => toBottom("smooth")}
          className="absolute bottom-3 left-1/2 flex h-8 -translate-x-1/2 animate-in items-center gap-1.5 rounded-full border border-line-strong bg-surface px-3 text-sm shadow-pop hover:bg-hover"
        >
          <ArrowDown className="size-3.5" /> 맨 아래로
        </button>
      )}
    </div>
  );
}

const TurnView = memo(({ turn, last }: { turn: Turn; last: boolean }) => {
  const steps = useRun(useShallow((s) => s.steps.filter((x) => x.turn === turn.n)));
  const reviews = useRun(useShallow((s) => s.reviews.filter((r) => r.turn === turn.n)));
  const node = useRun((s) => (last && s.run.status === "running" && s.at.turn === turn.n ? s.at.node : ""));
  const draft = useRun((s) => (last ? s.draft : null));
  const refused = useRun((s) => s.feeds[nodeKey(turn.n, "confirm")]);
  const planned = steps.length > 0;
  // 끝난 요청은 답부터 보이게 과정을 접어 둔다
  const finished = Boolean(turn.report);
  const [opened, setOpened] = useState(false);
  const detailed = !finished || opened;
  return (
    <article data-turn={turn.n} className="scroll-mt-4 pb-8 last-of-type:pb-2">
      <Said files={turn.files}>{turn.message}</Said>
      {refused?.map((e, i) => e.kind === "decision" && e.message && <Said key={i}>{e.message}</Said>)}
      <div className="space-y-4">
        {(node === "" || node === "prepare" || node === "plan") && !turn.report && (
          <Planning turn={turn.n} draft={draft} active={node !== ""} />
        )}
        {planned && node !== "plan" && (
          <Progress turn={turn} steps={steps} open={detailed} onToggle={finished ? () => setOpened(!opened) : undefined} />
        )}
        {reviews.map((r, i) => (
          <div
            key={i}
            hidden={!detailed && (r.accepted || i < reviews.length - 1)}
            className="flex gap-2.5 text-ink-2 text-sm [&[hidden]]:hidden"
          >
            {r.accepted ? (
              <CircleCheck className="mt-0.75 size-4 shrink-0 text-green" />
            ) : (
              <RotateCcw className="mt-0.75 size-4 shrink-0 text-amber" />
            )}
            <p>
              <b className="font-medium text-ink">
                {r.accepted
                  ? "전체 검토를 통과했습니다."
                  : r.added.length
                    ? `검토에서 부족한 점을 찾아 단계 ${r.added.length}개를 더했습니다.`
                    : "검토에서 남은 점을 찾았습니다."}
              </b>{" "}
              <Inline text={r.summary} />
            </p>
          </div>
        ))}
        {node === "review" && <Doing turn={turn.n} node="review" text="전체를 검토하는 중" />}
        <Report turn={turn} steps={steps} writing={node === "report"} />
      </div>
    </article>
  );
});

/** 사용자가 한 말. */
const Said = ({ children, files = [] }: { children: string; files?: string[] }) => (
  <div className="mb-5 flex flex-col items-end gap-1.5">
    <p className="max-w-[88%] whitespace-pre-wrap rounded-xl rounded-br-sm bg-ink/7 px-4 py-2.5">{children}</p>
    {files.map((path) => (
      <FileChip key={path} path={path} />
    ))}
  </div>
);

export function FileChip({ path }: { path: string }) {
  const { openFile } = useView();
  return (
    <button
      type="button"
      onClick={() => openFile(path)}
      className="flex h-8 max-w-full items-center gap-2 rounded-md border border-line-strong/80 bg-surface px-2.5 text-sm hover:bg-hover"
    >
      <FileText className="size-4 shrink-0 text-ink-3" />
      <span className="truncate">{path.split("/").at(-1)}</span>
    </button>
  );
}

/** 총괄이나 검토가 지금 하는 일 한 줄. 쓴 도구가 있으면 펼쳐 볼 수 있다. */
function Doing({ turn, node, text }: { turn: number; node: string; text: string }) {
  const entries = useRun((s) => s.feeds[nodeKey(turn, node)]);
  const typing = useRun((s) => s.typing[LEAD]);
  const last = entries?.at(-1);
  const now = typing?.retrying ? RETRYING : last?.kind === "tool" && last.ok === undefined ? doing(last.name, last.args) : text;
  return (
    <div className="space-y-2">
      <p role="status" className="flex items-center gap-2.5 text-ink-2 text-sm">
        <StepMark status="running" className="size-4" />
        {now}
        {typing && typing.thinking > 0 && <span className="tabular text-ink-3 text-xs">생각 {tokens(typing.thinking)} 토큰</span>}
      </p>
      {entries?.some((e) => e.kind === "tool" || e.kind === "notice") && <Feed entries={entries} live />}
    </div>
  );
}

/** 계획을 세우는 동안. 쓰는 중인 계획이나 답이 만들어지는 대로 보인다. */
function Planning({ turn, draft, active }: { turn: number; draft: Draft | null; active: boolean }) {
  if (!active) return null;
  if (draft?.answer) return <Markdown text={draft.answer} typing />;
  if (!draft?.steps?.length) return <Doing turn={turn} node="plan" text="요청을 살펴보는 중" />;
  return (
    <div className="space-y-3">
      <Doing turn={turn} node="plan" text="계획을 세우는 중" />
      <div className="rounded-xl border border-line-strong border-dashed bg-surface/60 p-4">
        <h3 className="font-semibold">{draft.title}</h3>
        {draft.summary && <p className="mt-1 text-ink-2 text-sm">{draft.summary}</p>}
        <ol className="mt-3 space-y-2">
          {draft.steps.map((step: Partial<StepSpec>, i) => (
            <li key={i} className="flex animate-in items-center gap-2.5 text-sm">
              {step.role ? <AgentMark id={step.role} className="size-6" /> : <span className="size-6 rounded-lg bg-sunken" />}
              <span className="text-ink-2">{step.title}</span>
            </li>
          ))}
        </ol>
      </div>
    </div>
  );
}

/** 계획과 단계들의 진행. 단계를 누르면 오른쪽에서 자세히 볼 수 있다. */
function Progress({ turn, steps, open, onToggle }: { turn: Turn; steps: Step[]; open: boolean; onToggle?: () => void }) {
  const done = steps.filter((s) => s.status === "done").length;
  const all = done === steps.length;
  if (onToggle && !open)
    return (
      <button
        type="button"
        aria-expanded={false}
        onClick={onToggle}
        className="flex w-full items-center gap-2.5 rounded-xl border border-line bg-surface px-4 py-2.5 text-left text-sm shadow-card hover:bg-hover [&>svg]:size-4 [&>svg]:shrink-0"
      >
        {all ? <CircleCheck className="text-green" /> : <CircleAlert className="text-amber" />}
        <span className="min-w-0 flex-1 truncate font-medium">{turn.plan?.title}</span>
        <span className="shrink-0 text-ink-3">{all ? `단계 ${done}개` : `단계 ${steps.length}개 중 ${done}개 끝남`}</span>
        <ChevronRight className="text-ink-3" />
      </button>
    );
  return (
    <section aria-label="진행" className="overflow-hidden rounded-xl border border-line bg-surface shadow-card">
      <header className="px-4 pt-3.5 pb-3">
        <div className="flex items-start gap-3">
          <h3 className="min-w-0 flex-1 font-semibold">{turn.plan?.title}</h3>
          <span className="tabular shrink-0 pt-0.5 text-ink-3 text-xs">
            {done}/{steps.length}
          </span>
          {onToggle && (
            <IconButton label="접기" size="sm" onClick={onToggle} className="-my-1 -mr-1.5">
              <ChevronDown />
            </IconButton>
          )}
        </div>
        {turn.plan?.summary && (
          <p className="mt-0.5 text-ink-2 text-sm">
            <Inline text={turn.plan.summary} />
          </p>
        )}
      </header>
      <div className="h-0.5 bg-line" aria-hidden>
        <div className="h-full bg-green transition-[width] duration-500" style={{ width: `${(done / steps.length) * 100}%` }} />
      </div>
      <ol className="p-1.5">
        {steps.map((step) => (
          <StepLine key={step.id} step={step} />
        ))}
      </ol>
    </section>
  );
}

function StepLine({ step }: { step: Step }) {
  const { selectStep } = useView();
  const shown = useShownStep()?.id === step.id;
  const waiting = useRun((s) => isWaiting(s, step.id));
  const now = useRun((s) => activity(s, step));
  const running = useRun((s) => step.status === "running" && isActive(s));
  const time = useWorked(step);
  const agentName = useAgentName();
  return (
    <li>
      <button
        type="button"
        aria-current={shown}
        onClick={() => selectStep(step.id)}
        className={cn("flex w-full items-center gap-3 rounded-lg px-2.5 py-2 text-left hover:bg-hover", shown && "bg-sunken")}
      >
        <StepMark status={waiting ? "waiting" : step.status} />
        <span className="min-w-0 flex-1">
          <span
            className={cn(
              "block truncate text-sm",
              step.status === "pending" && "text-ink-2",
              (running || waiting) && "font-medium",
            )}
          >
            {step.title}
          </span>
          {(now || step.error) && (
            <span
              className={cn("block truncate text-xs", waiting ? "text-amber" : step.error && !now ? "text-red" : "text-blue")}
            >
              {now || step.error}
            </span>
          )}
        </span>
        <span className="tabular shrink-0 text-ink-3 text-xs">{time}</span>
        <span className="flex shrink-0 items-center gap-1.5 text-ink-3 text-xs">
          <AgentMark id={step.role} className="size-5.5 rounded-[7px]" />
          <span className="hidden sm:inline">{agentName(step.role)}</span>
        </span>
      </button>
    </li>
  );
}

function Report({ turn, steps, writing }: { turn: Turn; steps: Step[]; writing: boolean }) {
  const text = useRun((s) => (writing ? s.typing[LEAD]?.text : ""));
  if (turn.report)
    return (
      <>
        <Made steps={steps} />
        <Markdown text={turn.report} />
        <div className="flex gap-0.5">
          <CopyButton text={turn.report} label="답 복사" />
          <Keep turn={turn} />
        </div>
      </>
    );
  if (!writing) return null;
  return text ? <Markdown text={text} typing /> : <Doing turn={turn.n} node="report" text="결과를 정리하는 중" />;
}

/** 다음에도 쓸 답을 지식에 넣는다. 에이전트가 찾아 쓰고, 위키로도 정리된다. */
function Keep({ turn }: { turn: Turn }) {
  const navigate = useNavigate();
  const title = (turn.message.trim().split("\n")[0] ?? "").slice(0, 80);
  const keep = useMutation({
    mutationFn: () => api.writeDocument(title, turn.report),
    onSuccess: ({ id, created }) =>
      toast.success(created ? "지식에 넣었습니다" : "이미 지식에 있는 답입니다", {
        description: title,
        action: { label: "보기", onClick: () => navigate(documentUrl(id)) },
      }),
  });
  return (
    <IconButton size="sm" label="지식에 넣기" disabled={keep.isPending} onClick={() => keep.mutate()}>
      <BookPlus />
    </IconButton>
  );
}

/** 이번 요청의 결과물. */
function Made({ steps }: { steps: Step[] }) {
  const { showTab } = useView();
  const feeds = useRun(useShallow((s) => steps.map((step) => s.feeds[step.id])));
  const { main, rest } = useMemo(
    () =>
      results(
        steps,
        feeds.flatMap((f) => f ?? []),
      ),
    [steps, feeds],
  );
  if (!main.length) return null;
  return (
    <div className="flex flex-wrap items-center gap-2">
      {main.map((path) => (
        <FileChip key={path} path={path} />
      ))}
      {rest.length > 0 && (
        <Button size="sm" look="ghost" onClick={() => showTab("files")}>
          그 밖의 파일 {rest.length}개
        </Button>
      )}
    </div>
  );
}

/** 멈췄거나 끝내지 못한 것이 있을 때, 무엇을 할 수 있는지. */
function Ending() {
  const run = useRun((s) => s.run);
  const lost = useRun((s) => countLost(s));
  const control = useMutation({ mutationFn: (action: "resume" | "retry") => api.control(run.id, action) });
  const button = (action: "resume" | "retry", label: string, icon: ReactNode, main = false) => (
    <Button
      size="sm"
      look={main ? "primary" : "plain"}
      icon={icon}
      busy={control.isPending && control.variables === action}
      onClick={() => control.mutate(action)}
    >
      {label}
    </Button>
  );
  const resume = button("resume", "이어서 하기", <Play />, true);
  const retry = lost > 0 && button("retry", "못 끝낸 단계만 다시 하기", <RotateCcw />);
  if (run.status === "queued") return <Note icon={<Sparkles />}>먼저 시작한 작업이 끝나면 시작합니다.</Note>;
  if (run.status === "paused")
    return (
      <Note icon={<CirclePause />} actions={resume}>
        멈춰 있습니다. 이어서 하면 멈춘 곳부터 계속합니다.
      </Note>
    );
  if (run.status === "cancelled")
    return (
      <Note icon={<CircleSlash />} actions={resume}>
        취소한 작업입니다.
      </Note>
    );
  if (run.status === "failed")
    return (
      <Note
        icon={<CircleAlert />}
        tone="red"
        actions={
          <>
            {resume}
            {retry}
          </>
        }
      >
        <b className="font-semibold text-red">작업이 멈췄습니다</b>
        <span className="mt-0.5 block whitespace-pre-line text-ink-2">
          <Inline text={run.error} />
        </span>
      </Note>
    );
  if (run.status === "done" && retry)
    return (
      <Note icon={<CircleAlert />} tone="amber" actions={retry}>
        끝내지 못한 단계가 {lost}개 있습니다. 끝낸 단계의 결과는 그대로 두고 다시 할 수 있습니다.
      </Note>
    );
  return null;
}

const countLost = (s: RunState) =>
  s.steps.filter((x) => x.turn === s.run.turn && (x.status === "failed" || x.status === "skipped")).length;

function Note({
  icon,
  children,
  actions,
  tone,
}: {
  icon: ReactNode;
  children: ReactNode;
  actions?: ReactNode;
  tone?: "red" | "amber";
}) {
  return (
    <div
      role="status"
      className={cn(
        "mt-4 flex items-start gap-3 rounded-xl border border-line bg-surface px-4 py-3.5 text-sm [&>svg]:mt-0.5 [&>svg]:size-4.5 [&>svg]:shrink-0 [&>svg]:text-ink-3",
        tone === "red" && "border-red-line [&>svg]:text-red",
        tone === "amber" && "border-amber-line [&>svg]:text-amber",
      )}
    >
      {icon}
      <div className="min-w-0 flex-1">
        <div>{children}</div>
        {actions && <div className="mt-3 flex flex-wrap gap-2">{actions}</div>}
      </div>
    </div>
  );
}
