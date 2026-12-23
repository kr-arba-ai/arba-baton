import { useMutation, useQuery } from "@tanstack/react-query";
import { ArrowLeft, Copy, Ellipsis, FileQuestion, History, PenLine, RotateCcw, Sparkles, Trash2 } from "lucide-react";
import { useRef, useState } from "react";
import { Link, useNavigate } from "react-router";
import { toast } from "sonner";
import { api } from "@/lib/api";
import { cn } from "@/lib/cn";
import { ago, dateTime } from "@/lib/format";
import { useTitle } from "@/lib/hooks";
import type { WikiPage, WikiRef, WikiText } from "@/lib/types";
import { Inline } from "@/parts/markdown";
import { Button, IconButton } from "@/ui/button";
import { Empty, Loading, Page, Problem } from "@/ui/display";
import { Dialog, Menu, MenuItem, useConfirm } from "@/ui/overlay";
import { Cited, Sources } from "./cited";
import { Difference } from "./difference";
import { PageForm } from "./editor";
import { KINDS } from "./kinds";
import { headings, key, numbersIn, withSources } from "./text";
import { pageUrl, tabUrl } from "./urls";
import { useRefresh, useWiki } from "./view";

/** 글 하나. 주소에는 제목이나 id가 있다. 제목을 바꿔도 옛 제목이 다른 이름으로 남아 옛 링크가 이어진다. */
export function PageView({ name }: { name: string }) {
  const { data: wiki, error } = useWiki();
  const wanted = key(name);
  const row =
    wiki?.pages.find((p) => p.id === name || key(p.title) === wanted) ??
    wiki?.pages.find((p) => p.aliases.some((alias) => key(alias) === wanted));
  const page = useQuery({
    queryKey: ["wiki-page", row?.id],
    queryFn: () => api.wikiPage(row?.id ?? ""),
    enabled: row !== undefined,
  });
  const problem = error ?? page.error;
  if (problem)
    return (
      <Page>
        <Problem error={problem} retry={page.refetch} />
      </Page>
    );
  if (wiki && !row)
    return (
      <Empty
        icon={<FileQuestion />}
        title="없는 글입니다"
        action={
          <Button asChild>
            <Link to={tabUrl("wiki")}>위키로</Link>
          </Button>
        }
      >
        ‘{name}’이라는 글이 없습니다. 지웠거나 이름이 바뀌었습니다.
      </Empty>
    );
  return page.data ? <Reader page={page.data} /> : <Loading />;
}

function Reader({ page }: { page: WikiPage }) {
  const [open, setOpen] = useState<"edit" | "history" | null>(null);
  const [confirm, ask] = useConfirm();
  const navigate = useNavigate();
  const refresh = useRefresh();
  const body = useRef<HTMLDivElement>(null);
  useTitle(`${page.title} · 바톤`);

  const save = useMutation({
    mutationFn: (text: WikiText) => api.savePage(page.id, page.version, text),
    onSuccess: async () => {
      await refresh();
      setOpen(null);
    },
  });
  const remove = useMutation({
    mutationFn: () => api.deletePage(page.id),
    onSuccess: () => {
      navigate(tabUrl("wiki"));
      return refresh();
    },
  });
  const { label, icon: Icon, look } = KINDS[page.kind];
  const used = numbersIn(page.body);
  const sources = page.sources.filter((s) => used.has(s.n));
  const documents = new Set(sources.map((s) => s.title)).size;
  const toc = headings(page.body);
  const near = [...new Map([...page.links, ...page.backlinks].map((p) => [p.id, p])).values()];
  const copy = async () => {
    await navigator.clipboard.writeText(`# ${page.title}\n\n${withSources(page.body, sources)}`);
    toast.success("마크다운으로 복사했습니다");
  };

  return (
    <Page>
      <div className="mb-5 flex items-center gap-1">
        <Button look="ghost" size="sm" className="-ml-2.5" asChild>
          <Link to={tabUrl("wiki")}>
            <ArrowLeft /> 위키
          </Link>
        </Button>
        <span className="flex-1" />
        <Button size="sm" icon={<PenLine />} onClick={() => setOpen("edit")}>
          고치기
        </Button>
        <IconButton label="지난 판" onClick={() => setOpen("history")}>
          <History />
        </IconButton>
        <Menu
          trigger={
            <IconButton label="더 보기">
              <Ellipsis />
            </IconButton>
          }
        >
          <MenuItem icon={<Copy />} onSelect={copy}>
            마크다운으로 복사
          </MenuItem>
          <MenuItem
            danger
            icon={<Trash2 />}
            onSelect={() =>
              ask({
                title: "글을 지울까요?",
                body: `‘${page.title}’과 그 지난 판을 모두 지웁니다. 되돌릴 수 없습니다. 등록한 문서는 그대로 있습니다.`,
                action: "지우기",
                run: () => remove.mutate(),
              })
            }
          >
            지우기
          </MenuItem>
        </Menu>
      </div>

      <div className="grid gap-x-12 gap-y-8 lg:grid-cols-[minmax(0,1fr)_13rem]">
        <article className="min-w-0">
          <header className="mb-7 border-line border-b pb-5">
            <p
              className={cn(
                "mb-2 inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 font-medium text-xs [&_svg]:size-3.5",
                look,
              )}
            >
              <Icon /> {label}
            </p>
            <h1 className="font-bold text-2xl tracking-tight">{page.title}</h1>
            {page.summary && (
              <p className="mt-1.5 text-ink-2">
                <Inline text={page.summary} />
              </p>
            )}
            <p className="mt-2.5 text-ink-3 text-xs">
              {[
                `${page.version}판`,
                <time key="at" dateTime={page.updated_at} title={dateTime(page.updated_at)}>
                  {ago(page.updated_at)}
                </time>,
                documents > 0 && `문서 ${documents}개에서 정리`,
                page.edited && page.kind !== "answer" && "직접 고친 글",
                page.aliases.length > 0 && `다른 이름: ${page.aliases.join(", ")}`,
              ]
                .filter(Boolean)
                .flatMap((part, i) => (i ? [" · ", part] : [part]))}
            </p>
          </header>
          {page.proposal && <Proposal page={page} proposal={page.proposal} />}
          <div ref={body}>
            <Cited text={page.body} sources={page.sources} />
          </div>
          {sources.length > 0 && (
            <div className="mt-10">
              <Sources sources={sources} />
            </div>
          )}
        </article>
        <aside className="space-y-7 text-sm lg:sticky lg:top-0 lg:self-start">
          {toc.length > 2 && (
            <nav aria-label="목차" className="max-lg:hidden">
              <h2 className="mb-2 font-semibold text-ink-3 text-xs">목차</h2>
              <ul className="space-y-1">
                {toc.map(({ level, text }, i) => (
                  <li key={i} className={level > 2 ? "pl-3" : undefined}>
                    <button
                      type="button"
                      onClick={() => body.current?.querySelectorAll("h2, h3")[i]?.scrollIntoView({ block: "start" })}
                      className="text-left text-ink-2 hover:text-ink hover:underline"
                    >
                      {text}
                    </button>
                  </li>
                ))}
              </ul>
            </nav>
          )}
          {near.length > 0 && <Near pages={near} />}
        </aside>
      </div>

      {open === "edit" && (
        <PageForm
          name="글 고치기"
          start={textOf(page)}
          busy={save.isPending}
          onSave={save.mutate}
          onClose={() => setOpen(null)}
        />
      )}
      {open === "history" && <Past page={page} onClose={() => setOpen(null)} />}
      {confirm}
    </Page>
  );
}

const textOf = ({ title, kind, summary, aliases, body }: WikiText): WikiText => ({ title, kind, summary, aliases, body });

/** 이 글이 잇는 글과 이 글을 잇는 글. */
const Near = ({ pages }: { pages: WikiRef[] }) => (
  <nav aria-label="이어진 글">
    <h2 className="mb-2 font-semibold text-ink-3 text-xs">이어진 글</h2>
    <ul className="space-y-1.5">
      {pages.map((p) => {
        const Icon = KINDS[p.kind].icon;
        return (
          <li key={p.id}>
            <Link
              to={pageUrl(p.title)}
              title={p.summary}
              className="flex items-start gap-2 text-ink-2 hover:text-ink hover:underline"
            >
              <Icon className="mt-1 size-3.5 shrink-0 text-ink-3" />
              {p.title}
            </Link>
          </li>
        );
      })}
    </ul>
  </nav>
);

/** 사람이 고친 글은 모델이 덮어쓰지 않는다. 무엇이 달라지는지 보고 고른다. */
function Proposal({ page, proposal }: { page: WikiPage; proposal: NonNullable<WikiPage["proposal"]> }) {
  const refresh = useRefresh();
  const decide = useMutation({ mutationFn: (accept: boolean) => api.decideProposal(page.id, accept), onSettled: refresh });
  return (
    <section aria-label="제안" className="mb-8 rounded-xl border border-amber-line bg-amber-soft p-4">
      <div className="mb-3 flex flex-wrap items-center gap-x-3 gap-y-2">
        <Sparkles className="size-4.5 shrink-0 text-amber" />
        <div className="min-w-0 flex-1 basis-60 text-sm">
          <p className="font-medium">모델이 새 내용을 제안했습니다</p>
          <p className="text-ink-2 text-xs">{proposal.reason}. 직접 고친 글이라 덮어쓰지 않았습니다.</p>
        </div>
        <Button size="sm" look="ghost" disabled={decide.isPending} onClick={() => decide.mutate(false)}>
          버리기
        </Button>
        <Button size="sm" look="primary" disabled={decide.isPending} onClick={() => decide.mutate(true)}>
          받아들이기
        </Button>
      </div>
      <div className="max-h-96 overflow-y-auto">
        <Difference before={page} after={proposal} />
      </div>
    </section>
  );
}

/** 판마다 무엇이 바뀌었는지 보고, 원하면 그 판으로 되돌린다. */
function Past({ page, onClose }: { page: WikiPage; onClose: () => void }) {
  const [version, setVersion] = useState(page.version);
  const refresh = useRefresh();
  const revision = (n: number) => ({
    queryKey: ["wiki-revision", page.id, n],
    queryFn: () => api.revision(page.id, n),
    staleTime: Number.POSITIVE_INFINITY, // 지난 판은 바뀌지 않는다
    enabled: n > 0,
  });
  const after = useQuery(revision(version));
  const before = useQuery(revision(version - 1));
  const restore = useMutation({
    mutationFn: () => api.restorePage(page.id, version),
    onSuccess: async () => {
      await refresh();
      toast.success(`${version}판으로 되돌렸습니다`);
      onClose();
    },
  });
  const error = after.error ?? before.error;
  return (
    <Dialog
      open
      wide
      onClose={onClose}
      title="지난 판"
      description="판마다 그 앞의 판에서 무엇이 바뀌었는지 보여 줍니다."
      footer={
        version < page.version && (
          <Button icon={<RotateCcw />} busy={restore.isPending} onClick={() => restore.mutate()}>
            {version}판으로 되돌리기
          </Button>
        )
      }
    >
      <div className="grid gap-5 sm:grid-cols-[13rem_minmax(0,1fr)]">
        <ul className="space-y-0.5 max-sm:max-h-44 max-sm:overflow-y-auto">
          {page.revisions.map((r) => (
            <li key={r.version}>
              <button
                type="button"
                aria-pressed={r.version === version}
                onClick={() => setVersion(r.version)}
                className={cn(
                  "w-full rounded-md px-3 py-2 text-left text-sm hover:bg-hover",
                  r.version === version && "bg-sunken",
                )}
              >
                <span className="flex items-baseline justify-between gap-2">
                  <span className="font-medium">
                    {r.version}판{r.version === page.version && " (지금)"}
                  </span>
                  <span className="text-ink-3 text-xs">{ago(r.created_at)}</span>
                </span>
                <span className="block truncate text-ink-3 text-xs" title={r.reason}>
                  {r.reason}
                </span>
              </button>
            </li>
          ))}
        </ul>
        <div className="min-w-0">
          {error && <Problem error={error} />}
          {!error && after.data && (version === 1 || before.data) ? (
            <Difference before={before.data ?? null} after={after.data} />
          ) : (
            !error && <Loading />
          )}
        </div>
      </div>
    </Dialog>
  );
}
