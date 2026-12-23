import { ArrowUpRight, FileText } from "lucide-react";
import { useCallback, useMemo } from "react";
import type { Source } from "@/lib/types";
import { CiteContext, Markdown } from "@/parts/markdown";
import { Popover } from "@/ui/overlay";
import { key, lastHeading, linkUp, where, whileTyping } from "./text";
import { useView, useWiki } from "./view";

const NUMBER = "tabular shrink-0 rounded-[5px] bg-blue-soft px-[0.42em] py-[0.08em] font-semibold text-blue";

/** 근거 번호와 다른 글의 제목을 누를 수 있는 글. */
export function Cited({ text, sources, typing }: { text: string; sources: Source[]; typing?: boolean }) {
  const { data: wiki } = useWiki();
  const shown = useMemo(() => {
    if (typing) return whileTyping(text);
    const names = new Set(wiki?.pages.flatMap((p) => [p.title, ...p.aliases].map(key)));
    return linkUp(text, new Set(sources.map((s) => s.n)), (title) => names.has(key(title)));
  }, [text, sources, typing, wiki]);
  const cite = useCallback(
    (n: number) => {
      const source = sources.find((s) => s.n === n);
      return source ? <Cite source={source} /> : null;
    },
    [sources],
  );
  return (
    <CiteContext value={cite}>
      <Markdown text={shown} typing={typing} />
    </CiteContext>
  );
}

/** 번호를 누르면 읽던 자리에서 원래 글을 본다. */
function Cite({ source }: { source: Source }) {
  const { openDocument } = useView();
  const { document_id: id, position } = source;
  return (
    <Popover
      className="w-96 max-w-[calc(100vw-2rem)] text-sm"
      trigger={
        // `<button>`은 글자처럼 흐르지 못해서 줄 끝에 오면 번호만 다음 줄로 넘어간다
        <span
          role="button"
          tabIndex={0}
          aria-label={`근거 ${source.n}: ${where(source)}`}
          onKeyDown={(e) => {
            if (e.key !== "Enter" && e.key !== " ") return;
            e.preventDefault();
            e.currentTarget.click();
          }}
          className={`${NUMBER} mx-0.5 align-[0.12em] text-[0.72em] hover:bg-blue hover:text-on-ink data-[state=open]:bg-blue data-[state=open]:text-on-ink`}
        >
          {source.n}
        </span>
      }
    >
      <p className="mb-1.5 font-medium">{where(source)}</p>
      <p className="max-h-60 overflow-y-auto whitespace-pre-wrap text-ink-2">{source.content}</p>
      {id ? (
        <button
          type="button"
          onClick={() => openDocument(id, position)}
          className="mt-3 flex items-center gap-1 font-medium text-blue hover:underline"
        >
          문서에서 보기 <ArrowUpRight className="size-3.5" />
        </button>
      ) : (
        <p className="mt-3 text-ink-3 text-xs">{GONE}</p>
      )}
    </Popover>
  );
}

const GONE = "이 부분은 문서에서 지워지거나 바뀌었습니다";

/** 글 끝에 문서별로 모아 놓은 근거. 누르면 문서의 그 자리가 열린다. */
export function Sources({ sources }: { sources: Source[] }) {
  const { openDocument } = useView();
  const byTitle = Map.groupBy(sources, (s) => s.title);
  return (
    <section aria-label="근거" className="space-y-2.5">
      <h2 className="font-semibold text-sm">근거</h2>
      {[...byTitle].map(([title, rows]) => (
        <div key={title} className="overflow-hidden rounded-lg border border-line bg-surface">
          <p className="flex items-center gap-2 border-line border-b bg-sunken/60 px-3 py-2 font-medium text-sm">
            <FileText className="size-4 shrink-0 text-ink-3" />
            <span className="truncate">{title}</span>
          </p>
          <ol className="p-1">
            {rows.map((s) => (
              <li key={s.n}>
                <button
                  type="button"
                  disabled={!s.document_id}
                  title={s.document_id ? undefined : GONE}
                  onClick={() => s.document_id && openDocument(s.document_id, s.position)}
                  className="flex w-full items-baseline gap-2.5 rounded-md px-2 py-1.5 text-left text-xs enabled:hover:bg-hover disabled:opacity-60"
                >
                  <span className={`${NUMBER} text-2xs`}>{s.n}</span>
                  {s.heading && <span className="max-w-[45%] shrink-0 truncate font-medium">{lastHeading(s.heading)}</span>}
                  <span className="truncate text-ink-3">{s.content.replace(/\s+/g, " ")}</span>
                </button>
              </li>
            ))}
          </ol>
        </div>
      ))}
    </section>
  );
}
