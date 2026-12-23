import { ChevronDown, LoaderCircle } from "lucide-react";
import { Slot } from "radix-ui";
import type { ComponentProps, ReactNode } from "react";
import { cn } from "@/lib/cn";
import { Tip } from "./overlay";

const LOOKS = {
  primary: "bg-ink text-on-ink hover:bg-ink/88",
  blue: "bg-blue text-on-ink hover:bg-blue/88",
  plain: "bg-surface text-ink border border-line-strong/80 hover:bg-hover",
  ghost: "text-ink-2 hover:bg-hover hover:text-ink",
  danger: "bg-surface text-red border border-red-line hover:bg-red-soft",
};

const SIZES = {
  sm: "h-7 px-2.5 text-xs gap-1.5 rounded-[7px]",
  md: "h-9 px-3.5 text-sm gap-2 rounded-md",
  lg: "h-10.5 px-4.5 text-base gap-2 rounded-[10px]",
};

export interface ButtonProps extends ComponentProps<"button"> {
  look?: keyof typeof LOOKS;
  size?: keyof typeof SIZES;
  icon?: ReactNode;
  busy?: boolean;
  /** 단추 모양의 링크를 만들 때. 안에 넣은 `<Link>` 하나가 단추가 된다. */
  asChild?: boolean;
}

export function Button({
  look = "plain",
  size = "md",
  icon,
  busy,
  className,
  children,
  disabled,
  asChild,
  ...rest
}: ButtonProps) {
  const looks = cn(
    "inline-flex shrink-0 select-none items-center justify-center whitespace-nowrap font-medium transition-colors disabled:pointer-events-none disabled:opacity-45 [&_svg]:size-4 [&_svg]:shrink-0",
    size === "sm" && "[&_svg]:size-3.5",
    LOOKS[look],
    SIZES[size],
    className,
  );
  if (asChild)
    return (
      <Slot.Root className={looks} {...rest}>
        {children}
      </Slot.Root>
    );
  return (
    <button type="button" disabled={disabled || busy} className={looks} {...rest}>
      {busy ? <LoaderCircle className="animate-spin" /> : icon}
      {children}
    </button>
  );
}

/** 지금 고른 것을 보여 주고, 누르면 메뉴를 여는 단추. */
export const MenuButton = ({ icon, children, className, ...rest }: ComponentProps<"button"> & { icon: ReactNode }) => (
  <button
    type="button"
    className={cn(
      "inline-flex h-8 min-w-0 items-center gap-1.5 rounded-md px-2 text-ink-2 text-sm hover:bg-hover hover:text-ink data-[state=open]:bg-hover [&_svg]:size-4 [&_svg]:shrink-0",
      className,
    )}
    {...rest}
  >
    <span className="max-sm:hidden">{icon}</span>
    <span className="truncate">{children}</span>
    <ChevronDown className="!size-3.5 text-ink-3" />
  </button>
);

/** 그림만 있는 단추. 무엇을 하는지는 `label`이 말한다(화면 낭독기와 말풍선에 쓰인다). */
export function IconButton({
  label,
  className,
  children,
  size = "md",
  ...rest
}: ComponentProps<"button"> & { label: string; size?: "sm" | "md" }) {
  return (
    <Tip text={label}>
      <button
        type="button"
        aria-label={label}
        className={cn(
          "inline-flex shrink-0 items-center justify-center rounded-md text-ink-3 transition-colors hover:bg-hover hover:text-ink disabled:pointer-events-none disabled:opacity-40 data-[state=open]:bg-hover data-[state=open]:text-ink",
          size === "sm" ? "size-7 [&_svg]:size-3.5" : "size-8.5 [&_svg]:size-4",
          className,
        )}
        {...rest}
      >
        {children}
      </button>
    </Tip>
  );
}
