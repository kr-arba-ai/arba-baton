import { useMutation, useQueryClient } from "@tanstack/react-query";
import { ArrowRight, ChartColumn, FileText, type LucideIcon, MonitorSmartphone, Telescope } from "lucide-react";
import { useRef, useState } from "react";
import { Link, useNavigate } from "react-router";
import { api } from "@/lib/api";
import { useModels, useSaved, useSettings, useTitle } from "@/lib/hooks";
import type { RunOptions } from "@/lib/types";
import { Composer } from "@/parts/composer";
import { providerOf } from "@/parts/model";
import { OptionBar } from "@/parts/options";
import { RunLine } from "@/parts/run-line";
import { usePending, useRecentRuns } from "@/shell/shell";
import { Button } from "@/ui/button";
import { Card } from "@/ui/display";

const EXAMPLES: [LucideIcon, string, string][] = [
  [MonitorSmartphone, "점심 투표 페이지", "팀원들이 점심 메뉴를 고를 수 있는 투표 페이지를 만들고, 사용법을 적은 안내문도 써 줘"],
  [
    Telescope,
    "기술 비교 조사",
    "LangGraph와 다른 에이전트 프레임워크 두 가지를 공식 문서로 비교해서, 언제 무엇을 쓰면 좋은지 표와 함께 정리해 줘",
  ],
  [
    ChartColumn,
    "자료 분석",
    "붙인 CSV를 살펴보고 눈에 띄는 흐름 세 가지를 찾아서, 근거가 되는 계산과 함께 한 장짜리 보고서로 써 줘",
  ],
  [FileText, "문서 다듬기", "붙인 문서를 읽고 처음 보는 사람도 이해할 수 있게 고쳐 쓰고, 무엇을 왜 바꿨는지 따로 알려 줘"],
];

export function Component() {
  useTitle("바톤");
  const [text, setText] = useSaved("draft", "");
  const [chosen, setChosen] = useState<RunOptions | null>(null);
  const input = useRef<HTMLTextAreaElement>(null);
  const navigate = useNavigate();
  const queries = useQueryClient();
  const { data: settings } = useSettings();
  const options = chosen ?? settings?.options;

  const create = useMutation({
    mutationFn: ({ message, files }: { message: string; files: string[] }) =>
      api.createRun(message, options as RunOptions, files),
    onSuccess: ({ id }) => {
      setText("");
      queries.invalidateQueries({ queryKey: ["runs"] });
      navigate(`/runs/${id}`);
    },
  });

  return (
    <div className="h-full overflow-y-auto">
      <div className="mx-auto w-full max-w-3xl px-5 pt-[max(3rem,11dvh)] pb-16">
        <h1 className="mb-7 text-center font-bold text-3xl tracking-tight">무엇을 맡길까요?</h1>
        <ModelNotice options={options} onDemo={() => options && setChosen({ ...options, model: "demo:team", effort: "" })} />
        <Composer
          inputRef={input}
          autoFocus
          rows={3}
          value={text}
          onChange={setText}
          onSubmit={(message, files) => create.mutateAsync({ message, files })}
          busy={create.isPending}
          disabled={!options}
          label="맡길 일"
          placeholder="하고 싶은 일을 적어 주세요. 필요하면 팀이 나눠서 합니다."
        >
          {options && <OptionBar value={options} onChange={setChosen} />}
        </Composer>
        <div className="mt-4 flex flex-wrap justify-center gap-2">
          {EXAMPLES.map(([Icon, label, request]) => (
            <button
              key={label}
              type="button"
              onClick={() => {
                setText(request);
                input.current?.focus();
              }}
              className="flex h-8.5 items-center gap-2 rounded-full border border-line-strong/80 bg-surface px-3.5 text-ink-2 text-sm hover:border-line-strong hover:bg-hover hover:text-ink"
            >
              <Icon className="size-4 text-ink-3" />
              {label}
            </button>
          ))}
        </div>
        <Waiting />
        <Recent />
      </div>
    </div>
  );
}

/** 고른 모델을 지금 쓸 수 없으면 왜 그런지, 무엇을 하면 되는지 먼저 알려 준다. */
function ModelNotice({ options, onDemo }: { options?: RunOptions; onDemo: () => void }) {
  const { data: settings } = useSettings();
  const { data: providers } = useModels();
  const provider = providerOf(options?.model || settings?.default_model || "", providers);
  if (!provider || provider.ready) return null;
  return (
    <div className="mb-3 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-amber-line bg-amber-soft px-4 py-3 text-sm">
      <p>
        <b className="font-semibold">{provider.name}</b>에 연결되지 않았습니다.{" "}
        <span className="text-ink-2">{provider.detail || `${provider.needs} 필요`}</span>
      </p>
      <span className="flex gap-2">
        <Button size="sm" asChild>
          <Link to="/settings">연결 보기</Link>
        </Button>
        <Button size="sm" look="primary" onClick={onDemo}>
          데모로 체험하기
        </Button>
      </span>
    </div>
  );
}

function Waiting() {
  const { data: pending = [] } = usePending();
  if (!pending.length) return null;
  return (
    <section className="mt-12">
      <h2 className="mb-2.5 font-semibold text-sm">답을 기다리는 일</h2>
      <Card className="divide-y divide-line overflow-hidden border-amber-line">
        {pending.slice(0, 4).map((a) => (
          <Link key={a.id} to={`/runs/${a.run_id}`} className="flex items-center gap-3 px-4 py-3 hover:bg-hover">
            <span className="size-2 shrink-0 rounded-full bg-amber-fill" />
            <span className="min-w-0 flex-1">
              <span className="block truncate font-medium text-sm">{a.kind === "plan" ? `계획 확인: ${a.title}` : a.title}</span>
              <span className="block truncate text-ink-3 text-xs">{a.run_title}</span>
            </span>
            <ArrowRight className="size-4 text-ink-3" />
          </Link>
        ))}
      </Card>
    </section>
  );
}

function Recent() {
  const { data: runs = [] } = useRecentRuns();
  if (!runs.length) return null;
  return (
    <section className="mt-10">
      <div className="mb-2.5 flex items-baseline justify-between">
        <h2 className="font-semibold text-sm">최근 작업</h2>
        <Link to="/runs" className="text-ink-3 text-sm hover:text-ink">
          모두 보기
        </Link>
      </div>
      <Card className="divide-y divide-line overflow-hidden">
        {runs.slice(0, 5).map((run) => (
          <RunLine key={run.id} run={run} />
        ))}
      </Card>
    </section>
  );
}
