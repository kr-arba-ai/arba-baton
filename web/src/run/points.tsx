import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { GitFork, History } from "lucide-react";
import { useState } from "react";
import { useNavigate } from "react-router";
import { toast } from "sonner";
import { api } from "@/lib/api";
import { ago, clock } from "@/lib/format";
import type { Checkpoint, RunOptions } from "@/lib/types";
import { ModelMenu } from "@/parts/model";
import { ApprovalMenu } from "@/parts/options";
import { Button } from "@/ui/button";
import { Empty, Loading, Problem } from "@/ui/display";
import { Dialog } from "@/ui/overlay";
import { useRun } from "./store";

/** 체크포인트마다 다음에 할 일을 사람의 말로. */
const NEXT: Record<string, [string, string]> = {
  plan: ["계획을 세우기 직전", "계획부터 새로 세웁니다"],
  confirm: ["계획을 세운 뒤", "세워 둔 계획을 확인하는 데서 시작합니다"],
  dispatch: ["단계를 나눠 주기 직전", "아직 끝나지 않은 단계부터 합니다"],
  step: ["단계를 시작하기 직전", "이 단계부터 다시 합니다"],
  review: ["전체 검토 직전", "끝난 결과를 다시 검토합니다"],
  report: ["보고 직전", "결과는 그대로 두고 보고만 다시 씁니다"],
};

/** LangGraph 체크포인트. 지난 시점을 골라 모델이나 방식을 바꿔 다시 해 볼 수 있다. */
export function PointsTab() {
  const run = useRun((s) => s.run);
  const node = useRun((s) => s.at.node);
  const [picked, setPicked] = useState<Checkpoint | null>(null);
  const {
    data: points,
    error,
    refetch,
  } = useQuery({
    queryKey: ["points", run.id, run.status, node],
    queryFn: () => api.checkpoints(run.id),
    placeholderData: (before) => before,
  });
  if (error)
    return (
      <div className="p-4">
        <Problem error={error} retry={refetch} />
      </div>
    );
  if (!points) return <Loading />;
  if (!points.length) return <Empty icon={<History />} title="아직 저장된 시점이 없습니다" />;
  return (
    <div className="h-full overflow-y-auto px-4 py-4">
      <p className="mb-4 text-ink-2 text-sm">
        그래프는 노드를 지날 때마다 상태를 저장합니다. 지난 시점을 고르면 그 자리에서 갈라 낸 새 작업이 시작되고, 이 작업은 그대로
        남습니다.
      </p>
      <ol className="relative ml-2 border-line-strong border-l">
        {points.map((point) => {
          const [when, then] = NEXT[point.next[0] ?? ""] ?? [point.next.join(", "), ""];
          return (
            <li key={point.id} className="group relative pb-4 pl-6 last:pb-0">
              <span
                aria-hidden
                className="absolute top-2 -left-1.25 size-2.5 rounded-full border-2 border-line-strong bg-surface group-hover:border-blue"
              />
              <div className="flex items-center gap-3">
                <div className="min-w-0 flex-1">
                  <p className="font-medium text-sm">
                    {when}
                    {point.turn > 1 && <span className="ml-1.5 font-normal text-ink-3 text-xs">{point.turn}번째 요청</span>}
                  </p>
                  <p className="tabular truncate text-ink-3 text-xs" title={`${point.next.join(", ")} · ${point.id}`}>
                    {[clock(point.at), ago(point.at), point.steps > 0 && `${point.done.length}/${point.steps} 단계 끝남`]
                      .filter(Boolean)
                      .join(" · ")}
                  </p>
                </div>
                <Button size="sm" icon={<GitFork />} title={then} onClick={() => setPicked(point)}>
                  여기서 다시
                </Button>
              </div>
            </li>
          );
        })}
      </ol>
      {picked && <ForkDialog point={picked} onClose={() => setPicked(null)} />}
    </div>
  );
}

function ForkDialog({ point, onClose }: { point: Checkpoint; onClose: () => void }) {
  const run = useRun((s) => s.run);
  const [options, setOptions] = useState<RunOptions>({ ...run.options, model: run.model });
  const navigate = useNavigate();
  const queries = useQueryClient();
  const fork = useMutation({
    mutationFn: () => api.fork(run.id, point.id, options),
    onSuccess: ({ id }) => {
      queries.invalidateQueries({ queryKey: ["runs"] });
      toast.success("갈라 낸 작업을 시작했습니다");
      navigate(`/runs/${id}`);
    },
  });
  const [when, then] = NEXT[point.next[0] ?? ""] ?? ["이 시점", ""];
  return (
    <Dialog
      open
      onClose={onClose}
      title={`${when}부터 다시 하기`}
      description={then}
      footer={
        <>
          <Button look="ghost" onClick={onClose}>
            그만두기
          </Button>
          <Button look="primary" icon={<GitFork />} busy={fork.isPending} onClick={() => fork.mutate()}>
            새 작업으로 시작
          </Button>
        </>
      }
    >
      <div className="flex flex-wrap items-center gap-2 rounded-lg border border-line p-2">
        <ModelMenu value={options} fallback={run.model} onChange={setOptions} />
        <ApprovalMenu value={options.approval} onChange={(approval) => setOptions({ ...options, approval })} />
      </div>
      <p className="mt-3 text-ink-3 text-sm">
        작업 폴더는 지금 모습 그대로 복사합니다. 파일은 체크포인트에 들어 있지 않아 그때 모습으로 되돌아가지 않습니다.
      </p>
    </Dialog>
  );
}
