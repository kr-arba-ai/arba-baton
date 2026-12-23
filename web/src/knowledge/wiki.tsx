import { ChevronRight, CircleAlert, Download, FilePlus2, LibraryBig, Search, Sparkles } from "lucide-react";
import { useMemo, useState } from "react";
import { Link } from "react-router";
import { cn } from "@/lib/cn";
import { ago, dateTime } from "@/lib/format";
import type { Wiki, WikiKind, WikiRow, WikiTrouble } from "@/lib/types";
import { Inline } from "@/parts/markdown";
import { Button } from "@/ui/button";
import { Card, Empty, Loading, Problem } from "@/ui/display";
import { Input } from "@/ui/form";
import { BuildButton, changes } from "./build";
import { NewPage } from "./editor";
import { KINDS } from "./kinds";
import { key } from "./text";
import { pageUrl, tabUrl } from "./urls";
import { unfiled, useDocuments, useWiki } from "./view";

export function WikiHome() {
  const { data: wiki, error, refetch } = useWiki();
  if (error) return <Problem error={error} retry={refetch} />;
  if (!wiki) return <Loading />;
  return wiki.pages.length ? <Index wiki={wiki} /> : <Start building={wiki.run?.status} />;
}

/** 글이 하나도 없을 때. 무엇이 생기는지 알려 주고 바로 시작하게 한다. */
function Start({ building }: { building?: string }) {
  const { data: documents } = useDocuments();
  const left = unfiled(documents);
  if (building && !["done", "cancelled"].includes(building)) return null; // 위에 진행이 보인다
  return (
    <Card>
      <Empty
        icon={<LibraryBig />}
        title={left.length ? `문서 ${left.length}개를 위키로 정리해 볼까요?` : "정리한 글이 없습니다"}
        action={
          left.length > 0 ? (
            <div className="flex flex-wrap items-center justify-center gap-1">
              <BuildButton documents={left}>위키로 정리하기</BuildButton>
            </div>
          ) : (
            <Button asChild>
              <Link to={tabUrl("documents")}>문서 등록하러 가기</Link>
            </Button>
          )
        }
      >
        모델이 문서를 읽고 주제마다 글 하나로 정리합니다. 여러 문서에 흩어진 내용이 한 글에 모이고, 문장마다 원래 문서의 어디에서
        왔는지 번호가 붙습니다. 문서를 더하면 있는 글에 이어서 고칩니다.
      </Empty>
    </Card>
  );
}

const ORDER = Object.keys(KINDS) as WikiKind[];

function Index({ wiki }: { wiki: Wiki }) {
  const [word, setWord] = useState("");
  const [writing, setWriting] = useState(false);
  const groups = useMemo(() => {
    const wanted = key(word);
    const shown = wiki.pages.filter((p) => [p.title, p.summary, ...p.aliases].some((text) => key(text).includes(wanted)));
    return ORDER.map((kind) => ({ kind, pages: shown.filter((p) => p.kind === kind) })).filter((g) => g.pages.length);
  }, [wiki.pages, word]);
  return (
    <div className="space-y-7">
      <div className="flex flex-wrap items-center gap-2">
        <div className="relative min-w-40 flex-1">
          <Search className="absolute top-1/2 left-3 size-4 -translate-y-1/2 text-ink-3" />
          <Input
            type="search"
            aria-label="글 찾기"
            placeholder="글 찾기"
            value={word}
            onChange={(e) => setWord(e.target.value)}
            className="pl-9"
          />
        </div>
        <Button icon={<FilePlus2 />} onClick={() => setWriting(true)}>
          글 쓰기
        </Button>
        <Button asChild>
          <a href="/api/wiki/export" download aria-label="내려받기" title="글마다 마크다운 파일 하나. Obsidian에서도 열립니다">
            <Download /> <span className="max-sm:hidden">내려받기</span>
          </a>
        </Button>
      </div>
      {!word && wiki.troubles.length > 0 && <Troubles troubles={wiki.troubles} />}
      {groups.map(({ kind, pages }) => (
        <Group key={kind} kind={kind} pages={pages} />
      ))}
      {!groups.length && <p className="py-8 text-center text-ink-3 text-sm">찾는 글이 없습니다</p>}
      {!word && wiki.log.length > 0 && <Log log={wiki.log} />}
      {writing && <NewPage onClose={() => setWriting(false)} />}
    </div>
  );
}

function Group({ kind, pages }: { kind: WikiKind; pages: WikiRow[] }) {
  const { label, icon: Icon, look } = KINDS[kind];
  return (
    <section>
      <h2 className="mb-2.5 flex items-center gap-2 font-semibold text-sm">
        <span className={cn("flex size-6 items-center justify-center rounded-[7px] [&_svg]:size-3.5", look)}>
          <Icon />
        </span>
        {label} <span className="tabular font-normal text-ink-3">{pages.length}</span>
      </h2>
      <ul className="grid gap-2.5 sm:grid-cols-2">
        {pages.map((page) => (
          <li key={page.id}>
            <Link
              to={pageUrl(page.title)}
              className="block h-full rounded-xl border border-line bg-surface px-4 py-3 shadow-card transition-colors hover:border-line-strong hover:bg-hover"
            >
              <span className="flex items-center gap-2 font-medium">
                <span className="min-w-0 truncate">{page.title}</span>
                {page.proposed && <Sparkles aria-label="새 내용을 제안함" className="size-3.5 shrink-0 text-amber" />}
              </span>
              <span className="mt-0.5 line-clamp-2 text-ink-2 text-sm">
                <Inline text={page.summary} />
              </span>
            </Link>
          </li>
        ))}
      </ul>
    </section>
  );
}

const FEW = 3;

/** 사람이 봐야 할 것들. 서버가 코드로 찾는다. */
function Troubles({ troubles }: { troubles: WikiTrouble[] }) {
  const [all, setAll] = useState(false);
  return (
    <section>
      <h2 className="mb-2.5 flex items-center gap-2 font-semibold text-sm">
        <span className="flex size-6 items-center justify-center rounded-[7px] bg-amber-soft text-amber [&_svg]:size-3.5">
          <CircleAlert />
        </span>
        살펴볼 것 <span className="tabular font-normal text-ink-3">{troubles.length}</span>
      </h2>
      <Card className="overflow-hidden">
        <ul className="divide-y divide-line">
          {(all ? troubles : troubles.slice(0, FEW)).map((t) => (
            <li key={`${t.page_id}-${t.kind}`}>
              <Link to={pageUrl(t.title)} className="flex items-center gap-3 px-4 py-2.5 text-sm hover:bg-hover">
                <span className="max-w-[40%] shrink-0 truncate font-medium">{t.title}</span>
                <span className="min-w-0 flex-1 truncate text-ink-2">{t.text}</span>
                <ChevronRight className="size-4 shrink-0 text-ink-3" />
              </Link>
            </li>
          ))}
        </ul>
        {troubles.length > FEW && (
          <button
            type="button"
            onClick={() => setAll(!all)}
            className="w-full border-line border-t px-4 py-2 text-center text-ink-3 text-xs hover:bg-hover hover:text-ink"
          >
            {all ? "접기" : `${troubles.length - FEW}개 더 보기`}
          </button>
        )}
      </Card>
    </section>
  );
}

/** 문서를 반영할 때마다 어떤 글이 바뀌었는지. */
const Log = ({ log }: { log: Wiki["log"] }) => (
  <section>
    <h2 className="mb-2.5 font-semibold text-sm">최근에 바뀐 것</h2>
    <Card className="divide-y divide-line overflow-hidden">
      {log.slice(0, 5).map((entry) => (
        <details key={entry.id} className="group">
          <summary className="flex list-none items-center gap-3 px-4 py-2.5 text-sm hover:bg-hover">
            <ChevronRight className="size-4 shrink-0 text-ink-3 transition-transform group-open:rotate-90" />
            <span className="min-w-0 flex-1 truncate">{entry.title}</span>
            <span className="shrink-0 text-ink-3 text-xs">{changes(entry.pages) || "바뀐 글 없음"}</span>
            <time
              dateTime={entry.created_at}
              title={dateTime(entry.created_at)}
              className="w-16 shrink-0 text-right text-ink-3 text-xs"
            >
              {ago(entry.created_at)}
            </time>
          </summary>
          <ul className="flex flex-wrap gap-x-4 gap-y-1 px-4 pb-3 pl-11 text-sm">
            {entry.pages.map((page) => (
              <li key={page.id}>
                <Link to={pageUrl(page.title)} className="text-blue hover:underline">
                  {page.title}
                </Link>
              </li>
            ))}
          </ul>
        </details>
      ))}
    </Card>
  </section>
);
