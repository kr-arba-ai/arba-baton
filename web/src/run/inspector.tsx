import { Activity, Files, History, type LucideIcon, Workflow } from "lucide-react";
import { cn } from "@/lib/cn";
import { FilesTab } from "./files";
import { Graph } from "./graph";
import { PointsTab } from "./points";
import { StepDetail } from "./step";
import { useRun } from "./store";
import { TraceTab } from "./trace";
import { type Tab, useView } from "./view";

const TABS: [Tab, string, LucideIcon][] = [
  ["graph", "그래프", Workflow],
  ["files", "파일", Files],
  ["trace", "추적", Activity],
  ["points", "시점", History],
];

/** 오른쪽 칸: 일이 어떻게 돌아가는지. */
export function Inspector() {
  const { tab, showTab } = useView();
  const planned = useRun((s) => s.steps.length > 0);
  return (
    <section aria-label="진행 상황" className="flex h-full flex-col bg-surface">
      <div role="tablist" className="flex h-11 shrink-0 items-stretch gap-1 border-line border-b px-3">
        {TABS.map(([id, label, Icon]) => (
          <button
            key={id}
            type="button"
            role="tab"
            aria-selected={tab === id}
            onClick={() => showTab(id)}
            className={cn(
              "-mb-px flex items-center gap-2 border-transparent border-b-2 px-2.5 text-ink-3 text-sm hover:text-ink [&_svg]:size-4",
              tab === id && "border-ink font-medium text-ink",
            )}
          >
            <Icon />
            {label}
          </button>
        ))}
      </div>
      <div className="min-h-0 flex-1">
        {tab === "graph" && (
          <div className="flex h-full flex-col">
            <div className={cn("bg-page", planned ? "h-[42%] min-h-52 shrink-0 border-line border-b" : "flex-1")}>
              <Graph />
            </div>
            {planned && <StepDetail />}
          </div>
        )}
        {tab === "files" && <FilesTab />}
        {tab === "trace" && <TraceTab />}
        {tab === "points" && <PointsTab />}
      </div>
    </section>
  );
}
