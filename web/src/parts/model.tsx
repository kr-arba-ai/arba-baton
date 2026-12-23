import { Cpu } from "lucide-react";
import { useState } from "react";
import { useNavigate } from "react-router";
import { modelName, money } from "@/lib/format";
import { useModels, useSettings } from "@/lib/hooks";
import type { Effort, Level, Model, Provider, RunOptions, Settings } from "@/lib/types";
import { MenuButton } from "@/ui/button";
import { type Choice, Select } from "@/ui/form";
import { Menu, MenuChoices, MenuItem, MenuLabel, MenuLine } from "@/ui/overlay";

/** 생각하는 정도. 얕은 것부터. 모델마다 이 가운데 몇 가지만 받는다. */
export const EFFORTS: { value: Level; label: string; hint: string }[] = [
  { value: "none", label: "끄기", hint: "생각하지 않고 바로 답합니다" },
  { value: "minimal", label: "최소", hint: "거의 생각하지 않습니다" },
  { value: "low", label: "낮음", hint: "빠르고 싸게. 간단한 일" },
  { value: "medium", label: "보통", hint: "대부분의 일" },
  { value: "high", label: "높음", hint: "어려운 일을 꼼꼼하게" },
  { value: "xhigh", label: "아주 높음", hint: "복잡한 코드와 긴 조사" },
  { value: "max", label: "최대", hint: "가장 느리고 비쌈" },
];
const COMMON: Level[] = ["low", "medium", "high", "xhigh", "max"];

export const effortLabel = (effort: Effort) => EFFORTS.find((e) => e.value === effort)?.label ?? "기본";

export const providerOf = (spec: string, providers: Provider[] = []) => providers.find((p) => spec.startsWith(`${p.id}:`));

/** 이름을 직접 적어 목록에 없는 모델은 무엇을 받는지 알 수 없으므로 흔한 정도를 모두 보여 준다. */
export const modelOf = (spec: string, providers: Provider[] = []): Model =>
  providers.flatMap((p) => p.models).find((m) => m.id === spec) ?? {
    id: spec,
    name: spec,
    efforts: COMMON,
    effort: "",
    light_effort: "",
    price: null,
  };

export const levelsOf = (model: Model): Choice<Effort>[] => EFFORTS.filter((e) => model.efforts.includes(e.value));

/** 판 번호를 뺀 이름. 같은 이름이 여럿이면 목록의 맨 앞이 가장 새것이고, 나머지는 지난 모델이다. */
const family = (name: string) => (/^(claude|gpt|gemini)-/.test(name) ? name.replace(/-\d+(?:[.-]\d+)*/, "") : name);

/** 100만 토큰의 단가를 한 줄로. */
export const priceText = ({ price }: Model) =>
  !price ? "" : price.output ? `100만 토큰에 읽기 ${money(price.input)}, 쓰기 ${money(price.output)}` : "무료";

/** 준비된 제공자의 모델과, 고른 모델이 생각할 정도. 정도는 그 모델의 것이라 다른 모델을 고르면 처음으로 돌아간다. */
export function ModelMenu({
  value,
  fallback,
  onChange,
}: {
  value: RunOptions;
  fallback: string;
  onChange: (options: RunOptions) => void;
}) {
  const { data: providers } = useModels();
  const { data: settings } = useSettings();
  const navigate = useNavigate();
  const [opened, setOpened] = useState(""); // 지난 모델까지 펼친 제공자
  const model = modelOf(value.model || fallback, providers);
  const usual: Effort = settings?.efforts[model.id] || model.effort;
  const effort = value.effort || usual; // 둘 다 비어 있으면 모델의 기본이 무엇인지 모르는 것이다
  const [, maker, name] = modelName(model.id).match(/^(Claude |Gemini )?(.*)$/) ?? [];
  const label = (
    <>
      <span className="max-sm:hidden">{maker}</span>
      {name || "모델"}
      {effort && model.efforts.length > 0 && <span className="text-ink-3 max-sm:hidden"> · {effortLabel(effort)}</span>}
    </>
  );
  return (
    <Menu align="start" className="w-76" trigger={<MenuButton icon={<Cpu />}>{label}</MenuButton>}>
      {model.efforts.length > 0 && (
        <>
          <MenuLabel>생각하는 정도</MenuLabel>
          <MenuChoices
            label="생각하는 정도"
            value={effort}
            onChange={(next) => onChange({ ...value, effort: next === usual ? "" : next })}
            choices={[...(usual ? [] : [{ value: "" as const, label: "기본" }]), ...levelsOf(model)]}
          />
          <p className="px-2.5 pb-1 text-ink-3 text-xs">
            {EFFORTS.find((e) => e.value === effort)?.hint ?? "모델에 정해진 대로 생각합니다"}
            {usual && ` · ${effort === usual ? "이 모델의 기본" : `기본은 ${effortLabel(usual)}`}`}
          </p>
          <MenuLine />
        </>
      )}
      {providers
        ?.filter((p) => p.ready && p.models.length)
        .map((p) => {
          const newest = new Map(p.models.toReversed().map((m) => [family(m.name), m.id]));
          const shown = p.models.filter(
            (m) => opened === p.id || newest.get(family(m.name)) === m.id || m.id === model.id || m.id === fallback,
          );
          return (
            <div key={p.id}>
              <MenuLabel>{p.name}</MenuLabel>
              {shown.map((m) => (
                <MenuItem
                  key={m.id}
                  checked={m.id === model.id}
                  onSelect={() => m.id !== model.id && onChange({ ...value, model: m.id, effort: "" })}
                >
                  <span className="flex items-baseline justify-between gap-3">
                    {modelName(m.id)}
                    {m.id === fallback && <span className="text-ink-3 text-xs">기본</span>}
                  </span>
                </MenuItem>
              ))}
              {shown.length < p.models.length && (
                <MenuItem keepOpen onSelect={() => setOpened(p.id)}>
                  <span className="text-ink-3">지난 모델 {p.models.length - shown.length}개 더 보기</span>
                </MenuItem>
              )}
            </div>
          );
        })}
      <MenuLine />
      <MenuItem onSelect={() => navigate("/settings")}>모델 연결 보기</MenuItem>
    </Menu>
  );
}

/** 모델마다 정해 둔 정도에서 하나를 바꾼 목록. 빈 값이면 정해 둔 것을 지운다. */
export function withEffort(efforts: Settings["efforts"], spec: string, effort: Effort): Settings["efforts"] {
  const { [spec]: _, ...others } = efforts;
  return effort ? { ...others, [spec]: effort } : others;
}

/** 모델 하나가 생각할 정도를 고른다. `usual`은 고르지 않았을 때의 정도다. 그것을 고르면 빈 값을 주어 따로 저장하지 않는다. */
export function EffortSelect({
  model,
  value,
  usual,
  onChange,
  ...rest
}: {
  model: Model;
  value: Effort | undefined;
  usual: Effort;
  onChange: (effort: Effort) => void;
  label: string;
  prefix?: string;
  className?: string;
}) {
  const chosen = value || usual;
  const levels = EFFORTS.filter((e) => e.value === chosen || model.efforts.includes(e.value)).map((e) => {
    if (!model.efforts.includes(e.value)) return { ...e, hint: "이 모델에 없어 가장 가까운 정도로 생각합니다" };
    return e.value === usual ? { ...e, label: `${e.label} (기본)` } : e;
  });
  return (
    <Select
      {...rest}
      value={chosen}
      onChange={(next: Effort) => onChange(next === usual ? "" : next)}
      choices={[...(usual ? [] : [{ value: "" as const, label: "기본", hint: "모델에 정해진 대로" }]), ...levels]}
    />
  );
}
