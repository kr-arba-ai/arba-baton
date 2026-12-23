import { Check, X } from "lucide-react";
import { AlertDialog, Dialog as BaseDialog, Popover as BasePopover, DropdownMenu, Tooltip } from "radix-ui";
import { type ReactNode, useState } from "react";
import { cn } from "@/lib/cn";
import { Button } from "./button";

const FLOATING = "z-50 rounded-lg border border-line bg-surface shadow-pop animate-in";

export function Tip({
  text,
  side = "bottom",
  children,
}: {
  text: ReactNode;
  side?: "top" | "bottom" | "left" | "right";
  children: ReactNode;
}) {
  if (!text) return children;
  return (
    <Tooltip.Root>
      <Tooltip.Trigger asChild>{children}</Tooltip.Trigger>
      <Tooltip.Portal>
        <Tooltip.Content
          side={side}
          sideOffset={6}
          collisionPadding={8}
          className="z-60 max-w-72 rounded-md bg-ink px-2.5 py-1.5 text-on-ink text-xs shadow-pop"
        >
          {text}
        </Tooltip.Content>
      </Tooltip.Portal>
    </Tooltip.Root>
  );
}

export function Popover({
  trigger,
  children,
  className,
  align = "start",
  side = "bottom",
}: {
  trigger: ReactNode;
  children: ReactNode;
  className?: string;
  align?: "start" | "center" | "end";
  side?: "top" | "bottom";
}) {
  return (
    <BasePopover.Root>
      <BasePopover.Trigger asChild>{trigger}</BasePopover.Trigger>
      <BasePopover.Portal>
        <BasePopover.Content
          align={align}
          side={side}
          sideOffset={6}
          collisionPadding={12}
          className={cn(FLOATING, "p-4", className)}
        >
          {children}
        </BasePopover.Content>
      </BasePopover.Portal>
    </BasePopover.Root>
  );
}

export function Menu({
  trigger,
  children,
  align = "end",
  className,
}: {
  trigger: ReactNode;
  children: ReactNode;
  align?: "start" | "end";
  className?: string;
}) {
  return (
    <DropdownMenu.Root>
      <DropdownMenu.Trigger asChild>{trigger}</DropdownMenu.Trigger>
      <DropdownMenu.Portal>
        <DropdownMenu.Content
          align={align}
          sideOffset={6}
          collisionPadding={12}
          className={cn(
            FLOATING,
            "max-h-[min(34rem,var(--radix-dropdown-menu-content-available-height))] min-w-48 overflow-y-auto p-1.5",
            className,
          )}
        >
          {children}
        </DropdownMenu.Content>
      </DropdownMenu.Portal>
    </DropdownMenu.Root>
  );
}

export function MenuItem({
  icon,
  children,
  onSelect,
  danger,
  checked,
  disabled,
  keepOpen,
}: {
  icon?: ReactNode;
  children: ReactNode;
  onSelect: () => void;
  danger?: boolean;
  checked?: boolean;
  disabled?: boolean;
  /** 골라도 메뉴를 닫지 않는다 */
  keepOpen?: boolean;
}) {
  return (
    <DropdownMenu.Item
      disabled={disabled}
      onSelect={(e) => {
        if (keepOpen) e.preventDefault();
        onSelect();
      }}
      className={cn(
        "flex cursor-pointer select-none items-center gap-2.5 rounded-[7px] px-2.5 py-1.5 text-sm outline-none data-disabled:pointer-events-none data-highlighted:bg-hover data-disabled:opacity-45 [&_svg]:size-4 [&_svg]:shrink-0 [&_svg]:text-ink-3",
        danger && "text-red [&_svg]:text-red",
      )}
    >
      {icon}
      <span className="min-w-0 flex-1">{children}</span>
      {checked && <Check className="!text-blue" />}
    </DropdownMenu.Item>
  );
}

/** 메뉴 안에 나란히 놓고 하나를 고르는 칸들. 골라도 메뉴가 닫히지 않는다. */
export const MenuChoices = <V extends string>({
  label,
  value,
  onChange,
  choices,
}: {
  label: string;
  value: V;
  onChange: (value: V) => void;
  choices: { value: V; label: ReactNode }[];
}) => (
  <DropdownMenu.RadioGroup
    aria-label={label}
    value={value}
    onValueChange={(next) => onChange(next as V)}
    className="flex flex-wrap gap-1 px-2 pt-0.5 pb-1"
  >
    {choices.map((choice) => (
      <DropdownMenu.RadioItem
        key={choice.value}
        value={choice.value}
        onSelect={(e) => e.preventDefault()}
        className="cursor-pointer select-none rounded-[7px] border border-line px-2 py-1 text-ink-2 text-xs outline-none data-highlighted:border-line-strong data-highlighted:bg-hover data-[state=checked]:border-blue data-[state=checked]:bg-blue-soft data-[state=checked]:font-medium data-[state=checked]:text-blue"
      >
        {choice.label}
      </DropdownMenu.RadioItem>
    ))}
  </DropdownMenu.RadioGroup>
);

export const MenuLabel = ({ children }: { children: ReactNode }) => (
  <DropdownMenu.Label className="px-2.5 pt-2 pb-1 font-medium text-ink-3 text-xs">{children}</DropdownMenu.Label>
);
export const MenuLine = () => <DropdownMenu.Separator className="-mx-1.5 my-1.5 h-px bg-line" />;

export function Dialog({
  open,
  onClose,
  title,
  description,
  children,
  footer,
  wide,
  dirty,
}: {
  open: boolean;
  onClose: () => void;
  title: ReactNode;
  description?: ReactNode;
  children?: ReactNode;
  footer?: ReactNode;
  wide?: boolean;
  /** 적던 것이 있다. 실수로 바깥이나 Esc를 눌러도 닫지 않는다 */
  dirty?: boolean;
}) {
  const stay = dirty ? (event: Event) => event.preventDefault() : undefined;
  return (
    <BaseDialog.Root open={open} onOpenChange={(next) => !next && onClose()}>
      <BaseDialog.Portal>
        <BaseDialog.Overlay className="fixed inset-0 z-50 bg-black/35 animate-in" />
        <BaseDialog.Content
          {...(description ? {} : { "aria-describedby": undefined })}
          onEscapeKeyDown={stay}
          onInteractOutside={stay}
          className={cn(
            "fixed top-1/2 left-1/2 z-50 flex max-h-[88dvh] w-[calc(100vw-2rem)] -translate-x-1/2 -translate-y-1/2 flex-col rounded-xl bg-surface shadow-pop outline-none",
            wide ? "max-w-4xl" : "max-w-lg",
          )}
        >
          <header className="flex items-start gap-3 px-6 pt-5 pb-3">
            <div className="min-w-0 flex-1">
              <BaseDialog.Title className="font-bold text-lg">{title}</BaseDialog.Title>
              {description && <BaseDialog.Description className="mt-1 text-ink-2 text-sm">{description}</BaseDialog.Description>}
            </div>
            <BaseDialog.Close
              aria-label="닫기"
              className="-mr-1.5 inline-flex size-8 items-center justify-center rounded-md text-ink-3 hover:bg-hover hover:text-ink"
            >
              <X className="size-4" />
            </BaseDialog.Close>
          </header>
          {children && <div className="min-h-0 flex-1 overflow-y-auto px-6 pt-1 pb-5">{children}</div>}
          {footer && <footer className="flex justify-end gap-2 border-line border-t px-6 py-3.5">{footer}</footer>}
        </BaseDialog.Content>
      </BaseDialog.Portal>
    </BaseDialog.Root>
  );
}

/** 되돌릴 수 없는 일을 하기 전에 한 번 더 묻는다. */
export function useConfirm(): [ReactNode, (ask: { title: string; body: string; action: string; run: () => void }) => void] {
  const [ask, setAsk] = useState<{ title: string; body: string; action: string; run: () => void } | null>(null);
  const element = (
    <AlertDialog.Root open={ask !== null} onOpenChange={(open) => !open && setAsk(null)}>
      <AlertDialog.Portal>
        <AlertDialog.Overlay className="fixed inset-0 z-50 bg-black/35 animate-in" />
        <AlertDialog.Content className="fixed top-1/2 left-1/2 z-50 w-[calc(100vw-2rem)] max-w-md -translate-x-1/2 -translate-y-1/2 rounded-xl bg-surface p-6 shadow-pop outline-none">
          <AlertDialog.Title className="font-bold text-lg">{ask?.title}</AlertDialog.Title>
          <AlertDialog.Description className="mt-2 text-ink-2 text-sm">{ask?.body}</AlertDialog.Description>
          <div className="mt-6 flex justify-end gap-2">
            <AlertDialog.Cancel asChild>
              <Button look="ghost">그만두기</Button>
            </AlertDialog.Cancel>
            <AlertDialog.Action asChild>
              <Button look="danger" onClick={ask?.run}>
                {ask?.action}
              </Button>
            </AlertDialog.Action>
          </div>
        </AlertDialog.Content>
      </AlertDialog.Portal>
    </AlertDialog.Root>
  );
  return [element, setAsk];
}
