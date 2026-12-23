import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { useLocation, useNavigate } from "react-router";
import { toast } from "sonner";
import { askUrl, tabUrl } from "@/knowledge/urls";
import type { ApprovalKind, Asked, RunEvent, RunRow } from "@/lib/types";
import { listenAll } from "@/run/stream";

const ASKS: Record<ApprovalKind, string> = {
  plan: "계획을 확인해 주세요",
  tool: "허락이 필요합니다",
  question: "질문이 있습니다",
  budget: "예산에 닿았습니다",
};

/** 새로 받아야 할 목록. 지식에 물은 것과 위키 정리도 작업이지만 보이는 곳이 다르다. */
const LISTS: Record<string, string[]> = {
  eval: ["runs", "eval"],
  ask: ["asked"],
  wiki: ["wiki", "wiki-page", "documents"],
};

interface News {
  message: string;
  /** 무엇에 대한 알림인지 */
  about: string;
  to: string;
  look?: "success" | "warning" | "error";
  /** 그 화면을 보고 있어도 알린다 */
  always?: boolean;
}

/** 다른 화면을 보고 있을 때 작업이 끝나거나 답이 필요하면 알린다. 목록도 새로 받는다. 돌려주는 값은 서버와 이어져 있는지다. */
export function useLive(): boolean {
  const queries = useQueryClient();
  const navigate = useNavigate();
  const { pathname, search } = useLocation();
  const here = useRef("");
  here.current = pathname + search;
  const [connected, setConnected] = useState(true);

  useEffect(() => {
    const refresh = (...keys: string[]) => Promise.all(keys.map((key) => queries.invalidateQueries({ queryKey: [key] })));
    const tell = (event: RunEvent, { message, about, to, look = "success", always }: News) => {
      const seen = here.current === to && !always;
      if (seen && !document.hidden) return; // 이미 보고 있다
      if (!seen)
        toast[look](message, {
          id: event.run_id,
          description: about,
          duration: 8000,
          action: here.current === to ? undefined : { label: "보기", onClick: () => navigate(to) },
        });
      if (
        document.hidden &&
        "Notification" in window &&
        Notification.permission === "granted" &&
        localStorage.getItem("baton.notify") === "true"
      ) {
        // 같은 tag는 하나로 합쳐지므로 탭을 여러 개 열어 두어도 알림은 하나다
        const notification = new Notification(message, {
          body: about,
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
        if (event.data.up) refresh("runs", "approvals", ...Object.values(LISTS).flat());
        return;
      }
      if (event.kind.startsWith("approval.")) refresh("approvals");
      const { source = "", run_id: id = "" } = event;
      await refresh(...(LISTS[source] ?? ["runs"])); // 알림에 쓸 제목이 방금 바뀌었을 수 있다
      const status = event.kind === "run.status" ? event.data.status : "";
      if (source === "ask") {
        const about = queries.getQueryData<Asked[]>(["asked"])?.find((a) => a.id === id)?.title ?? "지식에 물은 것";
        if (status === "done") tell(event, { message: "답이 나왔습니다", about, to: askUrl(id) });
        if (status === "failed") tell(event, { message: "답을 쓰지 못했습니다", about, to: askUrl(id), look: "error" });
      } else if (source === "wiki") {
        const to = tabUrl("wiki");
        // 끝나면 진행 표시가 사라지므로 보고 있어도 무엇이 바뀌었는지 알린다
        if (event.kind === "report.ready")
          tell(event, { message: "위키 정리가 끝났습니다", about: counts(event.data.report), to, always: true });
        else if (status === "failed" && !here.current.startsWith("/knowledge"))
          tell(event, { message: "위키 정리가 멈췄습니다", about: "지식 화면에서 이어서 할 수 있습니다", to, look: "error" });
      } else if (source !== "eval") {
        const about = queries.getQueryData<RunRow[]>(["runs", "recent"])?.find((r) => r.id === id)?.title ?? "작업";
        const to = `/runs/${id}`;
        if (event.kind === "approval.opened")
          tell(event, { message: ASKS[event.data.kind as ApprovalKind], about, to, look: "warning" });
        if (status === "done") tell(event, { message: "작업이 끝났습니다", about, to });
        if (status === "failed") tell(event, { message: "작업이 멈췄습니다", about, to, look: "error" });
      }
    });
  }, [queries, navigate]);
  return connected;
}

/** 위키 정리의 보고에서 굵게 적은 줄만. 예: `새로 쓴 글 5개, 고친 글 2개` */
const counts = (report: string) => [...report.matchAll(/\*\*(.+?)\*\*/g)].map((m) => m[1]).join(", ") || report;
