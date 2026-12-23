import { useQuery } from "@tanstack/react-query";
import {
  Bot,
  ChartColumn,
  ClipboardCheck,
  CodeXml,
  LibraryBig,
  type LucideIcon,
  PenLine,
  Telescope,
  Waypoints,
} from "lucide-react";
import { useCallback } from "react";
import { api } from "@/lib/api";
import { cn } from "@/lib/cn";

const LOOKS: Record<string, [LucideIcon, string]> = {
  lead: [Waypoints, "bg-ink text-on-ink"],
  researcher: [Telescope, "bg-teal-soft text-teal"],
  developer: [CodeXml, "bg-blue-soft text-blue"],
  analyst: [ChartColumn, "bg-violet-soft text-violet"],
  writer: [PenLine, "bg-pink-soft text-pink"],
  reviewer: [ClipboardCheck, "bg-orange-soft text-orange"],
  librarian: [LibraryBig, "bg-violet-soft text-violet"],
};
/** 팀에는 없지만 기록에는 나오는 이름. 지식에 답하고 위키를 정리한다. */
const STAFF: Record<string, string> = { librarian: "사서" };
const EXTRA = [
  "bg-teal-soft text-teal",
  "bg-violet-soft text-violet",
  "bg-pink-soft text-pink",
  "bg-blue-soft text-blue",
  "bg-orange-soft text-orange",
];

/** 에이전트의 얼굴. 직접 만든 에이전트는 이름으로 색을 정해 언제나 같은 색이 나온다. */
export function AgentMark({ id, className }: { id: string; className?: string }) {
  const hash = [...id].reduce((sum, c) => sum + c.charCodeAt(0), 0);
  const [Icon, look] = LOOKS[id] ?? [Bot, EXTRA[hash % EXTRA.length] as string];
  return (
    <span
      aria-hidden
      className={cn("flex size-7 shrink-0 items-center justify-center rounded-[9px] [&_svg]:size-[55%]", look, className)}
    >
      <Icon />
    </span>
  );
}

export const useTeam = () => useQuery({ queryKey: ["team"], queryFn: api.team, staleTime: 60_000 });

/** 에이전트 id를 이름으로. 지워진 에이전트면 id를 그대로 보여 준다. */
export function useAgentName(): (id: string) => string {
  const { data } = useTeam();
  return useCallback((id) => data?.agents.find((a) => a.id === id)?.name ?? STAFF[id] ?? id, [data]);
}
