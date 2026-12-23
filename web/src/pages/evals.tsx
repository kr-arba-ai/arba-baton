import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { FlaskConical, Plus } from "lucide-react";
import { useState } from "react";
import { Link, useNavigate } from "react-router";
import { api } from "@/lib/api";
import { ago, modelName, percent } from "@/lib/format";
import { useTitle } from "@/lib/hooks";
import { SetEditor } from "@/parts/eval-editor";
import { Button } from "@/ui/button";
import { Badge, Card, Empty, Loading, Page, PageHeader, Problem } from "@/ui/display";

export function Component() {
  useTitle("평가 · 바톤");
  const navigate = useNavigate();
  const queries = useQueryClient();
  const [creating, setCreating] = useState(false);
  const { data: sets, error, refetch } = useQuery({ queryKey: ["eval", "sets"], queryFn: api.evalSets });
  const opened = ({ id }: { id: string }) => {
    queries.invalidateQueries({ queryKey: ["eval"] });
    navigate(`/evals/${id}`);
  };
  const example = useMutation({ mutationFn: api.createExampleSet, onSuccess: opened });
  const create = useMutation({ mutationFn: api.createEvalSet, onSuccess: opened });
  return (
    <Page>
      <PageHeader
        title="평가"
        description="같은 문제를 모델이나 지시를 바꿔 가며 풀게 하고 결과를 나란히 봅니다. 바꾼 뒤에 나빠진 곳을 바로 찾을 수 있습니다."
      >
        {sets && sets.length > 0 && (
          <Button look="primary" icon={<Plus />} onClick={() => setCreating(true)}>
            문제 묶음 만들기
          </Button>
        )}
      </PageHeader>
      {error && <Problem error={error} retry={refetch} />}
      {!sets && !error && <Loading />}
      {sets?.length === 0 && (
        <Card>
          <Empty
            icon={<FlaskConical />}
            title="아직 문제가 없습니다"
            action={
              <span className="flex gap-2">
                <Button look="primary" busy={example.isPending} onClick={() => example.mutate()}>
                  예시 문제로 시작하기
                </Button>
                <Button onClick={() => setCreating(true)}>직접 만들기</Button>
              </span>
            }
          >
            문제마다 맡길 일과 통과 기준을 적어 두면, 언제든 한꺼번에 돌려 점수를 볼 수 있습니다.
          </Empty>
        </Card>
      )}
      {sets && sets.length > 0 && (
        <Card className="divide-y divide-line overflow-hidden">
          {sets.map((set) => (
            <Link key={set.id} to={`/evals/${set.id}`} className="flex items-center gap-4 px-4 py-3.5 hover:bg-hover">
              <FlaskConical className="size-4.5 shrink-0 text-ink-3" />
              <span className="min-w-0 flex-1">
                <span className="block truncate font-medium text-sm">{set.name}</span>
                <span className="block truncate text-ink-3 text-xs">
                  {[`문제 ${set.cases}개`, set.description].filter(Boolean).join(" · ")}
                </span>
              </span>
              {set.last_status === "running" && <Badge tone="blue">푸는 중</Badge>}
              {set.last_run_id && set.last_status !== "running" && (
                <span className="shrink-0 text-right">
                  <span className="block font-semibold text-sm">{percent(set.last_passed ?? 0)} 통과</span>
                  <span className="block text-ink-3 text-xs">
                    {modelName(set.last_model ?? "")} · {set.last_at && ago(set.last_at)}
                  </span>
                </span>
              )}
              {!set.last_run_id && <span className="shrink-0 text-ink-3 text-xs">아직 돌리지 않음</span>}
            </Link>
          ))}
        </Card>
      )}
      {creating && (
        <SetEditor
          initial={{ name: "", description: "", cases: [] }}
          busy={create.isPending}
          onClose={() => setCreating(false)}
          onSave={(set) => create.mutate(set)}
        />
      )}
    </Page>
  );
}
