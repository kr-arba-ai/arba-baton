import { useMemo } from "react";
import { cn } from "@/lib/cn";
import { isNumeric, parseTable } from "@/lib/csv";
import { number } from "@/lib/format";

const MAX_ROWS = 1000; // 더 많으면 그리는 데 오래 걸린다

/** CSV와 TSV를 표로. 첫 줄을 제목으로 본다. */
export function Sheet({ text, separator }: { text: string; separator: string }) {
  const { head, body, looks } = useMemo(() => {
    const [head = [], ...body] = parseTable(text, separator);
    const looks = head.map((_, i) => {
      const cells = body.slice(0, 100).map((r) => r[i]?.trim() ?? "");
      if (cells.some(Boolean) && cells.every((c) => !c || isNumeric(c))) return "whitespace-nowrap text-right";
      return cn("max-w-md whitespace-pre-wrap text-left", cells.some((c) => c.length > 40) ? "min-w-72" : "min-w-24");
    });
    return { head, body, looks };
  }, [text, separator]);
  return (
    <>
      <table className="tabular w-full border-separate border-spacing-0 text-sm">
        <thead>
          <tr>
            <th className="sticky top-0 w-px border-line border-b bg-sunken" aria-label="줄 번호" />
            {head.map((name, i) => (
              <th key={i} className={cn("sticky top-0 border-line border-b bg-sunken px-3 py-2 font-semibold", looks[i])}>
                {name}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {body.slice(0, MAX_ROWS).map((row, n) => (
            <tr key={n} className="hover:bg-hover">
              <td className="whitespace-nowrap border-line border-b px-3 py-1.5 text-right align-top text-ink-3 text-xs leading-5">
                {n + 1}
              </td>
              {head.map((_, i) => (
                <td key={i} className={cn("border-line border-b px-3 py-1.5 align-top", looks[i])}>
                  {row[i]}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
      {body.length > MAX_ROWS && (
        <p className="px-4 py-3 text-ink-3 text-xs">
          {number(body.length)}줄 가운데 앞의 {number(MAX_ROWS)}줄만 보입니다. 전체는 내려받아서 보세요.
        </p>
      )}
    </>
  );
}
