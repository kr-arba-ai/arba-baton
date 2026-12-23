import { useQuery } from "@tanstack/react-query";
import {
  BookOpen,
  ChartColumn,
  FlaskConical,
  Inbox,
  ListTodo,
  type LucideIcon,
  Menu as MenuIcon,
  Network,
  Plus,
  Search,
  Settings,
  Users,
  WifiOff,
} from "lucide-react";
import { Dialog } from "radix-ui";
import { useEffect, useState } from "react";
import { Link, NavLink, Outlet, useLocation, useNavigate } from "react-router";
import { api, session } from "@/lib/api";
import { cn } from "@/lib/cn";
import { useMedia } from "@/lib/hooks";
import { RunDot, shownStatus } from "@/parts/status";
import { Button } from "@/ui/button";
import { Kbd } from "@/ui/display";
import { useLive } from "./live";
import { Login } from "./login";
import { Palette } from "./palette";

const MENU: [string, string, LucideIcon][] = [
  ["/runs", "작업", ListTodo],
  ["/approvals", "승인함", Inbox],
  ["/knowledge", "지식", BookOpen],
  ["/agents", "에이전트", Users],
  ["/evals", "평가", FlaskConical],
  ["/usage", "사용량", ChartColumn],
  ["/structure", "구조", Network],
  ["/settings", "설정", Settings],
];

export const useRecentRuns = () => useQuery({ queryKey: ["runs", "recent"], queryFn: () => api.runs({ limit: 20 }) });
export const usePending = () => useQuery({ queryKey: ["approvals"], queryFn: api.approvals });

export function Shell() {
  const connected = useLive();
  const narrow = useMedia("(max-width: 899px)");
  const [menuOpen, setMenuOpen] = useState(false);
  const [searching, setSearching] = useState(false);
  const [locked, setLocked] = useState(false);
  const { pathname } = useLocation();
  const navigate = useNavigate();
  const { data: pending = [] } = usePending();

  // biome-ignore lint/correctness/useExhaustiveDependencies: 화면을 옮기면 메뉴를 닫는다
  useEffect(() => setMenuOpen(false), [pathname]);
  useEffect(() => {
    session.onExpired = () => setLocked(true);
    const onKey = (event: KeyboardEvent) => {
      if (!(event.ctrlKey || event.metaKey) || event.altKey || event.shiftKey) return;
      if (event.key.toLowerCase() === "k") {
        event.preventDefault();
        setSearching((open) => !open);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  if (locked) return <Login />;
  const sidebar = <Sidebar waiting={pending.length} onSearch={() => setSearching(true)} />;
  return (
    <div className="flex h-dvh flex-col">
      {!connected && (
        <p role="status" className="flex items-center justify-center gap-2 bg-amber-soft py-1.5 text-amber text-sm">
          <WifiOff className="size-4" /> 서버와 연결이 끊겼습니다. 다시 연결하는 중입니다.
        </p>
      )}
      {narrow && (
        <div className="flex h-12 shrink-0 items-center gap-1 border-line border-b bg-surface px-2">
          <Dialog.Root open={menuOpen} onOpenChange={setMenuOpen}>
            <Dialog.Trigger
              aria-label="메뉴 열기"
              className="relative flex size-9 items-center justify-center rounded-md hover:bg-hover"
            >
              <MenuIcon className="size-5" />
              {pending.length > 0 && <span className="absolute top-1.5 right-1.5 size-2 rounded-full bg-amber-fill" />}
            </Dialog.Trigger>
            <Dialog.Portal>
              <Dialog.Overlay className="fixed inset-0 z-40 bg-black/35 animate-in" />
              <Dialog.Content
                aria-describedby={undefined}
                className="fixed inset-y-0 left-0 z-50 w-66 bg-page shadow-pop outline-none"
              >
                <Dialog.Title className="sr-only">메뉴</Dialog.Title>
                {sidebar}
              </Dialog.Content>
            </Dialog.Portal>
          </Dialog.Root>
          <Logo />
          <span className="flex-1" />
          <Button look="ghost" size="sm" icon={<Plus />} onClick={() => navigate("/")}>
            새 작업
          </Button>
        </div>
      )}
      <div className="flex min-h-0 flex-1">
        {!narrow && <div className="w-60 shrink-0 border-line border-r">{sidebar}</div>}
        <main className="min-w-0 flex-1">
          <Outlet />
        </main>
      </div>
      <Palette open={searching} onClose={() => setSearching(false)} />
    </div>
  );
}

const Logo = () => (
  <Link to="/" className="flex items-center gap-2.5 rounded-md px-1.5 py-1 font-bold text-lg tracking-tight">
    <img src="/favicon.svg" alt="" className="size-7" />
    바톤
  </Link>
);

function Sidebar({ waiting, onSearch }: { waiting: number; onSearch: () => void }) {
  const { data: runs = [] } = useRecentRuns();
  return (
    <div className="flex h-full flex-col">
      <div className="flex items-center justify-between px-3 pt-3.5 pb-3">
        <Logo />
        <button
          type="button"
          onClick={onSearch}
          aria-label="찾기"
          className="flex h-7.5 items-center gap-1.5 rounded-md px-1.5 text-ink-3 hover:bg-hover hover:text-ink"
        >
          <Search className="size-4" />
          <Kbd>Ctrl K</Kbd>
        </button>
      </div>
      <div className="px-3">
        <Button asChild look="primary" className="w-full">
          <Link to="/">
            <Plus /> 새 작업
          </Link>
        </Button>
      </div>
      <nav className="mt-3 px-3">
        {MENU.map(([to, label, Icon]) => (
          <NavLink
            key={to}
            to={to}
            end={to === "/runs"}
            className={({ isActive }) =>
              cn(
                "flex h-8.5 items-center gap-2.5 rounded-md px-2.5 text-ink-2 text-sm transition-colors hover:bg-hover hover:text-ink",
                isActive && "bg-hover font-semibold text-ink",
              )
            }
          >
            <Icon className="size-4" />
            <span className="flex-1">{label}</span>
            {to === "/approvals" && waiting > 0 && (
              <span className="tabular min-w-5 rounded-full bg-amber-fill px-1.5 text-center font-semibold text-2xs text-black leading-5">
                {waiting}
              </span>
            )}
          </NavLink>
        ))}
      </nav>
      <div className="mt-4 min-h-0 flex-1 overflow-y-auto border-line border-t px-3 py-3">
        <p className="px-2.5 pb-1.5 font-medium text-ink-3 text-xs">최근 작업</p>
        {runs.map((run) => (
          <NavLink
            key={run.id}
            to={`/runs/${run.id}`}
            title={run.title}
            className={({ isActive }) =>
              cn(
                "flex h-8 items-center gap-2.5 rounded-md px-2.5 text-ink-2 text-sm hover:bg-hover hover:text-ink",
                isActive && "bg-hover font-medium text-ink",
              )
            }
          >
            <RunDot status={shownStatus(run.status, run.waiting_for)} />
            <span className="truncate">{run.title}</span>
          </NavLink>
        ))}
        {runs.length === 0 && <p className="px-2.5 text-ink-3 text-xs">아직 없습니다</p>}
      </div>
    </div>
  );
}
