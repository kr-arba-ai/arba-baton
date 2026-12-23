import { useMutation, useQueryClient } from "@tanstack/react-query";
import { CircleDollarSign, CircleHelp, ClipboardList, Hand, type LucideIcon } from "lucide-react";
import { type ReactNode, useEffect, useEffectEvent, useState } from "react";
import { toast } from "sonner";
import { ApiError, api } from "@/lib/api";
import { cn } from "@/lib/cn";
import { money } from "@/lib/format";
import type { Approval, ApprovalKind, Decision } from "@/lib/types";
import { Button } from "@/ui/button";
import { Input, Textarea } from "@/ui/form";
import { CodeBlock } from "./code";
import { Inline } from "./markdown";
import { PlanEditor, PlanOutline } from "./plan";
import { toolLook } from "./tools";

export const ICONS: Record<ApprovalKind, LucideIcon> = {
  plan: ClipboardList,
  tool: Hand,
  question: CircleHelp,
  budget: CircleDollarSign,
};

/** 승인 요청에 답한다. 이미 답한 요청이면(다른 탭에서 답했을 때) 조용히 목록만 새로 받는다. */
export function useDecide() {
  const queries = useQueryClient();
  return useMutation({
    mutationFn: ({ id, decision }: { id: string; decision: Decision }) => api.decide(id, decision),
    meta: { quiet: true },
    onError: (error) => {
      if (!(error instanceof ApiError && error.problems?.length)) toast.error(error.message);
    },
    onSettled: () => queries.invalidateQueries({ queryKey: ["approvals"] }),
  });
}

/** 글로만 답했을 때의 뜻. 질문이면 답이고, 나머지는 "그렇게 말고 이렇게" 다. */
export const replyWith = (kind: ApprovalKind, message: string): Decision =>
  kind === "question" ? { action: "answer", message } : { action: "reject", message };

/**
 * 승인 요청 하나. 작업 화면에서는 입력창이 글로 하는 답을 받으므로 단추만 보여 주고, 승인함(`standalone`)에서는
 * 계획의 내용과 이유를 적는 칸까지 함께 보여 준다.
 */
export function ApprovalCard({ approval, standalone, about }: { approval: Approval; standalone?: boolean; about?: ReactNode }) {
  const decide = useDecide();
  const answer = (decision: Decision) => decide.mutate({ id: approval.id, decision });
  const Icon = ICONS[approval.kind];
  const body = { approval, answer, busy: decide.isPending };
  return (
    <section aria-label="답이 필요합니다" className="rounded-xl border border-amber-line bg-surface p-4 shadow-card">
      <header className="mb-3 flex items-start gap-3">
        <span className="flex size-7 shrink-0 items-center justify-center rounded-full bg-amber-soft text-amber">
          <Icon className="size-4" />
        </span>
        <div className="min-w-0 flex-1 pt-0.5">
          <h3 className="whitespace-pre-line font-semibold leading-snug">
            <Inline text={approval.kind === "plan" ? "이 계획대로 시작할까요?" : approval.title} />
          </h3>
          {about && <div className="mt-0.5 text-ink-3 text-xs">{about}</div>}
        </div>
      </header>
      {approval.kind === "plan" && <PlanAnswer {...body} standalone={standalone} problems={problemsOf(decide.error)} />}
      {approval.kind === "tool" && <ToolAnswer {...body} standalone={standalone} />}
      {approval.kind === "question" && <QuestionAnswer {...body} standalone={standalone} />}
      {approval.kind === "budget" && <BudgetAnswer {...body} />}
    </section>
  );
}

const problemsOf = (error: Error | null) => (error instanceof ApiError ? (error.problems ?? []) : []);

interface Body {
  approval: Approval;
  answer: (decision: Decision) => void;
  busy: boolean;
  standalone?: boolean;
}

/** Ctrl+Enter로 허락한다. 입력창에 쓰던 글이 있으면 그 글을 보내는 것이 먼저다. */
function Shortcut({ onPress }: { onPress: () => void }) {
  const press = useEffectEvent(onPress);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "Enter" || !(e.ctrlKey || e.metaKey) || e.defaultPrevented) return;
      if (document.querySelector("[role=dialog]")) return;
      if (e.target instanceof HTMLTextAreaElement && e.target.value.trim()) return;
      e.preventDefault();
      press();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);
  return (
    <kbd aria-hidden className="hidden font-mono text-2xs opacity-55 sm:inline">
      Ctrl ↵
    </kbd>
  );
}

/** 거절할 때 이유를 적는 칸. 비워 두고 거절해도 된다. */
function Refuse({
  label,
  placeholder,
  busy,
  onRefuse,
}: {
  label: string;
  placeholder: string;
  busy: boolean;
  onRefuse: (message: string) => void;
}) {
  const [open, setOpen] = useState(false);
  const [text, setText] = useState("");
  if (!open)
    return (
      <Button look="ghost" onClick={() => setOpen(true)}>
        {label}
      </Button>
    );
  return (
    <div className="mt-2 flex w-full items-start gap-2">
      <Textarea
        autoFocus
        aria-label={label}
        placeholder={placeholder}
        value={text}
        onChange={(e) => setText(e.target.value)}
        className="min-h-9"
      />
      <Button busy={busy} onClick={() => onRefuse(text.trim())}>
        보내기
      </Button>
    </div>
  );
}

function PlanAnswer({ approval, answer, busy, standalone, problems }: Body & { problems: string[] }) {
  const [editing, setEditing] = useState(false);
  const { summary, steps = [] } = approval.detail;
  return (
    <>
      {standalone && (
        <div className="mb-4 space-y-3">
          <p className="font-medium text-sm">{approval.title}</p>
          {summary && (
            <p className="text-ink-2 text-sm">
              <Inline text={summary} />
            </p>
          )}
          <PlanOutline steps={steps} />
        </div>
      )}
      <div className="flex flex-wrap items-center gap-2">
        <Button look="primary" busy={busy && !editing} onClick={() => answer({ action: "approve" })}>
          시작하기 {!standalone && <Shortcut onPress={() => answer({ action: "approve" })} />}
        </Button>
        <Button onClick={() => setEditing(true)}>직접 고치기</Button>
        {standalone && (
          <Refuse
            label="다시 세워 달라고 하기"
            placeholder="어떻게 바꾸면 좋을지 적어 주세요"
            busy={busy}
            onRefuse={(message) => answer({ action: "reject", message })}
          />
        )}
      </div>
      {editing && (
        <PlanEditor
          open
          steps={steps}
          busy={busy}
          problems={problems}
          onClose={() => setEditing(false)}
          onSave={(edited) => answer({ action: "edit", steps: edited })}
        />
      )}
    </>
  );
}

function ToolAnswer({ approval, answer, busy, standalone }: Body) {
  const { tool = "", args = {}, grant } = approval.detail;
  const isCommand = tool === "run_command";
  const original = isCommand ? String(args.command ?? "") : JSON.stringify(args, null, 2);
  const [draft, setDraft] = useState<string | null>(null);
  const [error, setError] = useState("");
  const run = () => {
    if (draft === null || draft === original) return answer({ action: "approve" });
    try {
      answer({ action: "edit", args: isCommand ? { ...args, command: draft } : JSON.parse(draft) });
    } catch {
      setError("JSON 형식이 아닙니다");
    }
  };
  return (
    <>
      {!isCommand && <p className="mb-1.5 font-medium text-ink-2 text-sm">{toolLook(tool).what}</p>}
      {draft === null ? (
        <div className="relative [&>div]:mt-0">
          <CodeBlock wrap code={original} language={isCommand ? "bash" : "json"} />
        </div>
      ) : (
        <Textarea
          autoFocus
          aria-label={isCommand ? "실행할 명령" : "도구에 넣을 값"}
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          className="mb-3 font-mono text-[12.5px]"
        />
      )}
      {error && <p className="mb-2 text-red text-sm">{error}</p>}
      <div className="flex flex-wrap items-center gap-2">
        <Button look="primary" busy={busy} onClick={run}>
          {draft === null || draft === original ? "허락" : "고친 대로 실행"}{" "}
          {!standalone && draft === null && <Shortcut onPress={run} />}
        </Button>
        {grant && draft === null && (
          <Button onClick={() => answer({ action: "approve", always: true })} disabled={busy}>
            이 작업에서 계속 허락{isCommand && <code className="font-mono text-ink-3 text-xs">{grant.split(":")[1]}</code>}
          </Button>
        )}
        {draft === null && (
          <Button look="ghost" onClick={() => setDraft(original)}>
            고치기
          </Button>
        )}
        {standalone ? (
          <Refuse
            label="거절"
            placeholder="왜 안 되는지, 대신 어떻게 할지 적어 주면 그대로 따릅니다"
            busy={busy}
            onRefuse={(message) => answer({ action: "reject", message })}
          />
        ) : (
          <Button look="ghost" onClick={() => answer({ action: "reject" })} disabled={busy}>
            거절
          </Button>
        )}
      </div>
    </>
  );
}

function QuestionAnswer({ approval, answer, busy, standalone }: Body) {
  const [text, setText] = useState("");
  const choices = approval.detail.choices ?? [];
  return (
    <>
      <div className="flex flex-wrap gap-2">
        {choices.map((choice) => (
          <Button
            key={choice}
            disabled={busy}
            onClick={() => answer({ action: "answer", message: choice })}
            className="h-auto min-h-9 whitespace-normal py-1.5 text-left"
          >
            {choice}
          </Button>
        ))}
        {!standalone && (
          <Button look="ghost" disabled={busy} onClick={() => answer({ action: "answer", message: "" })}>
            알아서 정해 줘
          </Button>
        )}
      </div>
      {standalone && (
        <form
          className={cn("flex items-start gap-2", choices.length > 0 && "mt-3")}
          onSubmit={(e) => {
            e.preventDefault();
            answer({ action: "answer", message: text.trim() });
          }}
        >
          <Input
            aria-label="답"
            placeholder={choices.length ? "직접 적기" : "답 적기"}
            value={text}
            onChange={(e) => setText(e.target.value)}
          />
          <Button type="submit" look="primary" busy={busy}>
            {text.trim() ? "답하기" : "알아서 정해 줘"}
          </Button>
        </form>
      )}
    </>
  );
}

function BudgetAnswer({ approval, answer, busy }: Body) {
  const { limit = 0, spent = 0 } = approval.detail;
  const [next, setNext] = useState(String(Math.max(1, Math.ceil(limit * 2))));
  const amount = Number(next);
  const enough = amount > spent;
  return (
    <>
      <p className="mb-3 text-ink-2 text-sm">지금까지 {money(spent)}를 썼습니다. 새 한도를 정하면 멈춘 곳부터 이어서 합니다.</p>
      <div className="flex flex-wrap items-center gap-2">
        <div className="relative w-28">
          <span className="absolute top-1/2 left-3 -translate-y-1/2 text-ink-3 text-sm">$</span>
          <Input
            type="number"
            min={0}
            step="0.5"
            aria-label="새 한도(달러)"
            className="pl-6"
            value={next}
            onChange={(e) => setNext(e.target.value)}
          />
        </div>
        <Button look="primary" busy={busy} disabled={!enough} onClick={() => answer({ action: "approve", limit: amount })}>
          {enough ? `$${amount}까지 쓰기` : "쓴 돈보다 커야 합니다"}
        </Button>
        <Button look="ghost" disabled={busy} onClick={() => answer({ action: "reject" })}>
          여기서 멈추기
        </Button>
      </div>
    </>
  );
}
