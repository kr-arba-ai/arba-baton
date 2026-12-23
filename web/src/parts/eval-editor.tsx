import { Plus, Trash2, X } from "lucide-react";
import { useState } from "react";
import type { Check, EvalCase } from "@/lib/types";
import { Button, IconButton } from "@/ui/button";
import { Field, Input, Select, Textarea } from "@/ui/form";
import { Dialog } from "@/ui/overlay";

export interface SetDraft {
  name: string;
  description: string;
  cases: EvalCase[];
}

/** 통과 기준의 종류와, 처음 골랐을 때의 빈 값. */
export const CHECKS: Record<Check["type"], { label: string; blank: Check }> = {
  contains: { label: "이 말이 들어 있다", blank: { type: "contains", text: "" } },
  not_contains: { label: "이 말이 없다", blank: { type: "not_contains", text: "" } },
  regex: { label: "정규식과 맞는다", blank: { type: "regex", pattern: "" } },
  file: { label: "파일을 만들었다", blank: { type: "file", path: "", text: "" } },
  judge: { label: "검토 모델이 확인한다", blank: { type: "judge", criterion: "" } },
};

/** 기준 하나를 사람이 읽는 말로. */
export function describeCheck(check: Check): string {
  switch (check.type) {
    case "contains":
      return `답에 있어야 할 말: ${check.text}`;
    case "not_contains":
      return `답에 없어야 할 말: ${check.text}`;
    case "regex":
      return `답이 맞아야 할 정규식: ${check.pattern}`;
    case "file":
      return `만들어야 할 파일: ${check.path}${check.text ? ` (“${check.text}” 포함)` : ""}`;
    case "judge":
      return check.criterion;
  }
}

const filled = (check: Check) =>
  Boolean(
    check.type === "regex"
      ? check.pattern
      : check.type === "file"
        ? check.path
        : check.type === "judge"
          ? check.criterion
          : check.text,
  );

/** 문제 묶음을 만들고 고친다. */
export function SetEditor({
  initial,
  busy,
  onClose,
  onSave,
}: {
  initial: SetDraft;
  busy: boolean;
  onClose: () => void;
  onSave: (set: SetDraft) => void;
}) {
  const [draft, setDraft] = useState<SetDraft>(initial.cases.length ? initial : { ...initial, cases: [blankCase()] });
  const patchCase = (n: number, change: Partial<EvalCase>) =>
    setDraft({ ...draft, cases: draft.cases.map((c, i) => (i === n ? { ...c, ...change } : c)) });
  const ready =
    draft.name.trim() &&
    draft.cases.every((c) => c.name.trim() && c.goal.trim() && c.checks.length > 0 && c.checks.every(filled));
  return (
    <Dialog
      open
      wide
      onClose={onClose}
      title={initial.name ? "문제 고치기" : "문제 묶음 만들기"}
      footer={
        <>
          <Button look="ghost" onClick={onClose}>
            그만두기
          </Button>
          <Button look="primary" busy={busy} disabled={!ready} onClick={() => onSave(draft)}>
            저장
          </Button>
        </>
      }
    >
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="이름">
          <Input value={draft.name} onChange={(e) => setDraft({ ...draft, name: e.target.value })} />
        </Field>
        <Field label="설명">
          <Input
            placeholder="무엇을 확인하는 문제들인지"
            value={draft.description}
            onChange={(e) => setDraft({ ...draft, description: e.target.value })}
          />
        </Field>
      </div>
      <ol className="mt-6 space-y-4">
        {draft.cases.map((item, n) => (
          <li key={item.id || n} className="rounded-xl border border-line p-4">
            <div className="mb-3 flex items-center gap-2.5">
              <span className="tabular flex size-6 shrink-0 items-center justify-center rounded-full bg-sunken font-medium text-ink-2 text-xs">
                {n + 1}
              </span>
              <Input
                aria-label="문제 이름"
                placeholder="문제 이름"
                value={item.name}
                onChange={(e) => patchCase(n, { name: e.target.value })}
                className="font-medium"
              />
              <IconButton
                label="문제 빼기"
                disabled={draft.cases.length === 1}
                onClick={() => setDraft({ ...draft, cases: draft.cases.filter((_, i) => i !== n) })}
              >
                <Trash2 />
              </IconButton>
            </div>
            <Field label="맡길 일">
              <Textarea value={item.goal} onChange={(e) => patchCase(n, { goal: e.target.value })} className="min-h-16" />
            </Field>
            <p className="mt-4 mb-1.5 font-medium text-sm">통과 기준 (모두 만족해야 통과)</p>
            <Checks value={item.checks} onChange={(checks) => patchCase(n, { checks })} />
          </li>
        ))}
      </ol>
      <Button className="mt-4" icon={<Plus />} onClick={() => setDraft({ ...draft, cases: [...draft.cases, blankCase()] })}>
        문제 더하기
      </Button>
    </Dialog>
  );
}

const blankCase = (): EvalCase => ({ id: "", name: "", goal: "", checks: [{ type: "contains", text: "" }] });

function Checks({ value, onChange }: { value: Check[]; onChange: (checks: Check[]) => void }) {
  const patch = (n: number, check: Check) => onChange(value.map((c, i) => (i === n ? check : c)));
  return (
    <div className="space-y-2">
      {value.map((check, n) => (
        <div key={n} className="flex flex-wrap items-start gap-2 sm:flex-nowrap">
          <Select
            label="기준의 종류"
            className="w-48 shrink-0"
            value={check.type}
            onChange={(type) => patch(n, CHECKS[type].blank)}
            choices={(Object.keys(CHECKS) as Check["type"][]).map((type) => ({ value: type, label: CHECKS[type].label }))}
          />
          <CheckFields check={check} onChange={(next) => patch(n, next)} />
          <IconButton label="기준 빼기" disabled={value.length === 1} onClick={() => onChange(value.filter((_, i) => i !== n))}>
            <X />
          </IconButton>
        </div>
      ))}
      <button
        type="button"
        onClick={() => onChange([...value, { type: "contains", text: "" }])}
        className="flex items-center gap-1.5 py-1 text-ink-2 text-sm hover:text-ink"
      >
        <Plus className="size-4" /> 기준 더하기
      </button>
    </div>
  );
}

function CheckFields({ check, onChange }: { check: Check; onChange: (check: Check) => void }) {
  switch (check.type) {
    case "contains":
    case "not_contains":
      return (
        <Input
          aria-label="찾을 말"
          placeholder="찾을 말"
          value={check.text}
          onChange={(e) => onChange({ ...check, text: e.target.value })}
        />
      );
    case "regex":
      return (
        <Input
          aria-label="정규식"
          placeholder="예: 5,?050"
          value={check.pattern}
          onChange={(e) => onChange({ ...check, pattern: e.target.value })}
          className="font-mono"
        />
      );
    case "file":
      return (
        <>
          <Input
            aria-label="파일 경로"
            placeholder="파일 경로. 예: hello.py"
            value={check.path}
            onChange={(e) => onChange({ ...check, path: e.target.value })}
          />
          <Input
            aria-label="파일에 들어 있어야 할 말"
            placeholder="들어 있어야 할 말(선택)"
            value={check.text}
            onChange={(e) => onChange({ ...check, text: e.target.value })}
          />
        </>
      );
    case "judge":
      return (
        <Textarea
          aria-label="검토 모델이 볼 기준"
          placeholder="예: 파일이 없다는 것을 분명히 말했고, 내용을 지어내지 않았다"
          value={check.criterion}
          onChange={(e) => onChange({ ...check, criterion: e.target.value })}
          className="min-h-9"
        />
      );
  }
}
