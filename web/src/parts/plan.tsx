import { ChevronRight, CornerDownRight, FileText, Plus, Trash2 } from "lucide-react";
import { useState } from "react";
import { cn } from "@/lib/cn";
import type { StepSpec } from "@/lib/types";
import { Button, IconButton } from "@/ui/button";
import { Field, Input, Select, Textarea } from "@/ui/form";
import { Dialog } from "@/ui/overlay";
import { AgentMark, useAgentName, useTeam } from "./agent";
import { Inline } from "./markdown";

/** 계획의 단계들. 누르면 자세한 지시를 펼친다. */
export function PlanOutline({ steps, className }: { steps: StepSpec[]; className?: string }) {
  const [open, setOpen] = useState<string | null>(null);
  const agentName = useAgentName();
  const titles = new Map(steps.map((s) => [s.id, s.title]));
  return (
    <ol className={cn("divide-y divide-line overflow-hidden rounded-lg border border-line", className)}>
      {steps.map((step) => (
        <li key={step.id}>
          <button
            type="button"
            aria-expanded={open === step.id}
            onClick={() => setOpen(open === step.id ? null : step.id)}
            className="flex w-full items-start gap-3 px-3.5 py-2.5 text-left hover:bg-hover"
          >
            <AgentMark id={step.role} className="mt-0.5" />
            <span className="min-w-0 flex-1">
              <span className="block font-medium text-sm">{step.title}</span>
              <span className="mt-0.5 flex flex-wrap items-center gap-x-3 gap-y-0.5 text-ink-3 text-xs">
                <span>{agentName(step.role)}</span>
                {step.after.length > 0 && (
                  <span className="flex items-center gap-1">
                    <CornerDownRight className="size-3" />
                    {step.after.map((id) => `‘${titles.get(id) ?? id}’`).join(", ")} 다음
                  </span>
                )}
                {step.outputs.map((path) => (
                  <span key={path} className="flex items-center gap-1">
                    <FileText className="size-3" />
                    {path}
                  </span>
                ))}
              </span>
            </span>
            <ChevronRight
              className={cn("mt-1.5 size-4 shrink-0 text-ink-3 transition-transform", open === step.id && "rotate-90")}
            />
          </button>
          {open === step.id && (
            <div className="space-y-2.5 px-3.5 pb-3.5 pl-13.5 text-ink-2 text-sm">
              <p className="whitespace-pre-line">
                <Inline text={step.instruction} />
              </p>
              {step.done_when && (
                <p>
                  <b className="font-medium text-ink">다 됐다고 볼 기준</b>
                  <br />
                  <Inline text={step.done_when} />
                </p>
              )}
            </div>
          )}
        </li>
      ))}
    </ol>
  );
}

const blank = (n: number): StepSpec => ({
  id: `added_${n}`,
  title: "",
  role: "",
  instruction: "",
  after: [],
  outputs: [],
  done_when: "",
});

/** 계획을 직접 고치는 창. 단계를 지우면 그 단계를 기다리던 것도 함께 고친다. */
export function PlanEditor({
  open,
  steps: original,
  onClose,
  onSave,
  busy,
  problems,
}: {
  open: boolean;
  steps: StepSpec[];
  onClose: () => void;
  onSave: (steps: StepSpec[]) => void;
  busy: boolean;
  problems: string[];
}) {
  const [steps, setSteps] = useState(original);
  const { data: team } = useTeam();
  const members = (team?.agents ?? []).filter((a) => a.enabled && !a.staff).map((a) => ({ value: a.id, label: a.name }));
  const patch = (id: string, change: Partial<StepSpec>) =>
    setSteps((now) => now.map((s) => (s.id === id ? { ...s, ...change } : s)));
  const remove = (id: string) =>
    setSteps((now) => now.filter((s) => s.id !== id).map((s) => ({ ...s, after: s.after.filter((d) => d !== id) })));
  const add = () => {
    const n = 1 + Math.max(0, ...steps.map((s) => Number(s.id.match(/^added_(\d+)$/)?.[1] ?? 0)));
    setSteps((now) => [...now, { ...blank(n), role: members[0]?.value ?? "" }]);
  };
  const complete = steps.length > 0 && steps.every((s) => s.title.trim() && s.instruction.trim() && s.role);

  return (
    <Dialog
      open={open}
      onClose={onClose}
      wide
      title="계획 고치기"
      description="단계를 더하거나 빼고, 맡을 팀원과 지시를 바꿀 수 있습니다."
      footer={
        <>
          <Button look="ghost" onClick={onClose}>
            그만두기
          </Button>
          <Button look="primary" busy={busy} disabled={!complete} onClick={() => onSave(steps)}>
            이대로 시작하기
          </Button>
        </>
      }
    >
      {problems.length > 0 && (
        <ul
          role="alert"
          className="mb-4 list-disc space-y-1 rounded-lg border border-red-line bg-red-soft py-3 pr-4 pl-8 text-red text-sm"
        >
          {problems.map((p) => (
            <li key={p}>
              <Inline text={p} />
            </li>
          ))}
        </ul>
      )}
      <ol className="space-y-4">
        {steps.map((step, i) => (
          <li key={step.id} className="rounded-lg border border-line p-4">
            <div className="flex items-center gap-2.5">
              <span className="tabular flex size-6 shrink-0 items-center justify-center rounded-full bg-sunken font-semibold text-ink-2 text-xs">
                {i + 1}
              </span>
              <Input
                aria-label="할 일"
                placeholder="할 일"
                value={step.title}
                onChange={(e) => patch(step.id, { title: e.target.value })}
                className="font-medium"
              />
              <Select
                label="맡을 팀원"
                className="w-32"
                value={step.role}
                onChange={(role) => patch(step.id, { role })}
                choices={members}
              />
              <IconButton label="이 단계 빼기" onClick={() => remove(step.id)} disabled={steps.length === 1}>
                <Trash2 />
              </IconButton>
            </div>
            <div className="mt-3 grid gap-3 sm:grid-cols-2">
              <Field label="지시" className="sm:col-span-2">
                <Textarea value={step.instruction} onChange={(e) => patch(step.id, { instruction: e.target.value })} />
              </Field>
              <Field label="만들 파일" hint="여러 개면 쉼표로 나눕니다">
                <Input
                  value={step.outputs.join(", ")}
                  onChange={(e) => patch(step.id, { outputs: e.target.value.split(",").map((o) => o.trimStart()) })}
                  onBlur={() => patch(step.id, { outputs: step.outputs.map((o) => o.trim()).filter(Boolean) })}
                />
              </Field>
              <Field label="다 됐다고 볼 기준">
                <Input value={step.done_when} onChange={(e) => patch(step.id, { done_when: e.target.value })} />
              </Field>
              {steps.length > 1 && (
                <fieldset className="sm:col-span-2">
                  <legend className="mb-1.5 font-medium text-sm">먼저 끝나야 하는 단계</legend>
                  <div className="flex flex-wrap gap-1.5">
                    {steps
                      .filter((other) => other.id !== step.id)
                      .map((other) => {
                        const on = step.after.includes(other.id);
                        return (
                          <button
                            key={other.id}
                            type="button"
                            aria-pressed={on}
                            onClick={() =>
                              patch(step.id, { after: on ? step.after.filter((d) => d !== other.id) : [...step.after, other.id] })
                            }
                            className={cn(
                              "max-w-64 truncate rounded-full border border-line-strong px-3 py-1 text-ink-2 text-xs hover:bg-hover",
                              on && "border-blue bg-blue-soft font-medium text-blue hover:bg-blue-soft",
                            )}
                          >
                            {other.title || "이름 없는 단계"}
                          </button>
                        );
                      })}
                  </div>
                </fieldset>
              )}
            </div>
          </li>
        ))}
      </ol>
      <Button className="mt-4 w-full" icon={<Plus />} onClick={add} disabled={steps.length >= 12}>
        단계 더하기
      </Button>
    </Dialog>
  );
}
