import { FileQuestion } from "lucide-react";
import { useMemo, useState } from "react";
import { Link, Navigate, useParams } from "react-router";
import { askUrl, traceUrl } from "@/knowledge/urls";
import { ApiError } from "@/lib/api";
import { useMedia, useSaved, useTitle } from "@/lib/hooks";
import { FileLinksContext } from "@/parts/markdown";
import { Dock } from "@/run/dock";
import { RunHeader } from "@/run/header";
import { Inspector } from "@/run/inspector";
import { Splitter } from "@/run/splitter";
import { RunContext, useFollow, useRun } from "@/run/store";
import { Thread } from "@/run/thread";
import { type Tab, useFileLinks, type View, ViewContext } from "@/run/view";
import { Button } from "@/ui/button";
import { Empty, Loading, Page, Problem } from "@/ui/display";
import { Segmented } from "@/ui/form";

export function Component() {
  const { id = "" } = useParams();
  return <Run key={id} id={id} />;
}

function Run({ id }: { id: string }) {
  const { store, error, refetch } = useFollow(id);
  if (error)
    return error instanceof ApiError && error.status === 404 ? (
      <Empty
        icon={<FileQuestion />}
        title="없는 작업입니다"
        action={
          <Button asChild>
            <Link to="/runs">작업 목록 보기</Link>
          </Button>
        }
      >
        지웠거나 주소가 잘못됐습니다.
      </Empty>
    ) : (
      <Page>
        <Problem error={error} retry={refetch} />
      </Page>
    );
  if (!store) return <Loading />;
  // 지식에 물은 것과 위키 정리도 작업이지만 보는 곳이 다르다
  const { source } = store.getState().run;
  if (source === "ask") return <Navigate to={askUrl(id)} replace />;
  if (source === "wiki") return <Navigate to={traceUrl(id)} replace />;
  return (
    <RunContext value={store}>
      <RunView />
    </RunContext>
  );
}

function RunView() {
  const [tab, setTab] = useState<Tab>("graph");
  const [step, setStep] = useState<string | null>(null);
  const [file, setFile] = useState<string | null>(null);
  const [side, setSide] = useState<"talk" | "work">("talk");
  const [split, setSplit] = useSaved("split", 46);
  const [panel, setPanel] = useSaved("panel", true);
  const [forced, setForced] = useState(false); // 단계가 없는 작업에서 사용자가 직접 연 것
  const narrow = useMedia("(max-width: 1099px)");
  const title = useRun((s) => s.run.title);
  const waiting = useRun((s) => s.run.status === "waiting");
  // 바로 답한 작업에는 보여 줄 단계가 없다. 그때는 대화만 넓게 보여 준다.
  const hasWork = useRun((s) => s.steps.length > 0 || Boolean(s.draft?.steps?.length));
  useTitle(`${waiting ? "● " : ""}${title} · 바톤`);

  // biome-ignore lint/correctness/useExhaustiveDependencies: setPanel은 매번 새로 만들어지지만 하는 일은 같다
  const view = useMemo<View>(() => {
    const show = (next: Tab) => {
      setTab(next);
      setSide("work");
      setPanel(true);
      setForced(true);
    };
    return {
      tab,
      showTab: show,
      step,
      selectStep: (id) => {
        setStep(id);
        if (id) show("graph");
      },
      file,
      openFile: (path) => {
        setFile(path);
        show("files");
      },
    };
  }, [tab, step, file]);

  const links = useFileLinks(view.openFile);

  const open = hasWork ? panel : forced;
  const toggle = () => (hasWork ? setPanel(!panel) : setForced(!forced));
  const talk = (
    <section aria-label="대화" className="flex h-full min-w-0 flex-col">
      <Thread />
      <Dock />
    </section>
  );
  return (
    <ViewContext value={view}>
      <FileLinksContext value={links}>
        <div className="flex h-full flex-col">
          <RunHeader panelOpen={open} onTogglePanel={narrow ? undefined : toggle} />
          {narrow ? (
            <>
              <div className="flex justify-center border-line border-b bg-surface py-2">
                <Segmented
                  label="보기"
                  value={side}
                  onChange={setSide}
                  choices={[
                    { value: "talk", label: "대화" },
                    { value: "work", label: "진행 상황" },
                  ]}
                />
              </div>
              <div className="min-h-0 flex-1">{side === "talk" ? talk : <Inspector />}</div>
            </>
          ) : (
            <Splitter value={split} onChange={setSplit} left={talk} right={open ? <Inspector /> : null} />
          )}
        </div>
      </FileLinksContext>
    </ViewContext>
  );
}
