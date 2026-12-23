import { useQuery } from "@tanstack/react-query";
import { Activity } from "lucide-react";
import { useState } from "react";
import { api } from "@/lib/api";
import { cn } from "@/lib/cn";
import { clock, dateTime, duration, modelName, money, number, tokens } from "@/lib/format";
import type { CallMessage, CallRow } from "@/lib/types";
import { AgentMark, useAgentName } from "@/parts/agent";
import { CodeBlock } from "@/parts/code";
import { effortLabel } from "@/parts/model";
import { toolLook } from "@/parts/tools";
import { Empty, Loading, Problem } from "@/ui/display";
import { Dialog } from "@/ui/overlay";
import { useRun } from "./store";

/** 무엇을 하려고 불렀는지. 맡은 일을 하는 `work`는 단계의 제목으로 알 수 있어 적지 않는다. */
const NODES: Record<string, string> = {
  plan: "계획",
  verify: "결과 확인",
  review: "전체 검토",
  report: "보고",
  write: "글 쓰기",
  answer: "답하기",
  summarization: "대화 줄이기",
};

/** 모델 호출 하나하나: 언제, 누가, 얼마나 걸려, 얼마를 썼는지. */
export function TraceTab() {
  const runId = useRun((s) => s.run.id);
  const count = useRun((s) => s.run.model_calls);
  const steps = useRun((s) => s.steps);
  const [open, setOpen] = useState<CallRow | null>(null);
  const agentName = useAgentName();
  const {
    data: calls,
    error,
    refetch,
  } = useQuery({
    queryKey: ["calls", runId, count],
    queryFn: () => api.calls(runId),
    placeholderData: (before) => before,
  });
  if (error)
    return (
      <div className="p-4">
        <Problem error={error} retry={refetch} />
      </div>
    );
  if (!calls) return <Loading />;
  if (!calls.length) return <Empty icon={<Activity />} title="아직 모델을 부르지 않았습니다" />;

  const titles = new Map(steps.map((s) => [s.id, s.title]));
  // 호출이 끝난 시각만 기록되므로 시작은 걸린 시간을 빼서 구한다
  const spans = calls.map((c) => ({ call: c, end: Date.parse(c.created_at), start: Date.parse(c.created_at) - c.duration_ms }));
  const first = Math.min(...spans.map((s) => s.start));
  const total = Math.max(1, Math.max(...spans.map((s) => s.end)) - first);
  const sum = (pick: (c: CallRow) => number | null) => calls.reduce((n, c) => n + (pick(c) ?? 0), 0);
  const read = sum((c) => c.input_tokens);
  return (
    <div className="flex h-full flex-col">
      <dl className="tabular grid shrink-0 grid-cols-4 border-line border-b text-sm">
        {[
          ["호출", `${calls.length}번`],
          ["읽은 토큰", tokens(read)],
          ["캐시에서", read ? `${Math.round((sum((c) => c.cached_tokens) / read) * 100)}%` : "0%"],
          ["환산 비용", money(sum((c) => c.cost_usd))],
        ].map(([name, value]) => (
          <div key={name} className="border-line border-r px-4 py-2.5 last:border-0">
            <dt className="text-ink-3 text-xs">{name}</dt>
            <dd className="font-semibold">{value}</dd>
          </div>
        ))}
      </dl>
      <ol className="min-h-0 flex-1 overflow-y-auto p-2">
        {spans.map(({ call, start, end }) => (
          <li key={call.id}>
            <button
              type="button"
              onClick={() => setOpen(call)}
              className="flex w-full items-center gap-3 rounded-lg px-2 py-2 text-left hover:bg-hover"
            >
              <AgentMark id={call.role || "lead"} className="size-6 rounded-lg" />
              <span className="min-w-0 flex-1">
                <span className="flex items-baseline gap-2 text-sm">
                  <span className="shrink-0 font-medium">{agentName(call.role) || "모델"}</span>
                  <span className="truncate text-ink-3 text-xs">
                    {[NODES[call.node], titles.get(call.step_id ?? "")].filter(Boolean).join(" · ")}
                  </span>
                </span>
                <span aria-hidden className="mt-1.5 block h-1.5 rounded-full bg-sunken">
                  <span
                    className={cn(
                      "block h-full min-w-0.5 rounded-full bg-blue",
                      call.status === "error" && "bg-red",
                      call.status === "cancelled" && "bg-line-strong",
                    )}
                    style={{ marginLeft: `${((start - first) / total) * 100}%`, width: `${((end - start) / total) * 100}%` }}
                  />
                </span>
              </span>
              <span className="tabular w-24 shrink-0 text-right text-xs">
                <span className="block font-medium">{duration(call.duration_ms)}</span>
                <span className="block text-ink-3">
                  {tokens(call.input_tokens)} → {tokens(call.output_tokens)}
                </span>
              </span>
            </button>
          </li>
        ))}
      </ol>
      {open && <CallDialog call={open} title={titles.get(open.step_id ?? "")} onClose={() => setOpen(null)} />}
    </div>
  );
}

function CallDialog({ call, title, onClose }: { call: CallRow; title?: string; onClose: () => void }) {
  const agentName = useAgentName();
  const { data, error } = useQuery({
    queryKey: ["call", call.id],
    queryFn: () => api.call(call.id),
    staleTime: Number.POSITIVE_INFINITY,
  });
  const facts: [string, string][] = [
    ["모델", modelName(call.model)],
    ["생각하는 정도", effortLabel(call.effort)],
    ["끝난 때", clock(call.created_at)],
    ["걸린 시간", duration(call.duration_ms)],
    ["첫 글자까지", call.first_token_ms === null ? "기록 없음" : duration(call.first_token_ms)],
    ["읽은 토큰", `${number(call.input_tokens)} (캐시 ${number(call.cached_tokens)})`],
    ["쓴 토큰", `${number(call.output_tokens)}${call.thinking_tokens ? ` (생각 ${number(call.thinking_tokens)})` : ""}`],
    ["환산 비용", call.cost_usd === null ? "단가 모름" : money(call.cost_usd)],
  ];
  return (
    <Dialog
      open
      onClose={onClose}
      wide
      title={`${agentName(call.role) || "모델"} 호출`}
      description={title ?? dateTime(call.created_at)}
    >
      <dl className="tabular mb-5 grid grid-cols-2 gap-x-6 gap-y-2 rounded-lg bg-sunken p-4 text-sm sm:grid-cols-4">
        {facts.map(([name, value]) => (
          <div key={name}>
            <dt className="text-ink-3 text-xs">{name}</dt>
            <dd className="font-medium">{value}</dd>
          </div>
        ))}
      </dl>
      {call.error && <p className="mb-4 whitespace-pre-line rounded-lg bg-red-soft p-3 text-red text-sm">{call.error}</p>}
      {error && <Problem error={error} />}
      {!data && !error && <Loading />}
      {data && (
        <div className="space-y-5">
          <section>
            <h3 className="mb-2 font-semibold text-sm">보낸 것</h3>
            <p className="mb-2 text-ink-3 text-xs">앞 호출 뒤에 새로 붙은 것만 보입니다. 개인정보는 가린 채로 보냈습니다.</p>
            <div className="space-y-2">
              {data.request.map((m, i) => (
                <Message key={i} message={m} />
              ))}
            </div>
          </section>
          {(data.response.text || data.response.tools?.length) && (
            <section>
              <h3 className="mb-2 font-semibold text-sm">받은 것</h3>
              <Message message={{ type: "ai", text: "", ...data.response }} />
            </section>
          )}
        </div>
      )}
    </Dialog>
  );
}

const WHO: Record<string, string> = { system: "시스템 지시", human: "요청", ai: "모델", tool: "도구 결과" };

function Message({ message }: { message: CallMessage }) {
  const [all, setAll] = useState(false);
  const long = message.text.length > 900;
  return (
    <div className="rounded-lg border border-line px-3.5 py-3">
      <p className="mb-1 font-medium text-ink-3 text-xs">
        {WHO[message.type] ?? message.type}
        {message.name && ` · ${toolLook(message.name).what}`}
      </p>
      {message.text && (
        <pre className="whitespace-pre-wrap font-mono text-[12px] leading-relaxed">
          {long && !all ? `${message.text.slice(0, 900)}…` : message.text}
        </pre>
      )}
      {long && (
        <button type="button" onClick={() => setAll(!all)} className="mt-1.5 font-medium text-blue text-xs hover:underline">
          {all ? "접기" : `모두 보기 (${number(message.text.length)}자)`}
        </button>
      )}
      {message.tools?.map((t, i) => (
        <div key={i} className="mt-2">
          <p className="font-medium text-xs">{toolLook(t.name).what}</p>
          <CodeBlock code={JSON.stringify(t.args, null, 2)} language="json" />
        </div>
      ))}
    </div>
  );
}
