import { Box, FileText, Lightbulb, ListOrdered, type LucideIcon, MessageCircleQuestionMark } from "lucide-react";
import type { WikiKind } from "@/lib/types";

/** 글의 갈래. 목록에 이 차례로 놓는다. */
export const KINDS: Record<WikiKind, { label: string; icon: LucideIcon; look: string }> = {
  concept: { label: "개념", icon: Lightbulb, look: "bg-violet-soft text-violet" },
  howto: { label: "방법", icon: ListOrdered, look: "bg-teal-soft text-teal" },
  entity: { label: "대상", icon: Box, look: "bg-orange-soft text-orange" },
  answer: { label: "물음과 답", icon: MessageCircleQuestionMark, look: "bg-pink-soft text-pink" },
  summary: { label: "문서 요약", icon: FileText, look: "bg-blue-soft text-blue" },
};
