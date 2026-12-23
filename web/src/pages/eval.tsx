import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Check, CircleAlert, Ellipsis, Minus, Pencil, Play, Square, Trash2, X } from "lucide-react";
import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router";
import { api } from "@/lib/api";
import { cn } from "@/lib/cn";
import { ago, dateTime, duration, modelName, money, percent } from "@/lib/format";
import { useTitle } from "@/lib/hooks";
import type { EvalCase, EvalResult, EvalRun, RunOptions } from "@/lib/types";
import { describeCheck, SetEditor } from "@/parts/eval-editor";
import { ModelMenu, OptionFields, useSettings } from "@/parts/options";
import { StepMark } from "@/parts/status";
import { Button, IconButton } from "@/ui/button";
import { Card, Empty, Loading, Page, PageHeader, Problem } from "@/ui/display";
import { Field, Input, Select } from "@/ui/form";
import { Dialog, Menu, MenuItem, useConfirm } from "@/ui/overlay";

export function Component() {
  const { id = "" } = useParams();
  const navigate = useNavigate();
  const queries = useQueryClient();
  const [starting, setStarting] = useState(false);
  const [editing, setEditing] = useState(false);
  const [shown, setShown] = useState<{ run: EvalRun; item: EvalCase } | null>(null);
  const [confirm, ask] = useConfirm();
  const { data, error, refetch } = useQuery({
    queryKey: ["eval", id],
    queryFn: () => api.evalSet(id),
    refetchInterval: (query) => (query.state.data?.runs.some((r) => r.status === "running") ? 2000 : false),
  });
  useTitle(`${data?.set.name ?? "평가"} · 바톤`);
  const refresh = () => queries.invalidateQueries({ queryKey: ["eval"] });
  const save = useMutation({
    mutationFn: (set: Parameters<typeof api.saveEvalSet>[1]) => api.saveEvalSet(id, set),
    onSuccess: () => {
      refresh();
      setEditing(false);
    },
  });
  const removeSet = useMutation({
    mutationFn: () => api.deleteEvalSet(id),
    onSuccess: () => {
      navigate("/evals");
      queries.invalidateQueries({ queryKey: ["eval", "sets"] });
    },
  });
  const cancel = useMutation({ mutationFn: api.cancelEval, onSettled: refresh });
  const removeRun = useMutation({ mutationFn: api.deleteEval, onSettled: refresh });

  if (error)
    return (
      <Page>
        <Problem error={error} retry={refetch} />
      </Page>
    );
  if (!data) return <Loading />;
  const { set, cases, runs } = data;
  return (
    <Page className="max-w-6xl">
      <Link to="/evals" className="mb-3 inline-flex items-center gap-1.5 text-ink-3 text-sm hover:text-ink">
        <ArrowLeft className="size-4" /> 평가
      </Link>
      <PageHeader title={set.name} description={set.description}>
        <Button icon={<Pencil />} onClick={() => setEditing(true)}>
          문제 고치기
        </Button>
        <Button look="primary" icon={<Play />} disabled={!cases.length} onClick={() => setStarting(true)}>
          돌려 보기
        </Button>
        <Menu
          trigger={
            <button
              type="button"
              aria-label="더 보기"
              className="flex size-8.5 items-center justify-center rounded-md text-ink-3 hover:bg-hover hover:text-ink"
            >
              <Ellipsis className="size-4" />
            </button>
          }
        >
          <MenuItem
            danger
            icon={<Trash2 />}
            onSelect={() =>
              ask({
                title: "문제 묶음을 지울까요?",
                body: `‘${set.name}’ 의 문제와 지금까지의 결과를 모두 지웁니다. 되돌릴 수 없습니다.`,
                action: "지우기",
                run: () => removeSet.mutate(),
              })
            }
          >
            묶음 지우기
          </MenuItem>
        </Menu>
      </PageHeader>
      <Card className="overflow-x-auto">
        <table className="w-full border-separate border-spacing-0 text-sm">
          <thead>
            <tr>
              <th className="sticky left-0 z-10 min-w-56 border-line border-b bg-surface px-4 py-3 text-left align-bottom font-medium text-ink-3 text-xs not-last:border-r">
                문제 {cases.length}개
              </th>
              {runs.map((run, i) => (
                <th key={run.id} className="min-w-44 border-line border-b px-4 py-3 text-left align-top font-normal">
                  <RunHead
                    run={run}
                    before={runs[i + 1]}
                    onStop={() => cancel.mutate(run.id)}
                    onRemove={() =>
                      ask({
                        title: "이 결과를 지울까요?",
                        body: "점수와 그때 돌린 작업의 기록을 함께 지웁니다. 되돌릴 수 없습니다.",
                        action: "지우기",
                        run: () => removeRun.mutate(run.id),
                      })
                    }
                  />
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {cases.map((item) => (
              <tr key={item.id} className="[&:last-child>*]:border-b-0">
                <th className="sticky left-0 z-10 max-w-72 border-line border-b bg-surface px-4 py-3 text-left align-top font-normal not-last:border-r">
                  <span className="block font-medium">{item.name}</span>
                  <span className="line-clamp-2 text-ink-3 text-xs">{item.goal}</span>
                </th>
                {runs.map((run) => {
                  const results = run.results.filter((r) => r.case_id === item.id);
                  return (
                    <td key={run.id} className="border-line border-b p-1.5 align-top">
                      {results.length ? (
                        <button
                          type="button"
                          onClick={() => setShown({ run, item })}
                          className="flex w-full items-center gap-2.5 rounded-lg px-2.5 py-2 text-left hover:bg-hover"
                        >
                          <Outcome results={results} />
                        </button>
                      ) : (
                        <span className="block px-2.5 py-2 text-ink-3 text-xs">그때는 없던 문제</span>
                      )}
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
        {!runs.length && (
          <Empty icon={<Play />} title="아직 돌려 보지 않았습니다">
            모델과 방식을 골라 돌리면 결과가 이 표에 한 줄씩 쌓입니다.
          </Empty>
        )}
      </Card>
      {starting && <StartDialog setId={id} cases={cases.length} onClose={() => setStarting(false)} onStarted={refresh} />}
      {editing && (
        <SetEditor
          initial={{ name: set.name, description: set.description, cases }}
          busy={save.isPending}
          onClose={() => setEditing(false)}
          onSave={(next) => save.mutate(next)}
        />
      )}
      {shown && <ResultDialog {...shown} onClose={() => setShown(null)} />}
      {confirm}
    </Page>
  );
}

const finished = (results: EvalResult[]) => results.filter((r) => r.status !== "pending" && r.status !== "running");
const rate = (results: EvalResult[]) => {
  const ended = finished(results);
  return ended.length ? ended.filter((r) => r.status === "passed").length / ended.length : null;
};

/** 한 번 돌린 결과의 요약. 바로 앞의 결과와 견준 차이도 보여 준다. */
function RunHead({
  run,
  before,
  onStop,
  onRemove,
}: {
  run: EvalRun;
  before?: EvalRun;
  onStop: () => void;
  onRemove: () => void;
}) {
  const score = rate(run.results);
  const last = before && rate(before.results);
  const change = score !== null && last !== null && last !== undefined ? Math.round((score - last) * 100) : 0;
  const cost = run.results.reduce((sum, r) => sum + r.cost_usd, 0);
  const running = run.status === "running";
  return (
    <div className="flex items-start gap-2">
      <div className="min-w-0 flex-1">
        <p className="flex items-baseline gap-2">
          <span className="font-bold text-xl">{score === null ? "…" : percent(score)}</span>
          {!running && change !== 0 && (
            <span className={cn("font-medium text-xs", change > 0 ? "text-green" : "text-red")}>
              {change > 0 ? "▲" : "▼"} {Math.abs(change)}
            </span>
          )}
        </p>
        <p className="truncate font-medium text-sm" title={run.label}>
          {run.label || modelName(run.model)}
        </p>
        <p className="tabular text-ink-3 text-xs" title={dateTime(run.created_at)}>
          {running
            ? `${finished(run.results).length}/${run.results.length} 푸는 중`
            : [
                run.label && modelName(run.model),
                run.status === "cancelled" && "멈춤",
                cost > 0 && money(cost),
                ago(run.created_at),
              ]
                .filter(Boolean)
                .join(" · ")}
        </p>
      </div>
      {running ? (
        <IconButton size="sm" label="멈추기" onClick={onStop}>
          <Square />
        </IconButton>
      ) : (
        <IconButton size="sm" label="이 결과 지우기" onClick={onRemove}>
          <Trash2 />
        </IconButton>
      )}
    </div>
  );
}

function Outcome({ results }: { results: EvalResult[] }) {
  const ended = finished(results);
  if (ended.length < results.length)
    return (
      <>
        <StepMark status={results.some((r) => r.status === "running") ? "running" : "pending"} />
        <span className="text-ink-3 text-xs">{ended.length > 0 && `${ended.length}/${results.length}`}</span>
      </>
    );
  const passed = ended.filter((r) => r.status === "passed").length;
  const broken = ended.every((r) => r.status === "error");
  const [Icon, look, label] = broken
    ? ([CircleAlert, "bg-sunken text-ink-3", "풀지 못함"] as const)
    : passed === ended.length
      ? ([Check, "bg-green text-on-ink", "통과"] as const)
      : passed === 0
        ? ([X, "bg-red text-on-ink", "떨어짐"] as const)
        : ([Minus, "bg-amber-fill text-black", `${passed}/${ended.length} 통과`] as const);
  const time = ended.reduce((sum, r) => sum + r.duration_ms, 0) / ended.length;
  return (
    <>
      <span className={cn("flex size-5 shrink-0 items-center justify-center rounded-full [&_svg]:size-3", look)}>
        <Icon strokeWidth={3} />
      </span>
      <span className="font-medium text-sm">{label}</span>
      <span className="tabular ml-auto text-ink-3 text-xs">{duration(time)}</span>
    </>
  );
}

function ResultDialog({ run, item, onClose }: { run: EvalRun; item: EvalCase; onClose: () => void }) {
  const results = run.results.filter((r) => r.case_id === item.id);
  return (
    <Dialog
      open
      onClose={onClose}
      title={item.name}
      description={`${run.label || modelName(run.model)} · ${dateTime(run.created_at)}`}
    >
      <p className="whitespace-pre-wrap rounded-lg bg-sunken px-4 py-3 text-sm">{item.goal}</p>
      <div className="mt-5 space-y-5">
        {results.map((result) => (
          <section key={result.trial}>
            <div className="mb-2 flex items-center justify-between text-sm">
              <h3 className="font-semibold">{results.length > 1 ? `${result.trial}번째` : "결과"}</h3>
              {result.run_id && (
                <Link to={`/runs/${result.run_id}`} className="text-blue hover:underline">
                  어떻게 풀었는지 보기
                </Link>
              )}
            </div>
            <ul className="space-y-2.5 text-sm">
              {result.checks.map(({ check, passed, reason }, i) => (
                <li key={i} className="flex gap-2.5">
                  {passed ? (
                    <Check className="mt-0.5 size-4 shrink-0 text-green" />
                  ) : (
                    <X className="mt-0.5 size-4 shrink-0 text-red" />
                  )}
                  <span className="min-w-0">
                    {check ? describeCheck(check) : "풀지 못했습니다"}
                    {reason && <span className="block text-ink-3 text-xs">{reason}</span>}
                  </span>
                </li>
              ))}
            </ul>
            {!result.checks.length && (
              <p className="text-ink-3 text-sm">
                {result.status === "error" ? "작업이 끝까지 가지 못했습니다." : "아직 풀지 않았습니다."}
              </p>
            )}
          </section>
        ))}
      </div>
    </Dialog>
  );
}

function StartDialog({
  setId,
  cases,
  onClose,
  onStarted,
}: {
  setId: string;
  cases: number;
  onClose: () => void;
  onStarted: () => void;
}) {
  const { data: settings } = useSettings();
  const [chosen, setChosen] = useState<RunOptions | null>(null);
  const [label, setLabel] = useState("");
  const [repeat, setRepeat] = useState("1");
  const options = chosen ?? settings?.options;
  const start = useMutation({
    mutationFn: () => api.startEval(setId, { label: label.trim(), options: options as RunOptions, repeat: Number(repeat) }),
    onSuccess: () => {
      onStarted();
      onClose();
    },
  });
  if (!options || !settings) return null;
  return (
    <Dialog
      open
      onClose={onClose}
      title="돌려 보기"
      description="지켜보는 사람이 없으므로 계획과 명령을 묻지 않고 실행합니다. 되돌리기 어려운 명령만 거절합니다."
      footer={
        <>
          <Button look="ghost" onClick={onClose}>
            그만두기
          </Button>
          <Button look="primary" icon={<Play />} busy={start.isPending} onClick={() => start.mutate()}>
            {cases * Number(repeat)}번 풀게 하기
          </Button>
        </>
      }
    >
      <div className="space-y-4">
        <Field label="메모" hint="무엇을 바꿔 봤는지 적어 두면 나중에 알아보기 쉽습니다">
          <Input placeholder="예: 검토 지시를 짧게" value={label} onChange={(e) => setLabel(e.target.value)} />
        </Field>
        <div className="flex items-center justify-between gap-4 text-sm">
          <span className="font-medium">모델</span>
          <span className="rounded-md border border-line-strong/80">
            <ModelMenu
              value={options.model}
              fallback={settings.default_model}
              onChange={(model) => setChosen({ ...options, model })}
            />
          </span>
        </div>
        <div className="flex items-center justify-between gap-4 text-sm">
          <span>
            <span className="block font-medium">문제마다 몇 번</span>
            <span className="block text-ink-3 text-xs">
              답이 매번 조금씩 달라서, 여러 번 풀게 하면 점수를 더 믿을 수 있습니다
            </span>
          </span>
          <Select
            label="문제마다 몇 번"
            className="w-24 shrink-0"
            value={repeat}
            onChange={setRepeat}
            choices={["1", "3", "5"].map((n) => ({ value: n, label: `${n}번` }))}
          />
        </div>
        <details className="rounded-lg border border-line px-4 py-3">
          <summary className="cursor-pointer font-medium text-sm">다른 선택</summary>
          <div className="mt-3">
            <OptionFields value={options} onChange={setChosen} effort={settings.effort} />
          </div>
        </details>
      </div>
    </Dialog>
  );
}
