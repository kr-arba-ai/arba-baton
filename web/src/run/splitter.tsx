import { type PointerEvent, type ReactNode, useRef, useState } from "react";

const MIN = 30;
const MAX = 70;

/** 끌어서 너비를 바꾸는 두 칸. 오른쪽이 없으면 왼쪽이 전부 쓴다. */
export function Splitter({
  value,
  onChange,
  left,
  right,
}: {
  value: number;
  onChange: (percent: number) => void;
  left: ReactNode;
  right: ReactNode;
}) {
  const box = useRef<HTMLDivElement>(null);
  const [live, setLive] = useState<number | null>(null);
  const width = live ?? value;
  const clamp = (n: number) => Math.min(MAX, Math.max(MIN, n));
  const at = (event: PointerEvent) => {
    const area = box.current?.getBoundingClientRect();
    return area ? clamp(((event.clientX - area.left) / area.width) * 100) : width;
  };
  return (
    <div ref={box} className="flex min-h-0 flex-1">
      <div className="min-w-0" style={{ width: right ? `${width}%` : "100%" }}>
        {left}
      </div>
      {right && (
        <>
          <div
            role="separator"
            aria-orientation="vertical"
            aria-label="너비 조절"
            aria-valuenow={Math.round(width)}
            aria-valuemin={MIN}
            aria-valuemax={MAX}
            tabIndex={0}
            onPointerDown={(e) => {
              e.currentTarget.setPointerCapture(e.pointerId);
              setLive(width);
            }}
            onPointerMove={(e) => live !== null && setLive(at(e))}
            onPointerUp={(e) => {
              if (live !== null) onChange(at(e));
              setLive(null);
            }}
            onDoubleClick={() => onChange(46)}
            onKeyDown={(e) => {
              if (e.key === "ArrowLeft") onChange(clamp(value - 2));
              if (e.key === "ArrowRight") onChange(clamp(value + 2));
            }}
            className="group relative w-px shrink-0 cursor-col-resize touch-none bg-line outline-none before:absolute before:inset-y-0 before:-left-1.5 before:w-3 hover:bg-blue focus-visible:bg-blue"
          />
          <div className="min-w-0 flex-1">{right}</div>
        </>
      )}
    </div>
  );
}
