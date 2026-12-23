import { useNavigate } from "react-router";
import { AskBox, Talk } from "@/knowledge/ask";
import { BuildNote } from "@/knowledge/build";
import { Documents } from "@/knowledge/documents";
import { Memories } from "@/knowledge/memories";
import { PageView } from "@/knowledge/page";
import { TraceDialog } from "@/knowledge/trace";
import { type Tab, tabUrl } from "@/knowledge/urls";
import { useDocuments, useView, useWiki } from "@/knowledge/view";
import { Viewer } from "@/knowledge/viewer";
import { WikiHome } from "@/knowledge/wiki";
import { useTitle } from "@/lib/hooks";
import { Loading, Page, PageHeader } from "@/ui/display";
import { Segmented } from "@/ui/form";

/** 지식: 등록한 문서에 묻고, 문서를 정리한 위키를 읽는다. 무엇을 보는지는 모두 주소에 있다. */
export function Component() {
  const view = useView();
  return (
    <>
      {view.ask ? (
        <Talk key={view.ask} id={view.ask} />
      ) : view.page ? (
        <PageView key={view.page} name={view.page} />
      ) : (
        <Home chosen={view.tab} />
      )}
      {view.document && <Viewer id={view.document} position={view.position} onClose={view.close} />}
      {view.trace && <TraceDialog id={view.trace} onClose={view.close} />}
    </>
  );
}

function Home({ chosen }: { chosen: Tab | null }) {
  useTitle("지식 · 바톤");
  const navigate = useNavigate();
  const { data: wiki, isPending } = useWiki();
  const { data: documents } = useDocuments();
  const filled = Boolean(wiki?.pages.length);
  if (!chosen && isPending) return <Loading />;
  const tab = chosen ?? (filled ? "wiki" : "documents");
  return (
    <Page>
      <PageHeader title="지식" description="문서를 등록해 두면 근거와 함께 답하고, 에이전트도 일하면서 찾아봅니다." />
      {(filled || Boolean(documents?.length)) && (
        <div className="mb-7">
          <AskBox />
        </div>
      )}
      <Segmented
        label="볼 것"
        className="mb-4"
        value={tab}
        onChange={(next) => navigate(tabUrl(next), { replace: true })}
        choices={[
          { value: "wiki", label: "위키" },
          { value: "documents", label: "문서" },
          { value: "memories", label: "기억" },
        ]}
      />
      {tab !== "memories" && <BuildNote quiet={tab === "wiki" && !filled} />}
      {tab === "wiki" ? <WikiHome /> : tab === "documents" ? <Documents /> : <Memories />}
    </Page>
  );
}
