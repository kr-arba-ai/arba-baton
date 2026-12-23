import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Activity, ArrowLeft, BookmarkPlus, Check, CircleAlert, FileQuestion, History, Play, Trash2 } from "lucide-react";
import { type ReactNode, useEffect, useRef, useState } from "react";
import { Link, useNavigate } from "react-router";
import { ApiError, api } from "@/lib/api";
import { ago, modelName, tokens } from "@/lib/format";
import { useSettings, useTitle } from "@/lib/hooks";
import type { RunOptions, Turn } from "@/lib/types";
import { CopyButton } from "@/parts/code";
import { Composer } from "@/parts/composer";
import { ModelMenu } from "@/parts/model";
import { RunDot, StepMark } from "@/parts/status";
import { doing, toolLook } from "@/parts/tools";
import { LEAD, nodeKey } from "@/run/reducer";
import { RunContext, useFollow, useRun } from "@/run/store";
import { isActive, RETRYING } from "@/run/view";
import { Button, IconButton, MenuButton } from "@/ui/button";
import { Empty, Loading, Page, Problem } from "@/ui/display";
import { Menu, MenuItem, useConfirm } from "@/ui/overlay";
import { Cited, Sources } from "./cited";
import { withSources } from "./text";
import { askUrl, pageUrl } from "./urls";
import { useRefresh, useView } from "./view";

/** 지식에 답하고 위키를 정리하는 모델. 고르면 설정에 남는다. */
export function KnowledgeModel() {
  const queries = useQueryClient();
  const { data: settings } = useSettings();
  const save = useMutation({
    mutationFn: api.saveSettings,
    onSuccess: () => queries.invalidateQueries({ queryKey: ["settings"] }),
  });
  if (!settings) return null;
  const { default_model, knowledge_model, knowledge_effort, options } = settings;
  const choose = ({ model, effort }: RunOptions) =>
    save.mutate({ knowledge_model: model === default_model ? "" : model, knowledge_effort: effort });
  return (
    <ModelMenu
      value={{ ...options, model: knowledge_model, effort: knowledge_effort }}
      fallback={default_model}
      onChange={choose}
    />
  );
}

const useAsked = () => useQuery({ queryKey: ["asked"], queryFn: api.asked });

export function AskBox() {
  const [text, setText] = useState("");
  const navigate = useNavigate();
  const queries = useQueryClient();
  const { data: asked = [] } = useAsked();
  const send = useMutation({
    mutationFn: api.ask,
    onSuccess: ({ id }) => {
      queries.invalidateQueries({ queryKey: ["asked"] });
      navigate(askUrl(id));
    },
  });
  return (
    <Composer
      noFiles
      value={text}
      onChange={setText}
      onSubmit={(question) => send.mutateAsync(question)}
      busy={send.isPending}
      label="지식에 묻기"
      placeholder="등록한 문서에 물어보세요. 어느 문서의 어디에 있는지 함께 답합니다"
    >
      <KnowledgeModel />
      {asked.length > 0 && (
        <Menu align="start" className="w-88" trigger={<MenuButton icon={<History />}>지난 물음</MenuButton>}>
          {asked.map((a) => (
            <MenuItem key={a.id} icon={<RunDot status={a.status} />} onSelect={() => navigate(askUrl(a.id))}>
              <span className="flex items-baseline gap-3">
                <span className="min-w-0 flex-1 truncate">{a.title}</span>
                <span className="shrink-0 text-ink-3 text-xs">{ago(a.created_at)}</span>
              </span>
            </MenuItem>
          ))}
        </Menu>
      )}
    </Composer>
  );
}

/** 물음과 답. 이어서 물을 수 있다. */
export function Talk({ id }: { id: string }) {
  const { store, error, refetch } = useFollow(id);
  if (error instanceof ApiError && error.status === 404)
    return (
      <Empty
        icon={<FileQuestion />}
        title="없는 물음입니다"
        action={
          <Button asChild>
            <Link to="/knowledge">지식으로</Link>
          </Button>
        }
      >
        지웠거나 주소가 잘못됐습니다.
      </Empty>
    );
  if (error)
    return (
      <Page>
        <Problem error={error} retry={refetch} />
      </Page>
    );
  if (!store) return <Loading />;
  return (
    <RunContext value={store}>
      <Conversation />
    </RunContext>
  );
}

function Conversation() {
  const run = useRun((s) => s.run);
  const turns = useRun((s) => s.turns);
  const active = useRun(isActive);
  const { openTrace } = useView();
  const [text, setText] = useState("");
  const [confirm, ask] = useConfirm();
  const navigate = useNavigate();
  const queries = useQueryClient();
  const last = useRef<HTMLElement>(null);
  useTitle(`${run.title} · 바톤`);

  const send = useMutation({ mutationFn: (message: string) => api.sendMessage(run.id, message, []) });
  const remove = useMutation({
    mutationFn: () => api.deleteRun(run.id),
    onSuccess: () => {
      queries.invalidateQueries({ queryKey: ["asked"] });
      navigate("/knowledge");
    },
  });
  // 이어서 물으면 새 물음을 맨 위로 올린다. 답을 처음부터 읽게 된다
  useEffect(() => {
    if (turns.length > 1) last.current?.scrollIntoView({ block: "start" });
  }, [turns.length]);

  return (
    <div className="flex h-full flex-col">
      <header className="flex h-14 shrink-0 items-center gap-1.5 border-line border-b bg-surface px-3">
        <Button look="ghost" size="sm" asChild>
          <Link to="/knowledge">
            <ArrowLeft /> 지식
          </Link>
        </Button>
        <h1 className="min-w-0 flex-1 truncate font-semibold">{run.title}</h1>
        <span className="mr-1 text-ink-3 text-xs max-sm:hidden">{modelName(run.model)}</span>
        <IconButton label="모델 호출 기록" onClick={() => openTrace(run.id)}>
          <Activity />
        </IconButton>
        <IconButton
          label="지우기"
          disabled={active}
          onClick={() =>
            ask({
              title: "이 물음을 지울까요?",
              body: "물음과 답을 지웁니다. 위키에 남긴 글은 그대로 있습니다.",
              action: "지우기",
              run: () => remove.mutate(),
            })
          }
        >
          <Trash2 />
        </IconButton>
      </header>
      <div className="min-h-0 flex-1 overflow-y-auto">
        <div className="mx-auto w-full max-w-3xl space-y-10 px-5 py-7">
          {turns.map((turn, i) => (
            <section
              key={turn.n}
              ref={i === turns.length - 1 ? last : undefined}
              className="scroll-mt-5 not-first:last:min-h-[calc(100dvh-13rem)]"
            >
              <h2 className="mb-4 whitespace-pre-wrap font-bold text-xl leading-snug">{turn.message}</h2>
              {turn.report ? <Answer turn={turn} /> : i === turns.length - 1 && <Answering />}
            </section>
          ))}
        </div>
      </div>
      <div className="shrink-0 px-5 pb-4">
        <div className="mx-auto w-full max-w-3xl">
          <Composer
            noFiles
            value={text}
            onChange={setText}
            onSubmit={async (message) => {
              await send.mutateAsync(message);
              setText("");
            }}
            busy={send.isPending}
            disabled={active}
            label="이어서 묻기"
            placeholder={active ? "답을 쓰는 중입니다" : "이어서 묻기"}
          />
        </div>
      </div>
      {confirm}
    </div>
  );
}

function Answer({ turn }: { turn: Turn }) {
  return (
    <div className="space-y-5">
      <div>
        <Cited text={turn.report} sources={turn.sources} />
        <div className="mt-2 -ml-1.5 flex items-center gap-1">
          <CopyButton text={withSources(turn.report, turn.sources)} label="답 복사" size="md" />
          {turn.sources.length > 0 && <Keep turn={turn.n} />}
        </div>
      </div>
      {turn.sources.length > 0 && <Sources sources={turn.sources} />}
    </div>
  );
}

/** 좋은 답은 위키에 남긴다. 다시 묻지 않아도 되고 에이전트도 읽는다. */
function Keep({ turn }: { turn: number }) {
  const runId = useRun((s) => s.run.id);
  const refresh = useRefresh();
  const keep = useMutation({ mutationFn: () => api.keepAnswer(runId, turn), onSuccess: refresh });
  if (keep.data)
    return (
      <Button look="ghost" size="sm" asChild>
        <Link to={pageUrl(keep.data.id)}>
          <Check className="text-green" /> 위키에 남겼습니다. 보기
        </Link>
      </Button>
    );
  return (
    <Button look="ghost" size="sm" icon={<BookmarkPlus />} busy={keep.isPending} onClick={() => keep.mutate()}>
      위키에 남기기
    </Button>
  );
}

/** 답이 나오기 전까지. 하는 일을 한 줄로 보여 주다가 답을 쓰기 시작하면 쓰는 대로 보여 준다. */
function Answering() {
  const { id, status, error } = useRun((s) => s.run);
  const typing = useRun((s) => s.typing[LEAD]);
  const found = useRun((s) => s.found);
  const doingNow = useRun((s) => s.feeds[nodeKey(s.at.turn, s.at.node)]?.at(-1));
  const control = useMutation({ mutationFn: (action: "cancel" | "resume") => api.control(id, action) });

  if (status === "failed" || status === "cancelled" || status === "paused")
    return (
      <div role="status" className="flex items-start gap-3 rounded-xl border border-line bg-surface px-4 py-3.5 text-sm">
        <CircleAlert className={`mt-0.5 size-4.5 shrink-0 ${error ? "text-red" : "text-ink-3"}`} />
        <p className="min-w-0 flex-1 whitespace-pre-line text-ink-2">{error || "답을 쓰다가 멈췄습니다."}</p>
        <Button size="sm" icon={<Play />} busy={control.isPending} onClick={() => control.mutate("resume")}>
          이어서 하기
        </Button>
      </div>
    );
  if (typing?.text) return <Cited text={typing.text} sources={[]} typing />;

  let now: ReactNode = "문서에서 찾는 중";
  if (status === "queued") now = "앞의 물음이 끝나기를 기다리는 중";
  else if (typing?.retrying) now = RETRYING;
  else if (doingNow?.kind === "tool" && doingNow.ok === undefined)
    now = [toolLook(doingNow.name).target(doingNow.args), doing(doingNow.name, doingNow.args)].filter(Boolean).join(" ");
  else if (found) now = `${foundText(found)} 읽고 답을 쓰는 중`;
  return (
    <p role="status" className="flex items-center gap-2.5 text-ink-2 text-sm">
      <StepMark status="running" className="size-4" />
      <span>{now}</span>
      {typing && typing.thinking > 0 && <span className="tabular text-ink-3 text-xs">생각 {tokens(typing.thinking)} 토큰</span>}
      <Button look="ghost" size="sm" disabled={control.isPending} onClick={() => control.mutate("cancel")}>
        그만하기
      </Button>
    </p>
  );
}

function foundText({ passages, pages }: { passages: number; pages: number }) {
  if (!passages && !pages) return "가까운 내용이 없어 문서를 더 찾아";
  return `${[pages && `위키 글 ${pages}개`, passages && `문서 ${passages}군데`].filter(Boolean).join("와 ")}를`;
}
