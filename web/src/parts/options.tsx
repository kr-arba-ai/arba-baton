import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Minus, Plus, ShieldCheck, SlidersHorizontal } from "lucide-react";
import type { ReactNode } from "react";
import { toast } from "sonner";
import { api } from "@/lib/api";
import { useModels, useSettings } from "@/lib/hooks";
import type { ApprovalMode, RunOptions } from "@/lib/types";
import { IconButton, MenuButton } from "@/ui/button";
import { Input, Switch } from "@/ui/form";
import { Menu, MenuItem, Popover } from "@/ui/overlay";
import { ModelMenu, modelOf, withEffort } from "./model";

export const APPROVALS: { value: ApprovalMode; label: string; hint: string }[] = [
  { value: "all", label: "계획부터 확인", hint: "계획을 보고 나서 시작합니다. 명령 실행처럼 조심할 일도 묻습니다" },
  { value: "risky", label: "위험한 일만 확인", hint: "계획은 바로 실행하고, 명령 실행과 외부 도구는 묻습니다" },
  { value: "none", label: "알아서 하기", hint: "파일을 한꺼번에 지우거나 바깥에 공개하는 일만 묻습니다" },
];

export function ApprovalMenu({ value, onChange }: { value: ApprovalMode; onChange: (value: ApprovalMode) => void }) {
  const chosen = APPROVALS.find((a) => a.value === value) ?? APPROVALS[0];
  return (
    <Menu align="start" className="w-80" trigger={<MenuButton icon={<ShieldCheck />}>{chosen?.label}</MenuButton>}>
      {APPROVALS.map((a) => (
        <MenuItem key={a.value} checked={a.value === value} onSelect={() => onChange(a.value)}>
          <span className="block font-medium">{a.label}</span>
          <span className="block text-ink-3 text-xs">{a.hint}</span>
        </MenuItem>
      ))}
    </Menu>
  );
}

function Stepper({
  value,
  min,
  max,
  onChange,
  label,
}: {
  value: number;
  min: number;
  max: number;
  onChange: (n: number) => void;
  label: string;
}) {
  return (
    <div className="flex items-center gap-1">
      <IconButton size="sm" label={`${label} 줄이기`} disabled={value <= min} onClick={() => onChange(value - 1)}>
        <Minus />
      </IconButton>
      <span className="tabular w-6 text-center font-medium text-sm">{value}</span>
      <IconButton size="sm" label={`${label} 늘리기`} disabled={value >= max} onClick={() => onChange(value + 1)}>
        <Plus />
      </IconButton>
    </div>
  );
}

const Line = ({ label, hint, children }: { label: string; hint?: string; children: ReactNode }) => (
  <div className="flex items-center justify-between gap-4 py-1">
    <div className="min-w-0 text-sm">
      <span className="font-medium">{label}</span>
      {hint && <span className="block text-ink-3 text-xs">{hint}</span>}
    </div>
    {children}
  </div>
);

/** 모델과 확인 방식을 뺀 나머지 선택. 입력창의 팝오버와 설정 화면이 함께 쓴다. */
export function OptionFields({ value, onChange }: { value: RunOptions; onChange: (options: RunOptions) => void }) {
  const set = (change: Partial<RunOptions>) => onChange({ ...value, ...change });
  return (
    <div className="space-y-1.5">
      <Line label="동시에 하는 단계" hint="서로 기다릴 필요가 없는 단계를 나란히 합니다">
        <Stepper label="동시에 하는 단계" value={value.max_parallel} min={1} max={8} onChange={(n) => set({ max_parallel: n })} />
      </Line>
      <Line label="예산" hint="닿으면 멈추고 묻습니다. 비우면 한도 없음">
        <div className="relative w-28">
          <span className="absolute top-1/2 left-3 -translate-y-1/2 text-ink-3 text-sm">$</span>
          <Input
            type="number"
            min={0}
            step="0.5"
            inputMode="decimal"
            aria-label="예산(달러)"
            className="pl-6"
            placeholder="없음"
            value={value.budget_usd ?? ""}
            onChange={(e) => set({ budget_usd: Number(e.target.value) > 0 ? Number(e.target.value) : null })}
          />
        </div>
      </Line>
      <div className="!my-3 h-px bg-line" />
      <Switch
        label="결과 확인과 검토"
        hint="단계마다 확인해 부족하면 고치게 하고, 끝에 전체를 봅니다"
        checked={value.review}
        onChange={(review) => set({ review })}
      />
      <Switch label="웹 검색" checked={value.web} onChange={(web) => set({ web })} />
      <Switch
        label="지식에서 찾기"
        hint="등록한 문서를 에이전트가 찾아봅니다"
        checked={value.knowledge}
        onChange={(knowledge) => set({ knowledge })}
      />
      <Switch
        label="개인정보 가리기"
        hint="이메일, 전화번호, API 키 같은 값을 표식으로 바꿔 모델에 보냅니다"
        checked={value.privacy}
        onChange={(privacy) => set({ privacy })}
      />
    </div>
  );
}

/** 입력창 아래의 선택 줄. */
export function OptionBar({ value, onChange }: { value: RunOptions; onChange: (options: RunOptions) => void }) {
  const queries = useQueryClient();
  const { data: settings } = useSettings();
  const { data: providers } = useModels();
  const save = useMutation({
    mutationFn: api.saveSettings,
    onSuccess: () => {
      queries.invalidateQueries({ queryKey: ["settings"] });
      toast.success("새 작업의 기본값으로 저장했습니다");
    },
  });
  if (!settings) return null;
  // 모델과 생각하는 정도의 기본값은 다른 선택과 따로 저장한다. 정도는 모델마다 하나씩 있다
  const { default_model, efforts } = settings;
  const model = modelOf(value.model || default_model, providers);
  const options: RunOptions = { ...value, model: "", effort: "" };
  const changed =
    model.id !== default_model ||
    (value.effort && value.effort !== (efforts[model.id] || model.effort)) ||
    JSON.stringify(options) !== JSON.stringify(settings.options);
  return (
    <>
      <ModelMenu value={value} fallback={default_model} onChange={onChange} />
      <ApprovalMenu value={value.approval} onChange={(approval) => onChange({ ...value, approval })} />
      <Popover
        className="w-88"
        trigger={
          <button
            type="button"
            aria-label="세부 설정"
            className="inline-flex size-8 items-center justify-center rounded-md text-ink-2 hover:bg-hover hover:text-ink data-[state=open]:bg-hover [&_svg]:size-4"
          >
            <SlidersHorizontal />
          </button>
        }
      >
        <OptionFields value={value} onChange={onChange} />
        {changed && (
          <button
            type="button"
            disabled={save.isPending}
            onClick={() =>
              save.mutate({
                default_model: model.id,
                efforts: value.effort ? withEffort(efforts, model.id, value.effort) : efforts,
                options,
              })
            }
            className="mt-3 w-full rounded-md bg-sunken py-2 text-center font-medium text-ink-2 text-sm hover:text-ink"
          >
            지금 고른 것을 기본값으로 저장
          </button>
        )}
      </Popover>
    </>
  );
}
