import type { ReactNode } from "react";
import { cn } from "@/lib/cn";
import { Tip } from "@/ui/overlay";

/** 눈금으로 쓰기 좋은, 가장 큰 값보다 작지 않은 수. */
export function roundUp(value: number): number {
  if (value <= 0) return 1;
  const base = 10 ** Math.floor(Math.log10(value));
  return (([1, 2, 2.5, 5, 10].find((n) => n * base >= value * 0.999) ?? 10) as number) * base;
}

export interface Datum {
  key: string;
  label: string;
  value: number;
  /** 가리켰을 때 보이는 자세한 값들. 이름과 값 */
  details: [string, string][];
}

const Details = ({ datum }: { datum: Datum }) => (
  <dl className="grid grid-cols-[auto_auto] gap-x-4 gap-y-0.5 py-0.5">
    <dt className="col-span-2 mb-0.5 opacity-70">{datum.label}</dt>
    {datum.details.map(([name, value]) => (
      <div key={name} className="contents">
        <dd className="tabular font-semibold">{value}</dd>
        <dt className="opacity-70">{name}</dt>
      </div>
    ))}
  </dl>
);

/** 날짜처럼 차례가 있는 값. 막대 하나하나가 가리킬 수 있는 자리다. */
export function Columns({ data, format, label }: { data: Datum[]; format: (value: number) => string; label: string }) {
  const top = roundUp(Math.max(...data.map((d) => d.value)));
  const every = Math.max(1, Math.ceil(data.length / 8)); // 날짜는 여덟 개쯤만 적는다
  return (
    <figure aria-label={label} className="flex gap-3">
      <div aria-hidden className="tabular flex h-44 flex-col justify-between text-right text-ink-3 text-xs leading-none">
        {[top, top / 2, 0].map((tick) => (
          <span key={tick} className="-translate-y-1/2 last:translate-y-1/2">
            {format(tick)}
          </span>
        ))}
      </div>
      <div className="min-w-0 flex-1">
        <div className="relative h-44">
          {[0, 50, 100].map((y) => (
            <div key={y} aria-hidden className="absolute inset-x-0 h-px bg-line" style={{ top: `${y}%` }} />
          ))}
          <ol className="absolute inset-0 flex">
            {data.map((d) => (
              <li key={d.key} className="h-full min-w-0 flex-1">
                <Tip side="top" text={<Details datum={d} />}>
                  <button
                    type="button"
                    aria-label={`${d.label} ${format(d.value)}`}
                    className="group flex size-full cursor-default items-end justify-center px-px outline-none"
                  >
                    <span
                      className="block w-full max-w-6 rounded-t-[4px] bg-chart transition-opacity group-hover:opacity-75 group-focus-visible:opacity-75"
                      style={{ height: d.value > 0 ? `max(2px, ${(d.value / top) * 100}%)` : 0 }}
                    />
                  </button>
                </Tip>
              </li>
            ))}
          </ol>
        </div>
        <div aria-hidden className="mt-2 flex text-ink-3 text-xs">
          {data.map((d, i) => (
            <span key={d.key} className="flex min-w-0 flex-1 justify-center whitespace-nowrap">
              {(data.length - 1 - i) % every === 0 && <span>{d.label}</span>}
            </span>
          ))}
        </div>
      </div>
    </figure>
  );
}

/** 이름마다 하나인 값을 큰 것부터. 무엇이 얼마나 큰지가 중요하므로 색은 하나만 쓴다. */
export function Bars({
  data,
  format,
  label,
  mark,
}: {
  data: Datum[];
  format: (value: number) => string;
  label: string;
  mark?: (key: string) => ReactNode;
}) {
  const sorted = [...data].sort((a, b) => b.value - a.value);
  const top = Math.max(...data.map((d) => d.value), Number.EPSILON);
  return (
    <ul aria-label={label} className="space-y-1">
      {sorted.map((d) => (
        <li key={d.key}>
          <Tip side="top" text={<Details datum={d} />}>
            <button
              type="button"
              className="group grid w-full cursor-default grid-cols-[minmax(6rem,9rem)_1fr] items-center gap-3 rounded-md py-1.5 text-left text-sm outline-none focus-visible:bg-hover"
            >
              <span className="flex min-w-0 items-center gap-2">
                {mark?.(d.key)}
                <span className="truncate">{d.label}</span>
              </span>
              <span className="flex min-w-0 items-center gap-2">
                <span
                  className={cn("block h-4 shrink-0 rounded-r-[4px] bg-chart transition-opacity group-hover:opacity-75")}
                  style={{ width: d.value > 0 ? `max(2px, ${(d.value / top) * 78}%)` : 0 }}
                />
                <span className="tabular whitespace-nowrap font-medium text-xs">{format(d.value)}</span>
              </span>
            </button>
          </Tip>
        </li>
      ))}
    </ul>
  );
}
