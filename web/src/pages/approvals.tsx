import { Inbox } from "lucide-react";
import { Link } from "react-router";
import { ago } from "@/lib/format";
import { useTitle } from "@/lib/hooks";
import { ApprovalCard } from "@/parts/approval";
import { usePending } from "@/shell/shell";
import { Card, Empty, Loading, Page, PageHeader, Problem } from "@/ui/display";

export function Component() {
  useTitle("승인함 · 바톤");
  const { data: pending, error, refetch } = usePending();
  return (
    <Page className="max-w-3xl">
      <PageHeader title="승인함" description="에이전트가 멈춰서 답을 기다리는 일입니다. 답하면 멈춘 곳부터 이어집니다." />
      {error && <Problem error={error} retry={refetch} />}
      {!pending && !error && <Loading />}
      {pending?.length === 0 && (
        <Card>
          <Empty icon={<Inbox />} title="기다리는 일이 없습니다">
            계획 확인, 명령 실행 허락, 질문, 예산이 이곳에 모입니다.
          </Empty>
        </Card>
      )}
      <div className="space-y-4">
        {pending?.map((approval) => (
          <ApprovalCard
            key={approval.id}
            approval={approval}
            standalone
            about={
              <>
                <Link to={`/runs/${approval.run_id}`} className="font-medium text-ink-2 underline-offset-3 hover:underline">
                  {approval.run_title}
                </Link>{" "}
                · {ago(approval.created_at)}
              </>
            }
          />
        ))}
      </div>
    </Page>
  );
}
