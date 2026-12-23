import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Ban, Download, Ellipsis, FolderOpen, GitFork, PanelRight, Pause, Pencil, Trash2 } from "lucide-react";
import { type KeyboardEvent, useState } from "react";
import { Link, useNavigate } from "react-router";
import { api } from "@/lib/api";
import { between, duration, modelName, money, tokens } from "@/lib/format";
import { useNow } from "@/lib/hooks";
import { effortLabel } from "@/parts/options";
import { RunBadge, shownStatus } from "@/parts/status";
import { Button, IconButton } from "@/ui/button";
import { Menu, MenuItem, MenuLine, Tip, useConfirm } from "@/ui/overlay";
import { usePatchRun, useRun } from "./store";

export function RunHeader({ panelOpen, onTogglePanel }: { panelOpen: boolean; onTogglePanel?: () => void }) {
  const run = useRun((s) => s.run);
  const waitingFor = useRun((s) => s.approvals.filter((a) => a.status === "pending").length);
  const patch = usePatchRun();
  const navigate = useNavigate();
  const queries = useQueryClient();
  const [confirm, ask] = useConfirm();
  const [title, setTitle] = useState<string | null>(null);
  const control = useMutation({ mutationFn: (action: "pause" | "cancel") => api.control(run.id, action) });
  const rename = useMutation({
    mutationFn: (next: string) => api.renameRun(run.id, next),
    onSuccess: (_, next) => {
      patch({ title: next });
      queries.invalidateQueries({ queryKey: ["runs"] });
    },
  });
  const remove = useMutation({
    mutationFn: () => api.deleteRun(run.id),
    onSuccess: () => {
      queries.invalidateQueries({ queryKey: ["runs"] });
      navigate("/");
    },
  });
  const active = run.status === "running" || run.status === "queued";
  const stoppable = active || run.status === "waiting" || run.status === "paused";
  const save = () => {
    if (title?.trim() && title.trim() !== run.title) rename.mutate(title.trim());
    setTitle(null);
  };

  return (
    <header className="flex h-14 shrink-0 items-center gap-3 border-line border-b bg-surface px-4">
      {title === null ? (
        <h1 className="min-w-0 truncate font-semibold" title={run.title}>
          {run.title}
        </h1>
      ) : (
        <input
          autoFocus
          aria-label="작업 이름"
          value={title}
          onChange={(e) => setTitle(e.target.value)}
          onBlur={save}
          onKeyDown={(e: KeyboardEvent) => {
            if (e.nativeEvent.isComposing) return;
            if (e.key === "Enter") save();
            if (e.key === "Escape") setTitle(null);
          }}
          className="min-w-0 flex-1 rounded-md border border-blue bg-transparent px-2 py-1 font-semibold outline-none"
        />
      )}
      <RunBadge status={shownStatus(run.status, waitingFor)} />
      {run.parent_id && (
        <Tip text="다른 작업의 지난 시점에서 갈라 낸 작업입니다">
          <Link to={`/runs/${run.parent_id}`} className="flex shrink-0 items-center gap-1 text-ink-3 text-xs hover:text-ink">
            <GitFork className="size-3.5" /> 원래 작업
          </Link>
        </Tip>
      )}
      <span className="flex-1" />
      <Meter />
      {active && (
        <Tip text="하던 모델 호출이나 도구까지만 마치고 멈춥니다. 나중에 그 자리부터 이어집니다">
          <Button size="sm" icon={<Pause />} busy={control.isPending} onClick={() => control.mutate("pause")}>
            멈추기
          </Button>
        </Tip>
      )}
      <Menu
        trigger={
          <button
            type="button"
            aria-label="더 보기"
            className="flex size-8.5 shrink-0 items-center justify-center rounded-md text-ink-3 hover:bg-hover hover:text-ink data-[state=open]:bg-hover"
          >
            <Ellipsis className="size-4" />
          </button>
        }
      >
        <MenuItem icon={<Pencil />} onSelect={() => setTimeout(() => setTitle(run.title))}>
          이름 바꾸기
        </MenuItem>
        <MenuItem icon={<FolderOpen />} onSelect={() => api.openFolder(run.id)}>
          작업 폴더 열기
        </MenuItem>
        <MenuItem icon={<Download />} onSelect={() => window.open(`/api/runs/${run.id}/archive`, "_self")}>
          파일 모두 내려받기
        </MenuItem>
        <MenuLine />
        {stoppable && (
          <MenuItem icon={<Ban />} onSelect={() => control.mutate("cancel")}>
            취소
          </MenuItem>
        )}
        <MenuItem
          danger
          icon={<Trash2 />}
          disabled={active}
          onSelect={() =>
            ask({
              title: "이 작업을 지울까요?",
              body: `‘${run.title}’ 의 대화와 기록, 작업 폴더의 파일까지 모두 지웁니다. 되돌릴 수 없습니다.`,
              action: "지우기",
              run: () => remove.mutate(),
            })
          }
        >
          지우기
        </MenuItem>
      </Menu>
      {onTogglePanel && (
        <IconButton label={panelOpen ? "진행 상황 닫기" : "진행 상황 열기"} aria-pressed={panelOpen} onClick={onTogglePanel}>
          <PanelRight />
        </IconButton>
      )}
      {confirm}
    </header>
  );
}

/** 걸린 시간과 쓴 돈. */
function Meter() {
  const run = useRun((s) => s.run);
  const work = useRun((s) => s.work);
  const now = useNow(work.since !== null);
  const elapsed = work.ms + between(work.since, null, now);
  const rows: [string, string][] = [
    ["일한 시간", duration(elapsed)],
    ["모델", modelName(run.model)],
    ["생각하는 정도", effortLabel(run.options.effort)],
    ["모델 호출", `${run.model_calls}번`],
    ["읽은 토큰", `${tokens(run.input_tokens)} (캐시 ${tokens(run.cached_tokens)})`],
    ["쓴 토큰", tokens(run.output_tokens)],
    ["환산 비용", `${money(run.cost_usd)}${run.options.budget_usd ? ` / ${money(run.options.budget_usd)}` : ""}`],
  ];
  return (
    <Tip
      text={
        <dl className="grid grid-cols-[auto_auto] gap-x-4 gap-y-1 py-0.5">
          {rows.map(([name, value]) => (
            <div key={name} className="contents">
              <dt className="opacity-70">{name}</dt>
              <dd className="tabular text-right">{value}</dd>
            </div>
          ))}
        </dl>
      }
    >
      <span className="tabular hidden shrink-0 cursor-default text-ink-3 text-xs sm:block">
        {[elapsed > 950 && duration(elapsed), run.cost_usd > 0 && money(run.cost_usd)].filter(Boolean).join(" · ")}
      </span>
    </Tip>
  );
}
