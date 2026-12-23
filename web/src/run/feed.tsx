import {
  Brain,
  ChevronRight,
  CircleAlert,
  CircleCheck,
  FilePen,
  Info,
  LoaderCircle,
  MessageCircleReply,
  RotateCcw,
  X,
} from "lucide-react";
import { memo, type ReactNode, useState } from "react";
import { cn } from "@/lib/cn";
import { duration, modelName } from "@/lib/format";
import { Code } from "@/parts/code";
import { Inline, Markdown } from "@/parts/markdown";
import { toolLook } from "@/parts/tools";
import type { Entry, Typing } from "./reducer";
import { RETRYING, useView } from "./view";

/** 에이전트가 한 일의 기록. `typing`은 지금 쓰고 있는 글이다. */
export const Feed = memo(({ entries = [], typing, live }: { entries?: Entry[]; typing?: Typing; live?: boolean }) => {
  const attempts = entries.filter((e) => e.kind === "attempt").length;
  return (
    <div className="space-y-1.5">
      {entries.map((entry, i) => (
        <Line key={i} entry={entry} attempts={attempts} live={live} />
      ))}
      {typing?.text ? (
        <Markdown text={typing.text} typing className="py-1 text-sm" />
      ) : (
        typing &&
        live &&
        (typing.retrying || typing.thinking > 0) && (
          <p className="animate-breathe py-1 text-ink-3 text-sm">
            {typing.retrying ? RETRYING : `생각하는 중 · ${typing.thinking} 토큰`}
          </p>
        )
      )}
    </div>
  );
});

const Row = ({ icon, children, className }: { icon: ReactNode; children: ReactNode; className?: string }) => (
  <div className={cn("flex items-start gap-2.5 py-1 text-ink-2 text-sm [&>svg]:mt-1 [&>svg]:size-4 [&>svg]:shrink-0", className)}>
    {icon}
    <div className="min-w-0 flex-1">{children}</div>
  </div>
);

function Line({ entry, attempts, live }: { entry: Entry; attempts: number; live?: boolean }) {
  switch (entry.kind) {
    case "attempt":
      return attempts > 1 ? (
        <div className="flex items-center gap-3 pt-3 pb-1 font-medium text-ink-3 text-xs">
          {entry.attempt === 1 ? "처음" : `${entry.attempt}번째 시도`}
          <span>{modelName(entry.model)}</span>
          <span className="h-px flex-1 bg-line" />
        </div>
      ) : null;
    case "tool":
      return <ToolLine entry={entry} live={live} />;
    case "text":
      return <Markdown text={entry.text} className="py-1 text-sm" />;
    case "check":
      return <CheckLine entry={entry} live={live} />;
    case "notice":
      return (
        <Row
          icon={
            entry.level === "info" ? (
              <Info className="text-ink-3" />
            ) : (
              <CircleAlert className={entry.level === "error" ? "text-red" : "text-amber"} />
            )
          }
        >
          <span className="whitespace-pre-line">{entry.text}</span>
        </Row>
      );
    case "file":
      return null; // 파일을 쓴 도구가 바로 위에 보인다
    case "memory":
      return <Row icon={<Brain className="text-violet" />}>기억했습니다: {entry.text}</Row>;
    case "decision":
      return (
        <Row icon={<MessageCircleReply className="text-ink-3" />}>
          <span className="text-ink-3">{entry.title}</span>
          <br />
          <span className="font-medium text-ink">{decided(entry)}</span>
        </Row>
      );
    case "finish":
      return entry.error ? (
        <Row icon={<X className="text-red" />} className="text-red">
          <span className="whitespace-pre-line">{entry.error}</span>
        </Row>
      ) : null;
  }
}

const ACTIONS: Record<string, string> = { approve: "허락했습니다", edit: "고쳐서 허락했습니다", reject: "거절했습니다" };

/** 사용자가 어떻게 답했는지 한마디로. */
export function decided({ approval, action, message }: Extract<Entry, { kind: "decision" }>): string {
  if (approval === "question") return message || "알아서 정해 달라고 했습니다";
  if (approval === "budget") return action === "approve" ? "더 쓰기로 했습니다" : "여기서 멈추기로 했습니다";
  return message ? `${ACTIONS[action]}: ${message}` : (ACTIONS[action] ?? action);
}

function CheckLine({ entry, live }: { entry: Extract<Entry, { kind: "check" }>; live?: boolean }) {
  if (entry.passed === undefined)
    return live ? <Row icon={<LoaderCircle className="animate-spin text-blue" />}>결과를 확인하는 중</Row> : null;
  if (entry.passed && !entry.problems.length) return <Row icon={<CircleCheck className="text-green" />}>확인을 통과했습니다</Row>;
  return (
    <Row icon={<RotateCcw className="text-amber" />}>
      <span className="font-medium text-amber">
        {entry.passed ? "마쳤지만 남은 점이 있습니다" : "부족한 점이 있어 돌려보냈습니다"}
      </span>
      <ul className="mt-1 list-disc space-y-0.5 pl-4">
        {entry.problems.map((p) => (
          <li key={p}>
            <Inline text={p} />
          </li>
        ))}
      </ul>
    </Row>
  );
}

function ToolLine({ entry, live }: { entry: Extract<Entry, { kind: "tool" }>; live?: boolean }) {
  const [open, setOpen] = useState(false);
  const { openFile } = useView();
  const { icon: Icon, what, target } = toolLook(entry.name);
  const running = entry.ok === undefined && live;
  const about = target(entry.args);
  const writes = entry.name === "write_file" || entry.name === "edit_file";
  return (
    <div className={cn("overflow-hidden rounded-lg border border-line bg-surface", entry.ok === false && "border-red-line")}>
      <button
        type="button"
        aria-expanded={open}
        onClick={() => setOpen(!open)}
        className="flex h-9 w-full items-center gap-2.5 px-3 text-left text-sm hover:bg-hover"
      >
        {running ? (
          <LoaderCircle className="size-4 shrink-0 animate-spin text-blue" />
        ) : (
          <Icon className={cn("size-4 shrink-0 text-ink-3", entry.ok === false && "text-red")} />
        )}
        <span className="shrink-0 font-medium">{what}</span>
        <span className={cn("min-w-0 flex-1 truncate text-ink-2", entry.name === "run_command" && "font-mono text-xs")}>
          {about}
        </span>
        {entry.ms !== undefined && <span className="tabular shrink-0 text-ink-3 text-xs">{duration(entry.ms)}</span>}
        <ChevronRight className={cn("size-3.5 shrink-0 text-ink-3 transition-transform", open && "rotate-90")} />
      </button>
      {open && (
        <div className="space-y-3 border-line border-t bg-sunken px-3 py-3">
          <ToolInput name={entry.name} args={entry.args} />
          {entry.output && (
            <div>
              <p className="mb-1 font-medium text-ink-3 text-xs">{entry.ok === false ? "오류" : "결과"}</p>
              <pre
                className={cn(
                  "max-h-72 overflow-auto whitespace-pre-wrap font-mono text-ink-2 text-xs leading-relaxed",
                  entry.ok === false && "text-red",
                )}
              >
                {entry.output}
              </pre>
            </div>
          )}
          {writes && entry.ok && (
            <button
              type="button"
              onClick={() => openFile(about)}
              className="flex items-center gap-1.5 font-medium text-blue text-sm hover:underline"
            >
              <FilePen className="size-3.5" /> 지금 파일 보기
            </button>
          )}
        </div>
      )}
    </div>
  );
}

/** 도구에 넣은 값. 자주 쓰는 도구는 JSON 대신 읽기 좋은 모양으로 보여 준다. */
function ToolInput({ name, args }: { name: string; args: Record<string, unknown> }) {
  const box = "max-h-72 overflow-auto rounded-md border border-line bg-surface p-3";
  if (name === "run_command")
    return (
      <div className={box}>
        <Code code={String(args.command ?? "")} language="bash" />
      </div>
    );
  if (name === "write_file")
    return (
      <div className={box}>
        <Code code={String(args.content ?? "")} language={String(args.path ?? "")} />
      </div>
    );
  if (name === "edit_file")
    return (
      <div className={cn(box, "whitespace-pre-wrap font-mono text-xs leading-relaxed")}>
        <div className="bg-red-soft text-red">{String(args.old ?? "")}</div>
        <div className="bg-green-soft text-green">{String(args.new ?? "")}</div>
      </div>
    );
  const given = Object.entries(args);
  if (!given.length) return null;
  return (
    <dl className="space-y-1 text-xs">
      {given.map(([key, value]) => (
        <div key={key} className="flex gap-3">
          <dt className="shrink-0 font-mono text-ink-3">{key}</dt>
          <dd className="min-w-0 whitespace-pre-wrap">{typeof value === "string" ? value : JSON.stringify(value)}</dd>
        </div>
      ))}
    </dl>
  );
}
