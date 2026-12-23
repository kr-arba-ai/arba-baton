import { Ban, Check, CirclePause, CircleSlash, Hand, Hourglass, X } from "lucide-react";
import type { ReactNode } from "react";
import { cn } from "@/lib/cn";
import type { RunStatus, StepStatus } from "@/lib/types";
import { Badge, type Tone } from "@/ui/display";

export const RUN_STATUS: Record<RunStatus, { label: string; tone: Tone }> = {
  queued: { label: "차례 기다리는 중", tone: "gray" },
  running: { label: "일하는 중", tone: "blue" },
  waiting: { label: "답을 기다림", tone: "amber" },
  paused: { label: "멈춤", tone: "gray" },
  done: { label: "끝남", tone: "green" },
  failed: { label: "실패", tone: "red" },
  cancelled: { label: "취소함", tone: "gray" },
};

export const STEP_STATUS: Record<StepStatus, string> = {
  pending: "기다리는 중",
  running: "일하는 중",
  done: "끝남",
  failed: "실패",
  skipped: "건너뜀",
  cancelled: "멈춤",
};

/** 다른 단계가 돌고 있어도 답할 것이 있으면 그쪽이 먼저다. 사용자가 해야 할 일이기 때문이다. */
export const shownStatus = (status: RunStatus, waitingFor: number): RunStatus =>
  waitingFor > 0 && status === "running" ? "waiting" : status;

const Pulse = () => (
  <span className="relative flex size-2">
    <span className="absolute inset-0 animate-ping rounded-full bg-current opacity-60" />
    <span className="size-2 rounded-full bg-current" />
  </span>
);

export function RunBadge({ status }: { status: RunStatus }) {
  const { label, tone } = RUN_STATUS[status];
  return (
    <Badge tone={tone}>
      {status === "running" && <Pulse />}
      {status === "waiting" && <Hand />}
      {label}
    </Badge>
  );
}

const DOT: Record<RunStatus, string> = {
  queued: "bg-line-strong",
  running: "bg-blue",
  waiting: "bg-amber-fill",
  paused: "bg-line-strong",
  done: "bg-green",
  failed: "bg-red",
  cancelled: "bg-line-strong",
};

export const RunDot = ({ status }: { status: RunStatus }) => (
  <span
    role="img"
    aria-label={RUN_STATUS[status].label}
    className={cn("size-2 shrink-0 rounded-full", DOT[status], status === "running" && "animate-breathe")}
  />
);

const MARKS: Partial<Record<StepStatus | "waiting", [ReactNode, string]>> = {
  done: [<Check key="i" strokeWidth={3} />, "bg-green text-on-ink"],
  failed: [<X key="i" strokeWidth={3} />, "bg-red text-on-ink"],
  skipped: [<CircleSlash key="i" />, "bg-sunken text-ink-3"],
  cancelled: [<Ban key="i" />, "bg-sunken text-ink-3"],
  waiting: [<Hand key="i" />, "bg-amber-fill text-ink"],
};

/** 단계의 상태를 나타내는 동그라미. */
export function StepMark({ status, className }: { status: StepStatus | "waiting"; className?: string }) {
  const base = cn("flex size-5 shrink-0 items-center justify-center rounded-full [&_svg]:size-3", className);
  if (status === "running")
    return (
      <span role="img" aria-label="일하는 중" className={cn(base, "relative")}>
        <svg viewBox="0 0 20 20" aria-hidden="true" className="!size-full animate-spin text-blue [animation-duration:1.4s]">
          <circle cx="10" cy="10" r="8.2" fill="none" stroke="currentColor" strokeOpacity="0.22" strokeWidth="2.6" />
          <path d="M10 1.8a8.2 8.2 0 0 1 8.2 8.2" fill="none" stroke="currentColor" strokeWidth="2.6" strokeLinecap="round" />
        </svg>
      </span>
    );
  const [icon, look] = MARKS[status] ?? [null, "border-2 border-line-strong"];
  return (
    <span role="img" aria-label={status === "waiting" ? "답을 기다림" : STEP_STATUS[status]} className={cn(base, look)}>
      {icon}
    </span>
  );
}

export const RunIcon = ({ status }: { status: RunStatus }) => {
  if (status === "queued") return <Hourglass className="size-4 text-ink-3" />;
  if (status === "paused") return <CirclePause className="size-4 text-ink-3" />;
  const step: Record<"running" | "waiting" | "done" | "failed" | "cancelled", StepStatus | "waiting"> = {
    running: "running",
    waiting: "waiting",
    done: "done",
    failed: "failed",
    cancelled: "cancelled",
  };
  return <StepMark status={step[status]} />;
};
