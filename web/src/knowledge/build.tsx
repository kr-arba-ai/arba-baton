import { useMutation } from "@tanstack/react-query";
import { Activity, Check, CircleAlert, CirclePause, LibraryBig, LoaderCircle, Pause, Play } from "lucide-react";
import { type ReactNode, useEffect, useRef } from "react";
import { toast } from "sonner";
import { api } from "@/lib/api";
import { cn } from "@/lib/cn";
import type { KnowledgeDocument, WikiChange } from "@/lib/types";
import { StepMark } from "@/parts/status";
import { RunContext, useFollow, useRun } from "@/run/store";
import { isActive } from "@/run/view";
import { Button, IconButton } from "@/ui/button";
import { Card } from "@/ui/display";
import { KnowledgeModel } from "./ask";
import { callsFor, unfiled, useDocuments, useRefresh, useView, useWiki } from "./view";

/** 위키 정리가 돌거나 멈춰 있으면 그 진행을, 아니면 아직 반영하지 않은 문서가 있다고 알린다. */
export function BuildNote() {
  const { data: wiki } = useWiki();
  const { data: documents } = useDocuments();
  const left = unfiled(documents);
  const status = wiki?.run?.status;
  if (!wiki) return null;
  if (wiki.run && status !== "done" && status !== "cancelled" && (left.length || status !== "failed"))
    return <Building key={wiki.run.id} id={wiki.run.id} left={left.length} />;
  if (!left.length || !wiki.pages.length) return null;
  return (
    <Note icon={<LibraryBig className="text-blue" />} actions={<BuildButton documents={left} />}>
      <p className="font-medium">위키에 없는 문서 {left.length}개</p>
      <p className="truncate text-ink-3 text-xs">{left.map((d) => d.title).join(", ")}</p>
    </Note>
  );
}

const Note = ({
  icon,
  actions,
  children,
  more,
}: {
  icon: ReactNode;
  actions: ReactNode;
  children: ReactNode;
  more?: ReactNode;
}) => (
  <Card className="mb-4 px-4 py-3 text-sm">
    <div className="flex flex-wrap items-center gap-x-3 gap-y-2 [&>svg]:size-4.5 [&>svg]:shrink-0">
      {icon}
      <div className="min-w-0 flex-1 basis-48">{children}</div>
      <div className="flex items-center gap-1">{actions}</div>
    </div>
    {more}
  </Card>
);

/** 누르기 전에 어느 모델을 몇 번쯤 부를지 보인다. */
export function BuildButton({ documents, children = "위키에 반영" }: { documents: KnowledgeDocument[]; children?: ReactNode }) {
  const refresh = useRefresh();
  const build = useMutation({ mutationFn: () => api.buildWiki(null), onSettled: refresh });
  return (
    <>
      <KnowledgeModel />
      <span className="mr-2 text-ink-3 text-xs">{callsFor(documents)}번쯤 부름</span>
      <Button look="primary" size="sm" busy={build.isPending} onClick={() => build.mutate()}>
        {children}
      </Button>
    </>
  );
}

function Building({ id, left }: { id: string; left: number }) {
  const { store } = useFollow(id);
  if (!store) return null;
  return (
    <RunContext value={store}>
      <Progress left={left} />
    </RunContext>
  );
}

function Progress({ left }: { left: number }) {
  const { id, status, error } = useRun((s) => s.run);
  const building = useRun((s) => s.building);
  const active = useRun(isActive);
  const { openTrace } = useView();
  const refresh = useRefresh();
  const control = useMutation({ mutationFn: (action: "pause" | "resume") => api.control(id, action), onSettled: refresh });
  // 지켜보는 동안 끝났으면 무엇이 바뀌었는지 알린다
  const was = useRef(active);
  useEffect(() => {
    if (was.current && status === "done") toast.success(`위키 정리가 끝났습니다${ended(building?.saved ?? [])}`);
    was.current = active;
  }, [active, status, building]);

  const trace = (
    <IconButton size="sm" label="모델 호출 기록" onClick={() => openTrace(id)}>
      <Activity />
    </IconButton>
  );
  if (!active)
    return (
      <Note
        icon={error ? <CircleAlert className="text-red" /> : <CirclePause className="text-ink-3" />}
        actions={
          <>
            {trace}
            <Button size="sm" icon={<Play />} busy={control.isPending} onClick={() => control.mutate("resume")}>
              이어서 하기
            </Button>
          </>
        }
      >
        <p className="font-medium">위키 정리가 멈췄습니다</p>
        <p className="whitespace-pre-line text-ink-2 text-xs">
          {error || `남은 문서 ${left}개. 이어서 하면 멈춘 곳부터 계속합니다.`}
        </p>
      </Note>
    );
  const pages = building?.pages ?? [];
  const now = [
    building && `${building.document}${building.parts > 1 ? ` (${building.part + 1}/${building.parts})` : ""}`,
    building ? (pages.length ? "글을 쓰는 중" : "읽고 어떤 글을 쓸지 정하는 중") : "문서를 여는 중",
    left > 1 && `남은 문서 ${left}개`,
  ];
  return (
    <Note
      icon={<StepMark status="running" />}
      actions={
        <>
          {trace}
          <Button size="sm" icon={<Pause />} busy={control.isPending} onClick={() => control.mutate("pause")}>
            멈추기
          </Button>
        </>
      }
      more={
        pages.length > 0 && (
          <ul aria-label="쓰는 글" className="mt-3 flex flex-wrap gap-1.5">
            {pages.map((page) => (
              <li
                key={page.title}
                className={cn(
                  "flex animate-in items-center gap-1.5 rounded-full border border-line px-2.5 py-0.5 text-ink-3 text-xs [&>svg]:size-3.5",
                  page.done && "border-green-line bg-green-soft text-green",
                )}
              >
                {page.done ? <Check /> : <LoaderCircle className="animate-spin" />}
                {page.title}
              </li>
            ))}
          </ul>
        )
      }
    >
      <p className="font-medium">위키로 정리하는 중</p>
      <p role="status" className="text-ink-3 text-xs">
        {now.filter(Boolean).join(" · ")}
      </p>
    </Note>
  );
}

const CHANGES: [WikiChange["change"], string][] = [
  ["created", "새 글"],
  ["updated", "고친 글"],
  ["proposed", "확인할 제안"],
];

/** 무엇을 몇 개 바꿨는지. */
export const changes = (pages: WikiChange[]) =>
  CHANGES.flatMap(([change, label]) => {
    const count = pages.filter((p) => p.change === change).length;
    return count ? `${label} ${count}개` : [];
  }).join(", ");

const ended = (saved: WikiChange[]) => (saved.length ? `. ${changes(saved)}` : "");
