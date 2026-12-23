import { Link } from "react-router";
import { ago, dateTime, modelName, money } from "@/lib/format";
import type { RunRow } from "@/lib/types";
import { RUN_STATUS, RunIcon, shownStatus } from "./status";

/** 목록에 보이는 작업 한 줄. */
export function RunLine({ run, detailed }: { run: RunRow; detailed?: boolean }) {
  const status = shownStatus(run.status, run.waiting_for);
  return (
    <Link to={`/runs/${run.id}`} className="flex items-center gap-3 px-4 py-3 hover:bg-hover">
      <RunIcon status={status} />
      <span className="min-w-0 flex-1 truncate text-sm">{run.title}</span>
      <span className="tabular hidden shrink-0 text-ink-3 text-xs sm:block">
        {[
          RUN_STATUS[status].label,
          run.steps > 0 && `${run.steps_done}/${run.steps} 단계`,
          detailed && modelName(run.model),
          run.cost_usd > 0 && money(run.cost_usd),
        ]
          .filter(Boolean)
          .join(" · ")}
      </span>
      <time dateTime={run.created_at} title={dateTime(run.created_at)} className="w-16 shrink-0 text-right text-ink-3 text-xs">
        {ago(run.created_at)}
      </time>
    </Link>
  );
}
