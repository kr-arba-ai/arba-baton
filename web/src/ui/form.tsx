import { Check, ChevronDown } from "lucide-react";
import { Select as BaseSelect, Switch as BaseSwitch } from "radix-ui";
import { type ComponentProps, type ReactNode, useId } from "react";
import { cn } from "@/lib/cn";

const BOX =
  "w-full rounded-md border border-line-strong/80 bg-surface px-3 text-sm transition-colors placeholder:text-ink-3 hover:border-line-strong focus:border-blue focus:outline-2 focus:outline-blue/20 focus:outline-offset-0 disabled:opacity-50";

export const Input = ({ className, ...rest }: ComponentProps<"input">) => (
  <input className={cn(BOX, "h-9", className)} {...rest} />
);

/** 내용만큼 저절로 길어지는 입력칸. */
export const Textarea = ({ className, ...rest }: ComponentProps<"textarea">) => (
  <textarea className={cn(BOX, "field-sizing-content max-h-96 min-h-20 resize-none py-2 leading-relaxed", className)} {...rest} />
);

export function Field({
  label,
  hint,
  children,
  className,
}: {
  label: ReactNode;
  hint?: ReactNode;
  children: ReactNode;
  className?: string;
}) {
  return (
    // biome-ignore lint/a11y/noLabelWithoutControl: 입력칸이 children으로 들어온다
    <label className={cn("block", className)}>
      <span className="mb-1.5 block font-medium text-sm">{label}</span>
      {children}
      {hint && <span className="mt-1.5 block text-ink-3 text-xs">{hint}</span>}
    </label>
  );
}

export function Switch({
  checked,
  onChange,
  label,
  hint,
  disabled,
}: {
  checked: boolean;
  onChange: (checked: boolean) => void;
  label: ReactNode;
  hint?: ReactNode;
  disabled?: boolean;
}) {
  const id = useId();
  return (
    <div className="flex items-start justify-between gap-4 py-1">
      <label htmlFor={id} className="min-w-0 text-sm">
        <span className="font-medium">{label}</span>
        {hint && <span className="block text-ink-3 text-xs">{hint}</span>}
      </label>
      <BaseSwitch.Root
        id={id}
        checked={checked}
        onCheckedChange={onChange}
        disabled={disabled}
        className="mt-0.5 h-5 w-8.5 shrink-0 cursor-pointer rounded-full bg-line-strong transition-colors disabled:opacity-50 data-[state=checked]:bg-blue"
      >
        <BaseSwitch.Thumb className="block size-4 translate-x-0.5 rounded-full bg-white shadow transition-transform data-[state=checked]:translate-x-4" />
      </BaseSwitch.Root>
    </div>
  );
}

export interface Choice<V extends string> {
  value: V;
  label: ReactNode;
  hint?: ReactNode;
  disabled?: boolean;
}

export function Select<V extends string>({
  value,
  onChange,
  choices,
  label,
  prefix,
  className,
  placeholder,
}: {
  value: V;
  onChange: (value: V) => void;
  choices: Choice<V>[];
  label: string;
  /** 고른 값 앞에 흐리게 붙여 무엇을 고르는 칸인지 알려 주는 말 */
  prefix?: string;
  className?: string;
  placeholder?: string;
}) {
  const empty = "__empty__"; // Radix는 빈 글을 값으로 받지 않는다
  return (
    <BaseSelect.Root value={value || empty} onValueChange={(next) => onChange((next === empty ? "" : next) as V)}>
      <BaseSelect.Trigger
        aria-label={label}
        className={cn(BOX, "flex h-9 cursor-pointer items-center justify-between gap-2 text-left", className)}
      >
        {prefix && <span className="shrink-0 text-ink-3 text-xs">{prefix}</span>}
        <span className="min-w-0 flex-1 truncate">
          <BaseSelect.Value placeholder={placeholder} />
        </span>
        <ChevronDown className="size-4 shrink-0 text-ink-3" />
      </BaseSelect.Trigger>
      <BaseSelect.Portal>
        <BaseSelect.Content
          position="popper"
          sideOffset={6}
          className="z-60 max-h-(--radix-select-content-available-height) min-w-(--radix-select-trigger-width) overflow-hidden rounded-lg border border-line bg-surface shadow-pop animate-in"
        >
          <BaseSelect.Viewport className="p-1.5">
            {choices.map((choice) => (
              <BaseSelect.Item
                key={choice.value}
                value={choice.value || empty}
                disabled={choice.disabled}
                className="flex cursor-pointer select-none items-center gap-2 rounded-[7px] px-2.5 py-1.5 text-sm outline-none data-disabled:pointer-events-none data-highlighted:bg-hover data-disabled:opacity-45"
              >
                <span className="min-w-0 flex-1">
                  <BaseSelect.ItemText>{choice.label}</BaseSelect.ItemText>
                  {choice.hint && <span className="block text-ink-3 text-xs">{choice.hint}</span>}
                </span>
                <BaseSelect.ItemIndicator>
                  <Check className="size-4 text-blue" />
                </BaseSelect.ItemIndicator>
              </BaseSelect.Item>
            ))}
          </BaseSelect.Viewport>
        </BaseSelect.Content>
      </BaseSelect.Portal>
    </BaseSelect.Root>
  );
}

/** 몇 개 안 되는 것 중 하나 고르기. */
export function Segmented<V extends string>({
  value,
  onChange,
  choices,
  label,
  className,
}: {
  value: V;
  onChange: (value: V) => void;
  choices: Choice<V>[];
  label: string;
  className?: string;
}) {
  return (
    <div role="radiogroup" aria-label={label} className={cn("inline-flex rounded-md bg-sunken p-0.5", className)}>
      {choices.map((choice) => (
        <button
          key={choice.value}
          type="button"
          role="radio"
          aria-checked={value === choice.value}
          disabled={choice.disabled}
          onClick={() => onChange(choice.value)}
          className={cn(
            "h-7.5 flex-1 whitespace-nowrap rounded-[7px] px-3 text-ink-2 text-sm transition-colors hover:text-ink disabled:opacity-40",
            value === choice.value && "bg-surface font-medium text-ink shadow-card dark:bg-line-strong/70",
          )}
        >
          {choice.label}
        </button>
      ))}
    </div>
  );
}
