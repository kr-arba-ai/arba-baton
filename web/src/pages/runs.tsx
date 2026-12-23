import { useInfiniteQuery } from "@tanstack/react-query";
import { ListTodo, Plus, Search } from "lucide-react";
import { useDeferredValue, useState } from "react";
import { Link } from "react-router";
import { api } from "@/lib/api";
import { cn } from "@/lib/cn";
import { useTitle } from "@/lib/hooks";
import type { RunStatus } from "@/lib/types";
import { RunLine } from "@/parts/run-line";
import { RUN_STATUS } from "@/parts/status";
import { Button } from "@/ui/button";
import { Card, Empty, Loading, Page, PageHeader, Problem } from "@/ui/display";
import { Input, Select } from "@/ui/form";

const PAGE = 30;

export function Component() {
  useTitle("작업 · 바톤");
  const [text, setText] = useState("");
  const [status, setStatus] = useState<RunStatus | "">("");
  const search = useDeferredValue(text.trim());
  const list = useInfiniteQuery({
    queryKey: ["runs", "list", search, status],
    queryFn: ({ pageParam }) => api.runs({ text: search, status, before: pageParam, limit: PAGE }),
    initialPageParam: "",
    getNextPageParam: (last) => (last.length === PAGE ? last.at(-1)?.created_at : undefined),
    placeholderData: (before) => before,
  });
  const runs = list.data?.pages.flat() ?? [];
  const filtered = Boolean(search || status);
  return (
    <Page>
      <PageHeader title="작업">
        <Button asChild look="primary">
          <Link to="/">
            <Plus /> 새 작업
          </Link>
        </Button>
      </PageHeader>
      <div className="mb-4 flex gap-2">
        <div className="relative min-w-0 flex-1">
          <Search className="absolute top-1/2 left-3 size-4 -translate-y-1/2 text-ink-3" />
          <Input
            type="search"
            aria-label="작업 찾기"
            placeholder="제목과 요청에서 찾기"
            value={text}
            onChange={(e) => setText(e.target.value)}
            className="pl-9"
          />
        </div>
        <Select
          label="상태"
          className="w-36"
          value={status}
          onChange={setStatus}
          choices={[
            { value: "", label: "모든 상태" },
            ...(Object.keys(RUN_STATUS) as RunStatus[]).map((value) => ({ value, label: RUN_STATUS[value].label })),
          ]}
        />
      </div>
      {list.error && <Problem error={list.error} retry={list.refetch} />}
      {list.isPending && <Loading />}
      {list.data &&
        (runs.length ? (
          <Card className={cn("divide-y divide-line overflow-hidden transition-opacity", list.isPlaceholderData && "opacity-60")}>
            {runs.map((run) => (
              <RunLine key={run.id} run={run} detailed />
            ))}
          </Card>
        ) : (
          <Card>
            <Empty icon={<ListTodo />} title={filtered ? "찾는 작업이 없습니다" : "아직 맡긴 일이 없습니다"}>
              {filtered ? "다른 말로 찾거나 상태를 바꿔 보세요." : "새 작업에서 하고 싶은 일을 적으면 이곳에 쌓입니다."}
            </Empty>
          </Card>
        ))}
      {list.hasNextPage && (
        <div className="mt-4 text-center">
          <Button busy={list.isFetchingNextPage} onClick={() => list.fetchNextPage()}>
            더 보기
          </Button>
        </div>
      )}
    </Page>
  );
}
