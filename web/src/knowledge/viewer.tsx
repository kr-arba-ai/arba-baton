import { useQuery } from "@tanstack/react-query";
import { ExternalLink, FileX } from "lucide-react";
import { useEffect, useRef } from "react";
import { api } from "@/lib/api";
import { cn } from "@/lib/cn";
import { number } from "@/lib/format";
import type { Chunk } from "@/lib/types";
import { Markdown } from "@/parts/markdown";
import { Empty, Loading, Problem } from "@/ui/display";
import { Dialog } from "@/ui/overlay";
import { useDocuments } from "./view";

/** 등록한 문서. 근거를 눌러 왔으면 그 자리를 펼쳐 표시한다. 나눈 조각 그대로 보여 주므로 잘못 나뉜 곳도 여기서 찾는다. */
export function Viewer({ id, position, onClose }: { id: string; position: number | null; onClose: () => void }) {
  const { data: documents } = useDocuments();
  const { data: chunks, error } = useQuery({ queryKey: ["chunks", id], queryFn: () => api.chunks(id) });
  const document = documents?.find((d) => d.id === id);
  const markdown = document && (document.media_type.includes("markdown") || /\.(md|markdown)$/i.test(document.title));
  return (
    <Dialog
      open
      wide
      onClose={onClose}
      title={document?.title ?? "문서"}
      description={
        document && (
          <>
            {document.chunk_count}조각으로 나눴습니다. 에이전트와 모델은 문서 전체가 아니라 물음에 맞는 조각만 읽습니다.
            {document.source && (
              <a
                href={document.source}
                target="_blank"
                rel="noreferrer"
                className="ml-2 inline-flex items-center gap-1 text-blue hover:underline"
              >
                원래 페이지 열기 <ExternalLink className="size-3.5" />
              </a>
            )}
          </>
        )
      }
    >
      {error && <Problem error={error} />}
      {!chunks && !error && <Loading />}
      {chunks?.length === 0 && (
        <Empty icon={<FileX />} title="내용이 없는 문서입니다">
          지웠거나 아직 읽지 못한 문서입니다.
        </Empty>
      )}
      <ol className="space-y-3">
        {chunks?.map((chunk) => (
          <Passage key={chunk.id} chunk={chunk} here={chunk.position === position} markdown={markdown} />
        ))}
      </ol>
    </Dialog>
  );
}

function Passage({ chunk, here, markdown }: { chunk: Chunk; here: boolean; markdown?: boolean }) {
  const line = useRef<HTMLLIElement>(null);
  useEffect(() => {
    if (here) line.current?.scrollIntoView({ block: "center" });
  }, [here]);
  return (
    <li
      ref={line}
      aria-current={here || undefined}
      className={cn("rounded-lg border border-line px-4 py-3", here && "border-blue bg-blue-soft/40 ring-3 ring-blue/15")}
    >
      <p className="mb-1.5 flex justify-between gap-3 text-ink-3 text-xs">
        <span className="truncate">
          {chunk.position + 1}. {chunk.heading}
        </span>
        <span className="tabular shrink-0">{number(chunk.token_count)} 토큰</span>
      </p>
      {markdown ? (
        <Markdown text={chunk.content} className="text-sm" />
      ) : (
        <p className="whitespace-pre-wrap text-sm">{chunk.content}</p>
      )}
    </li>
  );
}
