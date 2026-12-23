import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { BookOpen, Brain, CircleAlert, FileText, PenLine, Search, Trash2, Upload } from "lucide-react";
import { type DragEvent, type FormEvent, useRef, useState } from "react";
import { Link } from "react-router";
import { toast } from "sonner";
import { api } from "@/lib/api";
import { cn } from "@/lib/cn";
import { ago, bytes, number } from "@/lib/format";
import { useTitle } from "@/lib/hooks";
import type { KnowledgeDocument } from "@/lib/types";
import { useSettings } from "@/parts/options";
import { Button, IconButton } from "@/ui/button";
import { Badge, Card, Empty, Loading, Page, PageHeader, Problem, Spinner } from "@/ui/display";
import { Field, Input, Segmented, Textarea } from "@/ui/form";
import { Dialog, useConfirm } from "@/ui/overlay";

const ACCEPT = ".md,.txt,.pdf,.html,.csv,.json,.yaml,.yml,.py,.ts,.tsx,.js,.java,.go,.rs,.sql,.sh,.ps1";

export function Component() {
  useTitle("지식 · 바톤");
  const [tab, setTab] = useState<"documents" | "memories">("documents");
  return (
    <Page>
      <PageHeader title="지식" description="에이전트가 일하면서 찾아보는 문서와, 다음 작업에서도 떠올리는 기억입니다.">
        <Segmented
          label="볼 것"
          value={tab}
          onChange={setTab}
          choices={[
            { value: "documents", label: "문서" },
            { value: "memories", label: "기억" },
          ]}
        />
      </PageHeader>
      {tab === "documents" ? <Documents /> : <Memories />}
    </Page>
  );
}

function Documents() {
  const queries = useQueryClient();
  const [question, setQuestion] = useState("");
  const [writing, setWriting] = useState(false);
  const [over, setOver] = useState(false);
  const picker = useRef<HTMLInputElement>(null);
  const { data: settings } = useSettings();
  const {
    data: documents,
    error,
    refetch,
  } = useQuery({
    queryKey: ["documents"],
    queryFn: api.documents,
    refetchInterval: (query) => (query.state.data?.some((d) => d.status === "indexing") ? 1200 : false),
  });
  const upload = useMutation({
    mutationFn: api.uploadDocuments,
    onSuccess: (added) => {
      queries.invalidateQueries({ queryKey: ["documents"] });
      const same = added.filter((d) => !d.created);
      if (same.length) toast.info(`이미 있는 문서입니다: ${same.map((d) => d.title).join(", ")}`);
    },
  });
  const onDrop = (event: DragEvent) => {
    event.preventDefault();
    setOver(false);
    if (event.dataTransfer.files.length) upload.mutate([...event.dataTransfer.files]);
  };
  return (
    // biome-ignore lint/a11y/noStaticElementInteractions: 끌어다 놓기는 '파일 올리기' 단추의 다른 방법일 뿐이다
    <div
      onDragOver={(e) => {
        e.preventDefault();
        setOver(true);
      }}
      onDragLeave={(e) => !e.currentTarget.contains(e.relatedTarget as Node) && setOver(false)}
      onDrop={onDrop}
    >
      <SearchBox question={question} onAsk={setQuestion} />
      {question ? (
        <Results question={question} />
      ) : (
        <>
          <div className="mb-3 flex flex-wrap items-center gap-2">
            <Button look="primary" icon={<Upload />} busy={upload.isPending} onClick={() => picker.current?.click()}>
              파일 올리기
            </Button>
            <Button icon={<PenLine />} onClick={() => setWriting(true)}>
              직접 적기
            </Button>
            <input
              ref={picker}
              type="file"
              multiple
              accept={ACCEPT}
              className="hidden"
              aria-label="올릴 파일"
              onChange={(e) => {
                if (e.target.files?.length) upload.mutate([...e.target.files]);
                e.target.value = "";
              }}
            />
            <span className="ml-1 text-ink-3 text-xs">
              글, 마크다운, 코드, PDF. 한국어 형태소 검색(BM25)
              {settings?.about.vector &&
                settings.about.embedding_model &&
                ` + 뜻으로 찾기(pgvector, ${settings.about.embedding_model})`}
            </span>
          </div>
          {error && <Problem error={error} retry={refetch} />}
          {!documents && !error && <Loading />}
          {documents && (
            <Card className={cn("overflow-hidden", over && "border-blue ring-3 ring-blue/15")}>
              {documents.length ? (
                <ul className="divide-y divide-line">
                  {documents.map((d) => (
                    <DocumentLine key={d.id} document={d} />
                  ))}
                </ul>
              ) : (
                <Empty icon={<BookOpen />} title={over ? "여기에 놓으세요" : "등록한 문서가 없습니다"}>
                  사내 규칙, 제품 설명서, 회의록처럼 에이전트가 알아야 하는 문서를 끌어다 놓으세요.
                </Empty>
              )}
            </Card>
          )}
        </>
      )}
      {writing && <WriteDialog onClose={() => setWriting(false)} />}
    </div>
  );
}

/** 에이전트의 `search_knowledge`와 같은 검색. 문서를 넣고 나서 잘 찾아지는지 바로 확인할 수 있다. */
function SearchBox({ question, onAsk }: { question: string; onAsk: (question: string) => void }) {
  const [text, setText] = useState(question);
  return (
    <form
      className="mb-6 flex gap-2"
      onSubmit={(e: FormEvent) => {
        e.preventDefault();
        onAsk(text.trim());
      }}
    >
      <div className="relative min-w-0 flex-1">
        <Search className="absolute top-1/2 left-3 size-4 -translate-y-1/2 text-ink-3" />
        <Input
          type="search"
          aria-label="문서에서 찾기"
          placeholder="에이전트가 찾듯이 찾아보기. 예: 휴가는 며칠 전에 신청해?"
          value={text}
          onChange={(e) => {
            setText(e.target.value);
            if (!e.target.value) onAsk("");
          }}
          className="pl-9"
        />
      </div>
      <Button type="submit" disabled={!text.trim()}>
        찾기
      </Button>
    </form>
  );
}

function Results({ question }: { question: string }) {
  const { data, error } = useQuery({ queryKey: ["search", question], queryFn: () => api.searchDocuments(question) });
  if (error) return <Problem error={error} />;
  if (!data) return <Loading />;
  if (!data.length)
    return (
      <Card>
        <Empty icon={<Search />} title="찾은 것이 없습니다">
          등록한 문서에 관련된 내용이 없습니다.
        </Empty>
      </Card>
    );
  return (
    <ol className="space-y-3">
      {data.map((found, i) => (
        <li key={found.id}>
          <Card className="p-4">
            <p className="mb-1.5 flex items-center gap-2 text-sm">
              <span className="tabular flex size-5 shrink-0 items-center justify-center rounded-full bg-sunken text-ink-3 text-xs">
                {i + 1}
              </span>
              <span className="truncate font-medium">{found.title}</span>
              {found.heading && <span className="truncate text-ink-3 text-xs">{found.heading}</span>}
            </p>
            <p className="line-clamp-6 whitespace-pre-line text-ink-2 text-sm">{found.content}</p>
          </Card>
        </li>
      ))}
    </ol>
  );
}

function DocumentLine({ document }: { document: KnowledgeDocument }) {
  const queries = useQueryClient();
  const [open, setOpen] = useState(false);
  const [confirm, ask] = useConfirm();
  const remove = useMutation({
    mutationFn: () => api.deleteDocument(document.id),
    onSuccess: () => queries.invalidateQueries({ queryKey: ["documents"] }),
  });
  return (
    <li className="flex items-center gap-3 px-4 py-2.5 hover:bg-hover">
      <FileText className="size-4.5 shrink-0 text-ink-3" />
      <button
        type="button"
        disabled={document.status !== "ready"}
        onClick={() => setOpen(true)}
        className="min-w-0 flex-1 text-left enabled:hover:underline"
      >
        <span className="block truncate font-medium text-sm">{document.title}</span>
        {document.error && <span className="block text-red text-xs">{document.error}</span>}
      </button>
      {document.status === "indexing" && (
        <Badge tone="blue">
          <Spinner className="!size-3 text-blue" /> 읽는 중
        </Badge>
      )}
      {document.status === "failed" && (
        <Badge tone="red">
          <CircleAlert /> 실패
        </Badge>
      )}
      <span className="tabular hidden shrink-0 text-ink-3 text-xs sm:block">
        {[document.chunk_count > 0 && `${document.chunk_count}조각`, bytes(document.size), ago(document.created_at)]
          .filter(Boolean)
          .join(" · ")}
      </span>
      <IconButton
        size="sm"
        label="지우기"
        onClick={() =>
          ask({
            title: "문서를 지울까요?",
            body: `‘${document.title}’ 을 지식에서 지웁니다. 에이전트가 더는 찾을 수 없습니다. 원래 파일은 그대로 있습니다.`,
            action: "지우기",
            run: () => remove.mutate(),
          })
        }
      >
        <Trash2 />
      </IconButton>
      {open && <Chunks document={document} onClose={() => setOpen(false)} />}
      {confirm}
    </li>
  );
}

/** 문서를 어떻게 나눴는지. 엉뚱한 답이 나올 때 조각이 잘못 나뉘었는지 볼 수 있다. */
function Chunks({ document, onClose }: { document: KnowledgeDocument; onClose: () => void }) {
  const { data, error } = useQuery({ queryKey: ["chunks", document.id], queryFn: () => api.chunks(document.id) });
  return (
    <Dialog
      open
      wide
      onClose={onClose}
      title={document.title}
      description={`제목을 기준으로 ${document.chunk_count}조각으로 나눴습니다. 에이전트는 문서 전체가 아니라 물음에 맞는 조각만 읽습니다.`}
    >
      {error && <Problem error={error} />}
      {!data && !error && <Loading />}
      <ol className="space-y-3">
        {data?.map((chunk) => (
          <li key={chunk.id} className="rounded-lg border border-line p-4">
            <p className="mb-1.5 flex justify-between gap-3 text-ink-3 text-xs">
              <span className="truncate">
                {chunk.position + 1}. {chunk.heading}
              </span>
              <span className="tabular shrink-0">{number(chunk.token_count)} 토큰</span>
            </p>
            <p className="whitespace-pre-wrap text-sm">{chunk.content}</p>
          </li>
        ))}
      </ol>
    </Dialog>
  );
}

function WriteDialog({ onClose }: { onClose: () => void }) {
  const queries = useQueryClient();
  const [title, setTitle] = useState("");
  const [text, setText] = useState("");
  const save = useMutation({
    mutationFn: () => api.writeDocument(title.trim(), text),
    onSuccess: () => {
      queries.invalidateQueries({ queryKey: ["documents"] });
      onClose();
    },
  });
  return (
    <Dialog
      open
      wide
      onClose={onClose}
      title="문서 적기"
      footer={
        <>
          <Button look="ghost" onClick={onClose}>
            그만두기
          </Button>
          <Button look="primary" busy={save.isPending} disabled={!title.trim() || !text.trim()} onClick={() => save.mutate()}>
            등록
          </Button>
        </>
      }
    >
      <div className="space-y-4">
        <Field label="제목">
          <Input autoFocus value={title} onChange={(e) => setTitle(e.target.value)} />
        </Field>
        <Field label="내용" hint="마크다운을 쓸 수 있습니다. 제목(#)마다 나눠 두면 더 잘 찾습니다.">
          <Textarea value={text} onChange={(e) => setText(e.target.value)} className="min-h-64" />
        </Field>
      </div>
    </Dialog>
  );
}

function Memories() {
  const queries = useQueryClient();
  const { data, error, refetch } = useQuery({ queryKey: ["memories"], queryFn: api.memories });
  const remove = useMutation({
    mutationFn: api.deleteMemory,
    onSuccess: () => queries.invalidateQueries({ queryKey: ["memories"] }),
  });
  if (error) return <Problem error={error} retry={refetch} />;
  if (!data) return <Loading />;
  return (
    <Card className="overflow-hidden">
      {data.length ? (
        <ul className="divide-y divide-line">
          {data.map((memory) => (
            <li key={memory.id} className="flex items-start gap-3 px-4 py-3">
              <Brain className="mt-0.5 size-4.5 shrink-0 text-violet" />
              <div className="min-w-0 flex-1">
                <p className="text-sm">{memory.text}</p>
                <p className="mt-0.5 text-ink-3 text-xs">
                  {memory.run_id && (
                    <>
                      <Link to={`/runs/${memory.run_id}`} className="hover:underline">
                        기억하게 된 작업
                      </Link>
                      {" · "}
                    </>
                  )}
                  {ago(memory.at)}
                </p>
              </div>
              <IconButton size="sm" label="잊기" disabled={remove.isPending} onClick={() => remove.mutate(memory.id)}>
                <Trash2 />
              </IconButton>
            </li>
          ))}
        </ul>
      ) : (
        <Empty icon={<Brain />} title="기억해 둔 것이 없습니다">
          “앞으로는 표로 정리해 줘”처럼 계속 지켜야 할 것을 말하면 에이전트가 적어 두고, 다음 작업을 계획할 때 떠올립니다.
        </Empty>
      )}
    </Card>
  );
}
