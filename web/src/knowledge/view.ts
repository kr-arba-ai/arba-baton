import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useLocation, useNavigate, useSearchParams } from "react-router";
import { api } from "@/lib/api";
import type { KnowledgeDocument } from "@/lib/types";
import type { Tab } from "./urls";

/** 지금 보고 있는 것. 모두 주소에 있어서 뒤로 가기와 새로 고침이 되고, 답에 적힌 링크로도 열린다. */
export function useView() {
  const [params, setParams] = useSearchParams();
  const { state } = useLocation();
  const navigate = useNavigate();
  /** 보던 화면 위에 창을 띄운다. */
  const over = (values: Record<string, string>) =>
    setParams({ ...Object.fromEntries(params), ...values }, { state: { over: true } });
  return {
    tab: params.get("tab") as Tab | null,
    page: params.get("page"),
    ask: params.get("ask"),
    document: params.get("doc"),
    position: params.has("at") ? Number(params.get("at")) : null,
    trace: params.get("trace"),
    openDocument: (id: string, position?: number) => over({ doc: id, ...(position !== undefined && { at: String(position) }) }),
    openTrace: (runId: string) => over({ trace: runId }),
    close: () => {
      if (state?.over) return navigate(-1);
      const { doc: _, at: __, trace: ___, ...rest } = Object.fromEntries(params); // 링크로 바로 열었다
      setParams(rest, { replace: true });
    },
  };
}

export const useDocuments = () =>
  useQuery({
    queryKey: ["documents"],
    queryFn: api.documents,
    refetchInterval: (query) => (query.state.data?.some((d) => d.status === "indexing") ? 1200 : false),
  });

export const useWiki = () => useQuery({ queryKey: ["wiki"], queryFn: api.wiki });

/** 글이 바뀌면 목록, 열어 둔 글, 문서의 표시가 함께 바뀐다. */
export function useRefresh() {
  const queries = useQueryClient();
  return () => Promise.all(["wiki", "wiki-page", "documents"].map((key) => queries.invalidateQueries({ queryKey: [key] })));
}

/** 위키에 아직 없는 문서. 읽을 글이 없는 문서는 빼고 센다. */
export const unfiled = (documents: KnowledgeDocument[] = []) =>
  documents.filter((d) => d.status === "ready" && d.chunk_count > 0 && d.wiki !== "done");

const PER_PART = 40; // 서버는 24,000자씩 나눠 읽는다. 한 조각은 보통 600자쯤이다
const MAX_PAGES = 8;

/** 위키에 반영하면서 모델을 부를 횟수의 어림. 나눈 부분마다 무엇을 쓸지 한 번 정하고, 글마다 한 번씩 쓰고, 하나쯤은 고쳐 쓴다. */
export function callsFor(documents: Pick<KnowledgeDocument, "chunk_count">[]): number {
  return documents.reduce((sum, { chunk_count }) => {
    const parts = Math.ceil(chunk_count / PER_PART);
    return sum + parts * (2 + Math.min(MAX_PAGES, 2 + Math.floor(chunk_count / parts / 3)));
  }, 0);
}
