import type { CSSProperties } from "react";
import { Toaster as Sonner } from "sonner";
import { useMedia } from "@/lib/hooks";

const COLORS = {
  "--normal-bg": "var(--surface)",
  "--normal-text": "var(--ink)",
  "--normal-border": "var(--line-strong)",
} as CSSProperties;

/** 잠깐 떴다 사라지는 알림. 좁은 화면에서는 아래에 입력창이 있어 위에 띄운다. */
export function Toaster() {
  const narrow = useMedia("(max-width: 1099px)");
  return (
    <Sonner
      position={narrow ? "top-center" : "bottom-right"}
      closeButton
      style={COLORS}
      toastOptions={{
        classNames: {
          toast: "!font-sans !shadow-pop",
          title: "!font-semibold",
          description: "!text-ink-2 line-clamp-2",
          success: "[&_[data-icon]]:!text-green",
          warning: "[&_[data-icon]]:!text-amber",
          error: "[&_[data-icon]]:!text-red",
          actionButton: "!bg-ink !text-on-ink",
          closeButton: "!bg-surface !text-ink-3 !border-line-strong",
        },
      }}
    />
  );
}
