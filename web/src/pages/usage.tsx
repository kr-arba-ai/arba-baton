import { useQuery } from "@tanstack/react-query";
import { ChartColumn, Table2 } from "lucide-react";
import { type ReactNode, useState } from "react";
import { Link } from "react-router";
import { api } from "@/lib/api";
import { cn } from "@/lib/cn";
import { duration, modelName, money, number, percent, tokens } from "@/lib/format";
import { useSaved, useTitle } from "@/lib/hooks";
import type { UsageReport, UsageRow } from "@/lib/types";
import { AgentMark, useAgentName } from "@/parts/agent";
import { Bars, Columns, type Datum } from "@/parts/charts";
import { IconButton } from "@/ui/button";
import { Card, Empty, Loading, Page, PageHeader, Problem } from "@/ui/display";
import { Segmented } from "@/ui/form";

type Metric = "cost" | "tokens" | "calls";
type Days = "7" | "30" | "90";
type Sums = Omit<UsageRow, "key">;

const METRICS: Record<Metric, { label: string; of: (row: Sums) => number; format: (value: number) => string }> = {
  cost: { label: "환산 비용", of: (r) => r.cost_usd, format: money },
  tokens: { label: "토큰", of: (r) => r.input_tokens + r.output_tokens, format: tokens },
  calls: { label: "호출", of: (r) => r.calls, format: number },
};

const details = (row: Sums): [string, string][] => [
  ["환산 비용", money(row.cost_usd)],
  ["호출", `${number(row.calls)}번`],
  ["읽은 토큰", tokens(row.input_tokens)],
  ["쓴 토큰", tokens(row.output_tokens)],
];

export function Component() {
  useTitle("사용량 · 바톤");
  const [days, setDays] = useSaved<Days>("usage.days", "30");
  const [metric, setMetric] = useSaved<Metric>("usage.metric", "cost");
  const { data, error, refetch, isPlaceholderData } = useQuery({
    queryKey: ["usage", days],
    queryFn: () => api.usage(Number(days)),
    placeholderData: (before) => before,
  });
  return (
    <Page className="max-w-6xl">
      <PageHeader title="사용량" description="모델을 부를 때마다 남긴 기록을 더한 것입니다." />
      <div className="mb-5 flex flex-wrap gap-2">
        <Segmented
          label="기간"
          value={days}
          onChange={setDays}
          choices={[
            { value: "7", label: "7일" },
            { value: "30", label: "30일" },
            { value: "90", label: "90일" },
          ]}
        />
        <Segmented
          label="무엇으로 볼지"
          value={metric}
          onChange={setMetric}
          choices={(Object.keys(METRICS) as Metric[]).map((value) => ({ value, label: METRICS[value].label }))}
        />
      </div>
      {error && <Problem error={error} retry={refetch} />}
      {!data && !error && <Loading />}
      {data &&
        (data.total.calls ? (
          <Report report={data} days={Number(days)} metric={metric} stale={isPlaceholderData} />
        ) : (
          <Card>
            <Empty icon={<ChartColumn />} title="이 기간에는 기록이 없습니다" />
          </Card>
        ))}
    </Page>
  );
}

function Report({ report, days, metric, stale }: { report: UsageReport; days: number; metric: Metric; stale: boolean }) {
  const agentName = useAgentName();
  const { total } = report;
  const { label, of, format } = METRICS[metric];
  const byDay = eachDay(report.by_day, days);
  const datum = (name: string, row: UsageRow): Datum => ({ key: row.key, label: name, value: of(row), details: details(row) });
  const roles = report.by_role.map((row) => datum(agentName(row.key) || "그 밖", row));
  const models = report.by_model.map((row) => datum(modelName(row.key), row));
  return (
    <div className={cn("space-y-4 transition-opacity", stale && "opacity-60")}>
      <dl className="grid grid-cols-2 gap-px overflow-hidden rounded-xl border border-line bg-line shadow-card max-lg:*:last:col-span-2 lg:grid-cols-5">
        <Tile name="환산 비용" value={money(total.cost_usd)} note="구독으로 쓴 것도 API 단가로 셈합니다" />
        <Tile
          name="모델 호출"
          value={number(total.calls)}
          note={`작업 ${number(total.runs)}개${total.errors ? ` · 오류 ${number(total.errors)}번` : ""}`}
        />
        <Tile name="읽은 토큰" value={tokens(total.input_tokens)} note={`캐시에서 ${percent(share(total))}`} />
        <Tile name="쓴 토큰" value={tokens(total.output_tokens)} />
        <Tile
          name="응답 시간(가운데 값)"
          value={total.p50_ms === null ? "기록 없음" : duration(total.p50_ms)}
          note={[
            total.p95_ms !== null && `100번 중 95번은 ${duration(total.p95_ms)} 안`,
            total.p50_first_ms !== null && `첫 글자까지 ${duration(total.p50_first_ms)}`,
          ]
            .filter(Boolean)
            .join(" · ")}
        />
      </dl>
      <Panel title={`날마다 쓴 ${label}`} rows={byDay} name="날짜">
        <Columns label={`날마다 쓴 ${label}`} format={format} data={byDay.map((row) => datum(shortDay(row.key), row))} />
      </Panel>
      <div className="grid gap-4 lg:grid-cols-2">
        <Panel title={`에이전트마다 쓴 ${label}`} rows={report.by_role} name="에이전트" show={(key) => agentName(key) || "그 밖"}>
          <Bars
            label={`에이전트마다 쓴 ${label}`}
            data={roles}
            format={format}
            mark={(key) => <AgentMark id={key} className="size-5.5 rounded-[7px]" />}
          />
        </Panel>
        <Panel title={`모델마다 쓴 ${label}`} rows={report.by_model} name="모델" show={modelName}>
          <Bars label={`모델마다 쓴 ${label}`} data={models} format={format} />
        </Panel>
      </div>
      <Card className="p-5">
        <h2 className="mb-3 font-semibold text-sm">많이 쓴 작업</h2>
        <Rows
          name="작업"
          rows={report.by_run.map((r) => ({ ...r, key: r.id }))}
          show={(key) => (
            <Link to={`/runs/${key}`} className="line-clamp-1 hover:underline">
              {report.by_run.find((r) => r.id === key)?.title}
            </Link>
          )}
        />
      </Card>
    </div>
  );
}

const share = (row: Sums) => (row.input_tokens ? row.cached_tokens / row.input_tokens : 0);

const Tile = ({ name, value, note }: { name: string; value: string; note?: string }) => (
  <div className="bg-surface px-5 py-4">
    <dt className="text-ink-3 text-xs">{name}</dt>
    <dd className="mt-0.5 font-bold text-2xl tracking-tight">{value}</dd>
    {note && <dd className="mt-0.5 text-ink-3 text-xs">{note}</dd>}
  </div>
);

/** 그림 하나. 같은 값을 표로도 볼 수 있다. */
function Panel({
  title,
  rows,
  name,
  show = (key) => key,
  children,
}: {
  title: string;
  rows: UsageRow[];
  name: string;
  show?: (key: string) => ReactNode;
  children: ReactNode;
}) {
  const [table, setTable] = useState(false);
  return (
    <Card className="p-5">
      <div className="mb-4 flex items-center justify-between">
        <h2 className="font-semibold text-sm">{title}</h2>
        <IconButton size="sm" label={table ? "그림으로 보기" : "표로 보기"} aria-pressed={table} onClick={() => setTable(!table)}>
          {table ? <ChartColumn /> : <Table2 />}
        </IconButton>
      </div>
      {table ? <Rows name={name} rows={rows.filter((r) => r.calls > 0)} show={show} /> : children}
    </Card>
  );
}

const Rows = ({ name, rows, show }: { name: string; rows: UsageRow[]; show: (key: string) => ReactNode }) => (
  <div className="max-h-96 overflow-auto">
    <table className="tabular w-full text-sm">
      <thead>
        <tr className="text-ink-3 text-xs [&>th]:border-line [&>th]:border-b [&>th]:pb-2 [&>th]:text-right [&>th]:font-medium">
          <th className="!text-left">{name}</th>
          <th>호출</th>
          <th>읽은 토큰</th>
          <th>캐시</th>
          <th>쓴 토큰</th>
          <th>환산 비용</th>
        </tr>
      </thead>
      <tbody>
        {rows.map((row) => (
          <tr
            key={row.key}
            className="[&>td]:border-line [&>td]:border-b [&>td]:py-2 [&>td]:pl-3 [&>td]:text-right last:[&>td]:border-0"
          >
            <td className="!pl-0 !text-left">{show(row.key)}</td>
            <td>{number(row.calls)}</td>
            <td>{tokens(row.input_tokens)}</td>
            <td>{percent(share(row))}</td>
            <td>{tokens(row.output_tokens)}</td>
            <td className="font-medium">{money(row.cost_usd)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  </div>
);

const NOTHING: Sums = { calls: 0, errors: 0, input_tokens: 0, cached_tokens: 0, output_tokens: 0, cost_usd: 0 };

/** 기록이 없는 날도 0으로 채운다. 빼놓으면 띄엄띄엄 쓴 것이 꾸준히 쓴 것처럼 보인다. */
export function eachDay(rows: UsageRow[], days: number, today = new Date()): UsageRow[] {
  const known = new Map(rows.map((r) => [r.key, r]));
  return Array.from({ length: days }, (_, i) => {
    const day = new Date(today.getFullYear(), today.getMonth(), today.getDate() - (days - 1 - i));
    const key = [day.getFullYear(), day.getMonth() + 1, day.getDate()].map((n) => String(n).padStart(2, "0")).join("-");
    return known.get(key) ?? { key, ...NOTHING };
  });
}

const shortDay = (key: string) => `${Number(key.slice(5, 7))}.${Number(key.slice(8, 10))}`;
