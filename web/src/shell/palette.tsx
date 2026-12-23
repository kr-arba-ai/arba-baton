import { keepPreviousData, useQuery } from "@tanstack/react-query";
import {
  BookOpen,
  ChartColumn,
  FlaskConical,
  Inbox,
  ListTodo,
  type LucideIcon,
  MessageCircleQuestionMark,
  Network,
  Plus,
  Search,
  Settings,
  Users,
} from "lucide-react";
import { Dialog } from "radix-ui";
import { type KeyboardEvent, type ReactNode, useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router";
import { KINDS } from "@/knowledge/kinds";
import { key } from "@/knowledge/text";
import { askUrl, pageUrl } from "@/knowledge/urls";
import { api } from "@/lib/api";
import { cn } from "@/lib/cn";
import { ago } from "@/lib/format";
import { RunIcon } from "@/parts/status";
import { Kbd } from "@/ui/display";

const PLACES: [string, string, LucideIcon, string][] = [
  ["새 작업", "/", Plus, "home new 홈"],
  ["작업 목록", "/runs", ListTodo, "runs"],
  ["승인함", "/approvals", Inbox, "approvals 결재"],
  ["지식", "/knowledge", BookOpen, "knowledge 문서 위키 wiki 기억 rag"],
  ["에이전트", "/agents", Users, "agents 팀원 역할 mcp 도구"],
  ["평가", "/evals", FlaskConical, "evals 시험"],
  ["사용량", "/usage", ChartColumn, "usage 비용 토큰"],
  ["구조", "/structure", Network, "structure architecture 그래프"],
  ["설정", "/settings", Settings, "settings 모델"],
];

const FEW = 5;

interface Item {
  key: string;
  to: string | (() => Promise<string>);
  icon: ReactNode;
  label: string;
  note?: string;
}

/** 어디서든 Ctrl+K로 작업, 위키 글, 화면을 찾아가고 지식에 묻는다. */
export function Palette({ open, onClose }: { open: boolean; onClose: () => void }) {
  const [text, setText] = useState("");
  const [at, setAt] = useState(0);
  const navigate = useNavigate();
  const list = useRef<HTMLDivElement>(null);
  const word = text.trim();
  const { data: runs = [] } = useQuery({
    queryKey: ["runs", "search", word],
    queryFn: () => api.runs({ text: word, limit: 8 }),
    enabled: open,
    placeholderData: keepPreviousData,
  });
  const { data: wiki } = useQuery({ queryKey: ["wiki"], queryFn: api.wiki, enabled: open });
  const { data: documents } = useQuery({ queryKey: ["documents"], queryFn: api.documents, enabled: open });
  const pages = word ? (wiki?.pages ?? []).filter((p) => [p.title, ...p.aliases].some((t) => key(t).includes(key(word)))) : [];
  useEffect(() => {
    if (open) {
      setText("");
      setAt(0);
    }
  }, [open]);

  const items: Item[] = [
    ...PLACES.filter(([label, , , more]) => `${label} ${more}`.toLowerCase().includes(word.toLowerCase())).map(
      ([label, to, Icon]) => ({
        key: to,
        to,
        label,
        icon: <Icon className="size-4 text-ink-3" />,
      }),
    ),
    ...pages.slice(0, FEW).map((page) => {
      const { icon: Icon, label } = KINDS[page.kind];
      return {
        key: page.id,
        to: pageUrl(page.title),
        label: page.title,
        note: label,
        icon: <Icon className="size-4 text-ink-3" />,
      };
    }),
    ...runs.map((run) => ({
      key: run.id,
      to: `/runs/${run.id}`,
      label: run.title,
      note: ago(run.created_at),
      icon: <RunIcon status={run.status} />,
    })),
  ];
  if (word && documents?.length)
    items.push({
      key: "ask",
      to: async () => askUrl((await api.ask(word)).id),
      label: `지식에 묻기: ${word}`,
      icon: <MessageCircleQuestionMark className="size-4 text-ink-3" />,
    });
  const go = async (item?: Item) => {
    if (!item) return;
    onClose();
    navigate(typeof item.to === "string" ? item.to : await item.to());
  };
  const onKeyDown = (event: KeyboardEvent) => {
    if (event.nativeEvent.isComposing) return;
    const step = event.key === "ArrowDown" ? 1 : event.key === "ArrowUp" ? -1 : 0;
    if (step && items.length) {
      event.preventDefault();
      const next = (at + step + items.length) % items.length;
      setAt(next);
      list.current?.children[next]?.scrollIntoView({ block: "nearest" });
    }
    if (event.key === "Enter") go(items[at]);
  };

  return (
    <Dialog.Root open={open} onOpenChange={(next) => !next && onClose()}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-50 bg-black/25 animate-in" />
        <Dialog.Content
          aria-describedby={undefined}
          className="fixed top-[14dvh] left-1/2 z-50 w-[calc(100vw-2rem)] max-w-xl -translate-x-1/2 overflow-hidden rounded-xl bg-surface shadow-pop outline-none"
        >
          <Dialog.Title className="sr-only">찾기</Dialog.Title>
          <div className="flex items-center gap-3 border-line border-b px-4">
            <Search className="size-4.5 text-ink-3" />
            <input
              autoFocus
              role="combobox"
              aria-expanded
              aria-controls="palette"
              aria-label="작업, 위키 글, 화면 찾기"
              placeholder="작업, 위키 글, 화면 찾기"
              value={text}
              onChange={(e) => {
                setText(e.target.value);
                setAt(0);
              }}
              onKeyDown={onKeyDown}
              className="h-13 flex-1 bg-transparent outline-none placeholder:text-ink-3"
            />
            <Kbd>Esc</Kbd>
          </div>
          <div ref={list} id="palette" role="listbox" className="max-h-[50dvh] overflow-y-auto p-2">
            {items.map((item, i) => (
              <button
                key={item.key}
                type="button"
                role="option"
                aria-selected={i === at}
                tabIndex={-1}
                onMouseMove={() => setAt(i)}
                onClick={() => go(item)}
                className={cn("flex h-10 w-full items-center gap-3 rounded-md px-3 text-left text-sm", i === at && "bg-hover")}
              >
                <span className="flex size-5 shrink-0 items-center justify-center">{item.icon}</span>
                <span className="min-w-0 flex-1 truncate">{item.label}</span>
                {item.note && <span className="text-ink-3 text-xs">{item.note}</span>}
              </button>
            ))}
            {items.length === 0 && <p className="px-3 py-6 text-center text-ink-3 text-sm">찾은 것이 없습니다</p>}
          </div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
