import { type ReactNode, useMemo } from "react";
import { cn } from "@/lib/cn";
import { compare, type Piece } from "@/lib/diff";
import type { WikiText } from "@/lib/types";
import { wholeText } from "./text";

const NEAR = 2; // 바뀐 줄의 앞뒤로 함께 보여 줄 줄 수

const LINE = { same: "", added: "bg-green-soft", removed: "bg-red-soft" };
const WORD = { same: "", added: "bg-green-soft text-green", removed: "bg-red-soft text-red line-through" };

/** 두 글에서 달라진 곳. 바뀌지 않은 긴 부분은 접는다. `before`가 없으면 모두 새로 쓴 것이다. */
export function Difference({ before, after }: { before: WikiText | null; after: WikiText }) {
  const lines = useMemo(() => compare(before ? wholeText(before) : "", wholeText(after)), [before, after]);
  const near = useMemo(() => {
    const changed = lines.flatMap((line, i) => (isSame(line) ? [] : [i]));
    return new Set(changed.flatMap((i) => Array.from({ length: NEAR * 2 + 1 }, (_, n) => i - NEAR + n)));
  }, [lines]);
  if (!near.size) return <p className="py-6 text-center text-ink-3 text-sm">달라진 곳이 없습니다</p>;

  const rows: ReactNode[] = [];
  let hidden = 0;
  for (const [i, line] of lines.entries()) {
    if (!near.has(i)) {
      hidden++;
      continue;
    }
    if (hidden) rows.push(<Gap key={`gap-${i}`} lines={hidden} />);
    hidden = 0;
    rows.push(<Line key={i} pieces={line} />);
  }
  if (hidden) rows.push(<Gap key="gap-end" lines={hidden} />);
  return <div className="overflow-hidden rounded-lg border border-line bg-surface py-1 text-sm leading-relaxed">{rows}</div>;
}

const isSame = (line: Piece[]) => line.every((p) => p.kind === "same");

function Line({ pieces }: { pieces: Piece[] }) {
  const [only] = pieces;
  if (pieces.length === 1 && only)
    return (
      <p className={cn("min-h-6 whitespace-pre-wrap px-4 py-0.5", LINE[only.kind])}>
        <Said kind={only.kind}>{only.text}</Said>
      </p>
    );
  return (
    <p className="min-h-6 whitespace-pre-wrap px-4 py-0.5">
      {pieces.map((p, i) => (
        <span key={i} className={cn("rounded-[3px]", WORD[p.kind])}>
          <Said kind={p.kind}>{p.text}</Said>
        </span>
      ))}
    </p>
  );
}

/** 색을 보지 못해도 무엇을 더하고 뺐는지 알 수 있게 한다. */
const Said = ({ kind, children }: { kind: Piece["kind"]; children: string }) =>
  kind === "added" ? (
    <ins className="no-underline">{children}</ins>
  ) : kind === "removed" ? (
    <del className="no-underline">{children}</del>
  ) : (
    children
  );

const Gap = ({ lines }: { lines: number }) => (
  <p className="my-1 border-line border-y bg-sunken/60 px-4 py-0.5 text-center text-2xs text-ink-3">같은 줄 {lines}개</p>
);
