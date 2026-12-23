import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Brain, Trash2 } from "lucide-react";
import { Link } from "react-router";
import { api } from "@/lib/api";
import { ago } from "@/lib/format";
import { IconButton } from "@/ui/button";
import { Card, Empty, Loading, Problem } from "@/ui/display";

/** 에이전트가 다음 작업에서도 지키려고 적어 둔 것들. */
export function Memories() {
  const queries = useQueryClient();
  const { data, error, refetch } = useQuery({ queryKey: ["memories"], queryFn: api.memories });
  const remove = useMutation({
    mutationFn: api.deleteMemory,
    onSuccess: () => queries.invalidateQueries({ queryKey: ["memories"] }),
  });
  if (error) return <Problem error={error} retry={refetch} />;
  if (!data) return <Loading />;
  return (
    <Card className="overflow-hidden">
      {data.length ? (
        <ul className="divide-y divide-line">
          {data.map((memory) => (
            <li key={memory.id} className="flex items-start gap-3 px-4 py-3">
              <Brain className="mt-0.5 size-4.5 shrink-0 text-violet" />
              <div className="min-w-0 flex-1">
                <p className="text-sm">{memory.text}</p>
                <p className="mt-0.5 text-ink-3 text-xs">
                  {memory.run_id && (
                    <>
                      <Link to={`/runs/${memory.run_id}`} className="hover:underline">
                        기억하게 된 작업
                      </Link>
                      {" · "}
                    </>
                  )}
                  {ago(memory.at)}
                </p>
              </div>
              <IconButton size="sm" label="잊기" disabled={remove.isPending} onClick={() => remove.mutate(memory.id)}>
                <Trash2 />
              </IconButton>
            </li>
          ))}
        </ul>
      ) : (
        <Empty icon={<Brain />} title="기억해 둔 것이 없습니다">
          “앞으로는 표로 정리해 줘”처럼 계속 지켜야 할 것을 말하면 에이전트가 적어 두고, 다음 작업을 계획할 때 떠올립니다.
        </Empty>
      )}
    </Card>
  );
}
