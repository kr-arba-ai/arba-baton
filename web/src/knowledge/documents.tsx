import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  BookOpen,
  CircleAlert,
  Ellipsis,
  ExternalLink,
  FileText,
  Globe,
  LibraryBig,
  PenLine,
  Search,
  Trash2,
  Upload,
} from "lucide-react";
import { type DragEvent, type FormEvent, useRef, useState } from "react";
import { Link } from "react-router";
import { toast } from "sonner";
import { api } from "@/lib/api";
import { cn } from "@/lib/cn";
import { ago, bytes } from "@/lib/format";
import type { AddedDocument, KnowledgeDocument } from "@/lib/types";
import { Inline } from "@/parts/markdown";
import { Button, IconButton } from "@/ui/button";
import { Badge, Card, Empty, Loading, Problem, Spinner } from "@/ui/display";
import { Field, Input, Textarea } from "@/ui/form";
import { Dialog, Menu, MenuItem, useConfirm } from "@/ui/overlay";
import { pageUrl } from "./urls";
import { useDocuments, useRefresh, useView } from "./view";

const ACCEPT = ".md,.txt,.pdf,.html,.csv,.json,.yaml,.yml,.py,.ts,.tsx,.js,.java,.go,.rs,.sql,.sh,.ps1";

const names = (rows: { title: string }[]) => [...new Set(rows.map((r) => r.title))].join(", ");

export function Documents() {
  const { data: documents, error, refetch } = useDocuments();
  const refresh = useRefresh();
  const [word, setWord] = useState("");
  const [open, setOpen] = useState<"write" | "link" | null>(null);
  const [over, setOver] = useState(false);
  const [confirm, ask] = useConfirm();
  const picker = useRef<HTMLInputElement>(null);

  const remove = useMutation({
    mutationFn: (rows: { id: string }[]) => Promise.all(rows.map((r) => api.deleteDocument(r.id))),
    onSettled: refresh,
  });
  const askRemove = (rows: { id: string; title: string }[], old = "") =>
    ask({
      title: old ? "옛 문서를 지울까요?" : "문서를 지울까요?",
      body: `${old}‘${names(rows)}’을 지식에서 지웁니다. 에이전트가 더는 찾을 수 없습니다. 원래 파일은 그대로 있습니다.`,
      action: "지우기",
      run: () => remove.mutate(rows),
    });
  /** 등록한 뒤에 사람이 알아야 할 것을 알린다. */
  const tell = (added: AddedDocument[]) => {
    setOpen(null);
    refresh();
    const same = added.filter((d) => !d.created && !d.updated);
    const updated = added.filter((d) => d.updated);
    const old = added.flatMap((d) => d.same_name);
    if (same.length) toast.info(`이미 있는 문서입니다: ${names(same)}`);
    if (updated.length) toast.success(`바뀐 내용으로 새로 읽었습니다: ${names(updated)}`);
    if (old.length)
      toast.info(`이름이 같은 문서가 있어 둘 다 두었습니다: ${names(old)}`, {
        duration: 12_000,
        action: {
          label: "옛것 지우기",
          onClick: () => {
            // 알림은 초점을 잃으면 전에 있던 칸으로 돌려준다. 창을 연 뒤에 그러면 가려진 칸이 초점을 가져가므로 먼저 돌려받는다
            if (document.activeElement instanceof HTMLElement) document.activeElement.blur();
            askRemove(old, "먼저 등록한 ");
          },
        },
      });
  };
  const upload = useMutation({ mutationFn: api.uploadDocuments, onSuccess: tell });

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
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <Button look="primary" icon={<Upload />} busy={upload.isPending} onClick={() => picker.current?.click()}>
          파일 올리기
        </Button>
        <Button icon={<Globe />} onClick={() => setOpen("link")}>
          웹 주소
        </Button>
        <Button icon={<PenLine />} onClick={() => setOpen("write")}>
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
        {documents && documents.length > 0 && <SearchBox onSearch={setWord} />}
      </div>
      {word ? (
        <Results word={word} />
      ) : (
        <>
          {error && <Problem error={error} retry={refetch} />}
          {!documents && !error && <Loading />}
          {documents && (
            <Card className={cn("overflow-hidden", over && "border-blue ring-3 ring-blue/15")}>
              {documents.length ? (
                <ul className="divide-y divide-line">
                  {documents.map((d) => (
                    <Row key={d.id} document={d} onRemove={() => askRemove([d])} />
                  ))}
                </ul>
              ) : (
                <Empty icon={<BookOpen />} title={over ? "여기에 놓으세요" : "등록한 문서가 없습니다"}>
                  사내 규칙, 제품 설명서, 회의록처럼 에이전트가 알아야 하는 문서를 끌어다 놓으세요. 글, 마크다운, 코드, PDF, 웹
                  페이지를 읽습니다.
                </Empty>
              )}
            </Card>
          )}
        </>
      )}
      {open === "write" && <WriteDialog onAdded={tell} onClose={() => setOpen(null)} />}
      {open === "link" && <LinkDialog onAdded={tell} onClose={() => setOpen(null)} />}
      {confirm}
    </div>
  );
}

function Row({ document: d, onRemove }: { document: KnowledgeDocument; onRemove: () => void }) {
  const refresh = useRefresh();
  const { openDocument } = useView();
  const file = useMutation({ mutationFn: () => api.buildWiki([d.id]), onSettled: refresh });
  const Icon = d.source ? Globe : FileText;
  return (
    <li className="flex items-center gap-3 px-4 py-2.5 hover:bg-hover">
      <Icon className="size-4.5 shrink-0 text-ink-3" />
      <button
        type="button"
        disabled={d.status !== "ready"}
        onClick={() => openDocument(d.id)}
        className="group min-w-0 flex-1 text-left"
      >
        <span className="block truncate font-medium text-sm group-enabled:group-hover:underline">{d.title}</span>
        {d.error && <span className="block text-red text-xs">{d.error}</span>}
        {d.summary && (
          <span className="block truncate text-ink-3 text-xs">
            <Inline text={d.summary} />
          </span>
        )}
      </button>
      {d.status === "indexing" && (
        <Badge tone="blue">
          <Spinner className="!size-3 text-blue" /> 읽는 중
        </Badge>
      )}
      {d.status === "failed" && (
        <Badge tone="red">
          <CircleAlert /> 실패
        </Badge>
      )}
      {d.wiki === "waiting" && <Badge>위키 차례 기다림</Badge>}
      {d.wiki === "done" && d.page_id && (
        <Link to={pageUrl(d.page_id)} className="shrink-0 rounded-full text-xs hover:underline">
          <Badge tone="green">
            <LibraryBig /> 위키
          </Badge>
        </Link>
      )}
      <span className="tabular hidden shrink-0 text-ink-3 text-xs sm:block">
        {[d.chunk_count > 0 && `${d.chunk_count}조각`, bytes(d.size), ago(d.created_at)].filter(Boolean).join(" · ")}
      </span>
      <Menu
        trigger={
          <IconButton size="sm" label={`${d.title} 다루기`}>
            <Ellipsis />
          </IconButton>
        }
      >
        {d.chunk_count > 0 && (
          <MenuItem icon={<LibraryBig />} disabled={d.wiki === "waiting"} onSelect={() => file.mutate()}>
            {d.wiki === "done" ? "위키에 다시 반영" : "위키에 반영"}
          </MenuItem>
        )}
        {d.source && (
          <MenuItem icon={<ExternalLink />} onSelect={() => window.open(d.source, "_blank", "noreferrer")}>
            원래 페이지 열기
          </MenuItem>
        )}
        <MenuItem danger icon={<Trash2 />} onSelect={onRemove}>
          지우기
        </MenuItem>
      </Menu>
    </li>
  );
}

/** 에이전트의 `search_knowledge`와 같은 검색. 모델을 부르지 않고 바로 찾는다. */
function SearchBox({ onSearch }: { onSearch: (word: string) => void }) {
  const [text, setText] = useState("");
  return (
    <form
      className="relative min-w-52 flex-1 sm:ml-auto sm:max-w-72"
      onSubmit={(e: FormEvent) => {
        e.preventDefault();
        onSearch(text.trim());
      }}
    >
      <Search className="absolute top-1/2 left-3 size-4 -translate-y-1/2 text-ink-3" />
      <Input
        type="search"
        aria-label="문서에서 찾기"
        placeholder="문서에서 찾기"
        value={text}
        onChange={(e) => {
          setText(e.target.value);
          if (!e.target.value) onSearch("");
        }}
        className="pl-9"
      />
    </form>
  );
}

function Results({ word }: { word: string }) {
  const { openDocument } = useView();
  const { data, error } = useQuery({ queryKey: ["search", word], queryFn: () => api.searchDocuments(word) });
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
      {data.map((found) => (
        <li key={found.id}>
          <button
            type="button"
            onClick={() => openDocument(found.document_id, found.position)}
            className="block w-full rounded-xl border border-line bg-surface p-4 text-left shadow-card transition-colors hover:border-line-strong hover:bg-hover"
          >
            <span className="mb-1 flex items-baseline gap-2 text-sm">
              <span className="truncate font-medium">{found.title}</span>
              {found.heading && <span className="truncate text-ink-3 text-xs">{found.heading}</span>}
            </span>
            <span className="line-clamp-4 whitespace-pre-line text-ink-2 text-sm">{found.content}</span>
          </button>
        </li>
      ))}
    </ol>
  );
}

interface AddProps {
  onAdded: (added: AddedDocument[]) => void;
  onClose: () => void;
}

function WriteDialog({ onAdded, onClose }: AddProps) {
  const [title, setTitle] = useState("");
  const [text, setText] = useState("");
  const save = useMutation({ mutationFn: () => api.writeDocument(title.trim(), text), onSuccess: (added) => onAdded([added]) });
  return (
    <Dialog
      open
      wide
      dirty={Boolean(title || text)}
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

function LinkDialog({ onAdded, onClose }: AddProps) {
  const queries = useQueryClient();
  const [url, setUrl] = useState("");
  const add = useMutation({
    mutationFn: () => api.linkDocument(url.trim()),
    onSuccess: (added) => {
      queries.removeQueries({ queryKey: ["chunks", added.id] }); // 같은 주소를 다시 읽어 내용이 바뀌었을 수 있다
      onAdded([added]);
    },
  });
  return (
    <Dialog
      open
      onClose={onClose}
      title="웹 페이지 등록"
      description="페이지를 읽어 본문만 등록합니다. 같은 주소를 다시 넣으면 바뀐 내용으로 새로 읽습니다."
    >
      <form
        className="flex gap-2"
        onSubmit={(e: FormEvent) => {
          e.preventDefault();
          add.mutate();
        }}
      >
        <Input
          autoFocus
          type="url"
          required
          aria-label="웹 주소"
          placeholder="https://"
          value={url}
          onChange={(e) => setUrl(e.target.value)}
        />
        <Button type="submit" look="primary" busy={add.isPending} disabled={!url.trim()}>
          등록
        </Button>
      </form>
    </Dialog>
  );
}
