import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { useLocation, useNavigate } from "react-router";
import { toast } from "sonner";
import type { ApprovalKind, RunEvent, RunRow, RunStatus } from "@/lib/types";
import { listenAll } from "@/run/stream";

const ASKS: Record<ApprovalKind, string> = {
  plan: "계획을 확인해 주세요",
  tool: "허락이 필요합니다",
  question: "질문이 있습니다",
  budget: "예산에 닿았습니다",
};
const ENDS: Partial<Record<RunStatus, string>> = { done: "작업이 끝났습니다", failed: "작업이 멈췄습니다" };

/** 다른 화면을 보고 있을 때 작업이 끝나거나 답이 필요하면 알린다. 목록도 새로 받는다. 돌려주는 값은 서버와 이어져 있는지다. */
export function useLive(): boolean {
  const queries = useQueryClient();
  const navigate = useNavigate();
  const { pathname } = useLocation();
  const path = useRef(pathname);
  path.current = pathname;
  const [connected, setConnected] = useState(true);

  useEffect(() => {
    const refresh = (...keys: string[]) => Promise.all(keys.map((key) => queries.invalidateQueries({ queryKey: [key] })));
    const tell = (event: RunEvent, message: string, waiting: boolean) => {
      const to = `/runs/${event.run_id}`;
      if (path.current === to && !document.hidden) return; // 이미 보고 있다
      const title = queries.getQueryData<RunRow[]>(["runs", "recent"])?.find((r) => r.id === event.run_id)?.title ?? "작업";
      if (path.current !== to) {
        const show = waiting ? toast.warning : event.data.status === "failed" ? toast.error : toast.success;
        show(message, {
          id: event.run_id,
          description: title,
          duration: 8000,
          action: { label: "보기", onClick: () => navigate(to) },
        });
      }
      if (
        document.hidden &&
        "Notification" in window &&
        Notification.permission === "granted" &&
        localStorage.getItem("baton.notify") === "true"
      ) {
        // 같은 tag는 하나로 합쳐지므로 탭을 여러 개 열어 두어도 알림은 하나다
        const notification = new Notification(message, {
          body: title,
          tag: `${event.run_id}-${event.seq}`,
          icon: "/favicon.svg",
        });
        notification.onclick = () => {
          window.focus();
          navigate(to);
        };
      }
    };
    return listenAll(async (event) => {
      if (event.kind === "connection") {
        setConnected(event.data.up);
        if (event.data.up) refresh("runs", "approvals");
        return;
      }
      if (event.kind.startsWith("approval.")) refresh("approvals");
      if (event.source === "eval") {
        refresh("runs", "eval");
        return;
      }
      await refresh("runs"); // 알림에 쓸 제목이 방금 바뀌었을 수 있다
      if (event.kind === "approval.opened") tell(event, ASKS[event.data.kind as ApprovalKind], true);
      const ended = event.kind === "run.status" && ENDS[event.data.status as RunStatus];
      if (ended) tell(event, ended, false);
    });
  }, [queries, navigate]);
  return connected;
}
