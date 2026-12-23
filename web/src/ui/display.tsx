import { LoaderCircle } from "lucide-react";
import type { ComponentProps, ReactNode } from "react";
import { cn } from "@/lib/cn";

export const Card = ({ className, ...rest }: ComponentProps<"div">) => (
  <div className={cn("rounded-xl border border-line bg-surface shadow-card", className)} {...rest} />
);

const TONES = {
  gray: "bg-sunken text-ink-2",
  blue: "bg-blue-soft text-blue",
  green: "bg-green-soft text-green",
  amber: "bg-amber-soft text-amber",
  red: "bg-red-soft text-red",
  orange: "bg-orange-soft text-orange",
};
export type Tone = keyof typeof TONES;

export const Badge = ({ tone = "gray", className, children }: { tone?: Tone; className?: string; children: ReactNode }) => (
  <span
    className={cn(
      "inline-flex shrink-0 items-center gap-1.5 whitespace-nowrap rounded-full px-2.5 py-0.5 font-medium text-xs [&_svg]:size-3.5",
      TONES[tone],
      className,
    )}
  >
    {children}
  </span>
);

export const Spinner = ({ className }: { className?: string }) => (
  <LoaderCircle aria-label="불러오는 중" className={cn("size-5 animate-spin text-ink-3", className)} />
);

export const Loading = () => (
  <div className="flex h-40 items-center justify-center">
    <Spinner />
  </div>
);

export function Empty({
  icon,
  title,
  children,
  action,
}: {
  icon: ReactNode;
  title: string;
  children?: ReactNode;
  action?: ReactNode;
}) {
  return (
    <div className="flex flex-col items-center px-6 py-14 text-center">
      <div className="mb-4 flex size-12 items-center justify-center rounded-full bg-sunken text-ink-3 [&_svg]:size-5.5">
        {icon}
      </div>
      <p className="font-semibold">{title}</p>
      {children && <div className="mt-1.5 max-w-md text-ink-2 text-sm">{children}</div>}
      {action && <div className="mt-5">{action}</div>}
    </div>
  );
}

export function Problem({ error, retry }: { error: Error; retry?: () => void }) {
  return (
    <div role="alert" className="rounded-lg border border-red-line bg-red-soft px-4 py-3 text-red text-sm">
      <p className="whitespace-pre-line">{error.message}</p>
      {retry && (
        <button type="button" onClick={retry} className="mt-1.5 font-medium underline underline-offset-3">
          다시 불러오기
        </button>
      )}
    </div>
  );
}

export const Kbd = ({ children }: { children: ReactNode }) => (
  <kbd className="rounded-[5px] border border-line-strong bg-surface px-1.5 font-mono text-2xs text-ink-3">{children}</kbd>
);

/** 화면 맨 위의 제목 줄. */
export function PageHeader({ title, description, children }: { title: string; description?: ReactNode; children?: ReactNode }) {
  return (
    <header className="mb-6 flex flex-wrap items-end justify-between gap-x-6 gap-y-3">
      <div className="min-w-0">
        <h1 className="font-bold text-2xl tracking-tight">{title}</h1>
        {description && <p className="mt-1 text-ink-2 text-sm">{description}</p>}
      </div>
      {children && <div className="flex items-center gap-2">{children}</div>}
    </header>
  );
}

export const Page = ({ children, className }: { children: ReactNode; className?: string }) => (
  <div className="h-full overflow-y-auto">
    <div className={cn("mx-auto w-full max-w-5xl px-5 py-8 sm:px-8", className)}>{children}</div>
  </div>
);
