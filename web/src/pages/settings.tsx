import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowDown, ArrowUp, Bell, Check, ChevronRight, Copy, ExternalLink, Plus, RefreshCw, X } from "lucide-react";
import { type ComponentProps, type ReactNode, useState } from "react";
import { toast } from "sonner";
import { api } from "@/lib/api";
import { cn } from "@/lib/cn";
import { modelName, money } from "@/lib/format";
import { useModels, useSaved, useSaveSettings, useSettings, useTitle } from "@/lib/hooks";
import { applyTheme, savedTheme, type Theme } from "@/lib/theme";
import type { Provider, Settings } from "@/lib/types";
import { EffortSelect, levelsOf, modelOf, priceText, withEffort } from "@/parts/model";
import { APPROVALS, OptionFields } from "@/parts/options";
import { Button, IconButton } from "@/ui/button";
import { Badge, Card, Loading, Page, PageHeader, Problem } from "@/ui/display";
import { type Choice, Field, Input, Segmented, Select, Switch, Textarea } from "@/ui/form";

type Values = Partial<Omit<Settings, "about">>;

export function Component() {
  useTitle("설정 · 바톤");
  const { data: settings, error, refetch } = useSettings();
  const { data: providers } = useModels();
  const save = useSaveSettings();
  return (
    <Page className="max-w-3xl">
      <PageHeader title="설정" description="바꾸면 바로 저장되고, 새로 맡기는 작업부터 적용됩니다." />
      {error && <Problem error={error} retry={refetch} />}
      {!settings && !error && <Loading />}
      {settings && (
        <div className="space-y-9">
          <Providers efforts={settings.efforts} onSave={save.mutate} />
          <Models settings={settings} providers={providers ?? []} onSave={save.mutate} />
          <Section title="새 작업의 기본값" hint="작업을 맡길 때 입력창 아래에서 그때그때 바꿀 수 있습니다.">
            <Card className="p-5">
              <Row label="확인" hint={APPROVALS.find((a) => a.value === settings.options.approval)?.hint}>
                <Select
                  label="확인"
                  className="w-44"
                  value={settings.options.approval}
                  onChange={(approval) => save.mutate({ options: { ...settings.options, approval } })}
                  choices={APPROVALS.map(({ value, label }) => ({ value, label }))}
                />
              </Row>
              <OptionFields value={settings.options} onChange={(options) => save.mutate({ options })} />
            </Card>
          </Section>
          <Knowledge settings={settings} providers={providers ?? []} onSave={save.mutate} />
          <Prices prices={settings.prices} providers={providers ?? []} onSave={(prices) => save.mutate({ prices })} />
          <Screen />
          <About about={settings.about} />
        </div>
      )}
    </Page>
  );
}

const Section = ({
  title,
  hint,
  action,
  children,
}: {
  title: string;
  hint?: string;
  action?: ReactNode;
  children: ReactNode;
}) => (
  <section>
    <div className="mb-3 flex items-end justify-between gap-4">
      <div>
        <h2 className="font-semibold">{title}</h2>
        {hint && <p className="text-ink-3 text-sm">{hint}</p>}
      </div>
      {action}
    </div>
    {children}
  </section>
);

const Row = ({ label, hint, children }: { label: string; hint?: ReactNode; children: ReactNode }) => (
  <div className="flex flex-wrap items-center justify-between gap-x-6 gap-y-2 py-1.5">
    <div className="min-w-0 flex-1 basis-52 text-sm">
      <p className="font-medium">{label}</p>
      {hint && <p className="text-ink-3 text-xs">{hint}</p>}
    </div>
    {children}
  </div>
);

/** 제공자를 펼치면 그 모델들이 보인다. 고를 수 있는 단계가 모델마다 달라서 평소 생각할 정도를 하나씩 정한다. */
function Providers({ efforts, onSave }: { efforts: Settings["efforts"]; onSave: (values: Values) => void }) {
  const queries = useQueryClient();
  const { data: providers, error } = useModels();
  const again = useMutation({
    mutationFn: () => api.models(true),
    onSuccess: (found) => queries.setQueryData(["models"], found),
  });
  return (
    <Section
      title="모델 연결"
      hint="API 키는 이 PC의 .env 파일에 적습니다. 화면이나 DB에는 저장하지 않습니다. 펼치면 모델마다 평소 생각하는 정도를 정할 수 있습니다."
      action={
        <Button size="sm" icon={<RefreshCw />} busy={again.isPending} onClick={() => again.mutate()}>
          다시 확인
        </Button>
      }
    >
      {error && <Problem error={error} />}
      <Card className="divide-y divide-line">
        {providers?.map((p) =>
          p.ready && p.models.length ? (
            <details key={p.id} className="group">
              <summary className="flex cursor-pointer list-none items-center gap-4 px-5 py-3 hover:bg-hover [&::-webkit-details-marker]:hidden">
                <ProviderState provider={p} />
                <Badge>모델 {p.models.length}개</Badge>
                <ChevronRight className="-ml-1.5 size-4 shrink-0 text-ink-3 transition-transform group-open:rotate-90" />
              </summary>
              <ul className="border-line border-t bg-sunken/50 px-5 py-1.5 sm:pl-15">
                {p.models.map((m) => (
                  <li key={m.id} className="flex min-h-11 items-center gap-4 py-1 text-sm">
                    <div className="min-w-0 flex-1">
                      <p className="truncate font-medium">{modelName(m.id)}</p>
                      <p className="text-ink-3 text-xs">{priceText(m)}</p>
                    </div>
                    {m.efforts.length > 0 && (
                      <EffortSelect
                        label={`${modelName(m.id)} 생각하는 정도`}
                        className="w-36 shrink-0"
                        model={m}
                        value={efforts[m.id]}
                        usual={m.effort}
                        onChange={(effort) => onSave({ efforts: withEffort(efforts, m.id, effort) })}
                      />
                    )}
                  </li>
                ))}
              </ul>
            </details>
          ) : (
            <div key={p.id} className="flex items-center gap-4 px-5 py-3">
              <ProviderState provider={p} />
            </div>
          ),
        ) ?? <Loading />}
      </Card>
    </Section>
  );
}

const ProviderState = ({ provider: p }: { provider: Provider }) => (
  <>
    <span
      className={cn(
        "flex size-6 shrink-0 items-center justify-center rounded-full [&_svg]:size-3.5",
        p.ready ? "bg-green-soft text-green" : "bg-sunken text-ink-3",
      )}
    >
      {p.ready ? <Check strokeWidth={3} /> : <X strokeWidth={2.5} />}
    </span>
    <div className="min-w-0 flex-1 text-sm">
      <p className="font-medium">{p.name}</p>
      <p className={cn("text-ink-3 text-xs", p.ready && "truncate")} title={p.detail}>
        {p.detail || (p.ready ? "연결됨" : `필요한 것: ${p.needs}`)}
      </p>
    </div>
  </>
);

/** 준비된 제공자의 모델. 지금 고른 것이 목록에 없어도 사라지지 않게 더한다. */
function modelChoices(providers: Provider[], chosen: string[]): Choice<string>[] {
  const choices: Choice<string>[] = providers
    .filter((p) => p.ready)
    .flatMap((p) =>
      p.models.map((m) => ({ value: m.id, label: modelName(m.id), hint: [p.name, priceText(m)].filter(Boolean).join(" · ") })),
    );
  for (const spec of chosen)
    if (spec && !choices.some((c) => c.value === spec))
      choices.push({ value: spec, label: modelName(spec), hint: "지금 연결되지 않은 모델" });
  return choices;
}

/** 모델의 쓰임새 하나. 모델과 그 모델이 생각할 정도를 두 칸에 나란히, 좁은 화면에서는 위아래로 놓는다. */
const Role = ({ label, hint, children }: { label: string; hint: string; children: ReactNode }) => (
  <div>
    <p className="font-medium text-sm">{label}</p>
    <p className="text-ink-3 text-xs">{hint}</p>
    <div className="mt-2 grid gap-2 sm:grid-cols-2">{children}</div>
  </div>
);

const Think = ({ className, ...rest }: ComponentProps<typeof EffortSelect>) =>
  rest.model.efforts.length > 0 ? (
    <EffortSelect prefix="생각하는 정도" className={className} {...rest} />
  ) : (
    <p className={cn("self-center text-ink-3 text-xs", className)}>생각하는 정도를 고를 수 없는 모델</p>
  );

function Models({
  settings,
  providers,
  onSave,
}: {
  settings: Settings;
  providers: Provider[];
  onSave: (values: Values) => void;
}) {
  const { default_model, light_model, light_effort, fallback_models, fallback_efforts, efforts } = settings;
  const [main, light] = [modelOf(default_model, providers), modelOf(light_model, providers)];
  const choices = modelChoices(providers, [default_model, light_model, ...fallback_models]);
  const rest = choices.filter((c) => !fallback_models.includes(c.value));
  const move = (from: number, to: number) => {
    const next = [...fallback_models];
    next.splice(to, 0, ...next.splice(from, 1));
    onSave({ fallback_models: next });
  };
  const drop = (spec: string) =>
    onSave({
      fallback_models: fallback_models.filter((s) => s !== spec),
      fallback_efforts: withEffort(fallback_efforts, spec, ""),
    });
  return (
    <Section title="모델" hint="생각하는 정도를 높일수록 꼼꼼하고 느립니다. 고를 수 있는 정도는 모델마다 다릅니다.">
      <Card className="space-y-6 p-5">
        <Role label="기본 모델" hint="계획, 실행, 보고에 씁니다">
          <Select
            label="기본 모델"
            value={default_model}
            onChange={(value) => onSave({ default_model: value })}
            choices={choices}
          />
          <Think
            label="기본 모델이 생각하는 정도"
            model={main}
            value={efforts[main.id]}
            usual={main.effort}
            onChange={(effort) => onSave({ efforts: withEffort(efforts, main.id, effort) })}
          />
        </Role>
        <Role
          label="가벼운 모델"
          hint="결과 확인, 긴 대화 줄이기, 평가 채점에 씁니다. 다른 회사 모델로 하는 작업에는 그 회사의 가벼운 모델을 같은 정도로 씁니다"
        >
          <Select
            label="가벼운 모델"
            value={light_model}
            onChange={(value) => {
              const kept = levelsOf(modelOf(value, providers)).some((e) => e.value === light_effort);
              onSave({ light_model: value, light_effort: kept ? light_effort : "" });
            }}
            choices={choices}
          />
          <Think
            label="가벼운 모델이 생각하는 정도"
            model={light}
            value={light_effort}
            usual={light.light_effort}
            onChange={(effort) => onSave({ light_effort: effort })}
          />
        </Role>
        <Role
          label="대신 쓸 모델"
          hint="고른 모델이 답하지 않으면 위에서부터 차례로 넘어갑니다. 로컬 모델로 하던 작업은 다른 로컬 모델로만 넘어갑니다"
        >
          {fallback_models.length > 0 && (
            <ol className="divide-y divide-line rounded-lg border border-line sm:col-span-2">
              {fallback_models.map((spec, i) => {
                const model = modelOf(spec, providers);
                return (
                  <li key={spec} className="flex flex-wrap items-center gap-1 py-1.5 pr-1.5 pl-3.5 text-sm">
                    <span className="tabular mr-2 text-ink-3 text-xs">{i + 1}</span>
                    <span className="min-w-0 flex-1 truncate">{modelName(spec)}</span>
                    <Think
                      label={`${modelName(spec)} 대신 쓸 때 생각하는 정도`}
                      className="w-56 max-sm:order-last max-sm:w-full"
                      model={model}
                      value={fallback_efforts[spec]}
                      usual={efforts[spec] || model.effort}
                      onChange={(effort) => onSave({ fallback_efforts: withEffort(fallback_efforts, spec, effort) })}
                    />
                    <IconButton size="sm" label="위로" disabled={i === 0} onClick={() => move(i, i - 1)}>
                      <ArrowUp />
                    </IconButton>
                    <IconButton
                      size="sm"
                      label="아래로"
                      disabled={i === fallback_models.length - 1}
                      onClick={() => move(i, i + 1)}
                    >
                      <ArrowDown />
                    </IconButton>
                    <IconButton size="sm" label="빼기" onClick={() => drop(spec)}>
                      <X />
                    </IconButton>
                  </li>
                );
              })}
            </ol>
          )}
          <Select
            label="대신 쓸 모델 더하기"
            value=""
            onChange={(value) => value && onSave({ fallback_models: [...fallback_models, value] })}
            choices={[{ value: "", label: "더하기", disabled: true }, ...rest]}
          />
        </Role>
      </Card>
    </Section>
  );
}

/** 지식에 답하고 위키를 정리하는 모델과, 위키를 쓸 때 지킬 것. */
function Knowledge({
  settings,
  providers,
  onSave,
}: {
  settings: Settings;
  providers: Provider[];
  onSave: (values: Values) => void;
}) {
  const { default_model, knowledge_model, knowledge_effort, wiki_auto, wiki_rules } = settings;
  const [rules, setRules] = useState(wiki_rules);
  const model = modelOf(knowledge_model || default_model, providers);
  const usual = knowledge_model ? model.effort : settings.efforts[model.id] || model.effort;
  return (
    <Section title="지식" hint="등록한 문서에 묻고, 문서를 위키로 정리할 때 씁니다.">
      <Card className="space-y-5 p-5">
        <Role label="지식 모델" hint="문서를 많이 읽으므로 가벼운 모델이나 로컬 모델을 따로 골라 두면 사용량이 줄어듭니다">
          <Select
            label="지식 모델"
            value={knowledge_model}
            onChange={(value) => {
              const kept = levelsOf(modelOf(value || default_model, providers)).some((e) => e.value === knowledge_effort);
              onSave({ knowledge_model: value, knowledge_effort: kept ? knowledge_effort : "" });
            }}
            choices={[
              { value: "", label: "기본 모델과 같게", hint: modelName(default_model) },
              ...modelChoices(providers, [knowledge_model]),
            ]}
          />
          <Think
            label="지식 모델이 생각하는 정도"
            model={model}
            value={knowledge_effort}
            usual={usual}
            onChange={(effort) => onSave({ knowledge_effort: effort })}
          />
        </Role>
        <Switch
          label="문서를 등록하면 바로 위키에 반영"
          hint="끄면 지식 화면에서 직접 누를 때만 정리합니다. 문서 하나에 모델을 보통 대여섯 번 부릅니다"
          checked={wiki_auto}
          onChange={(checked) => onSave({ wiki_auto: checked })}
        />
        <Field label="위키를 쓸 때 지킬 것" hint="말투, 꼭 나눠 적을 것, 빼야 할 것처럼 글마다 지켜야 하는 규칙을 적습니다">
          <Textarea
            maxLength={4000}
            value={rules}
            placeholder="예: 존댓말로 쓴다. 담당 팀은 글마다 맨 위에 적는다."
            onChange={(e) => setRules(e.target.value)}
            onBlur={() => rules !== wiki_rules && onSave({ wiki_rules: rules })}
          />
        </Field>
      </Card>
    </Section>
  );
}

/** 기본 요금표에 없는 모델이나 따로 계약한 단가. */
function Prices({
  prices,
  providers,
  onSave,
}: {
  prices: Settings["prices"];
  providers: Provider[];
  onSave: (prices: Settings["prices"]) => void;
}) {
  const [model, setModel] = useState("");
  const [input, setInput] = useState("");
  const [output, setOutput] = useState("");
  const known = providers.flatMap((p) => p.models);
  const without = known.filter((m) => !m.price && !m.id.startsWith("demo:"));
  const add = () => {
    onSave({ ...prices, [model.trim()]: { input: Number(input), output: Number(output) } });
    setModel("");
    setInput("");
    setOutput("");
  };
  return (
    <Section
      title="요금"
      hint="예산과 사용량은 모델 회사가 공개한 API 단가로 셈합니다. 단가가 없거나 다르게 계약한 모델만 여기에 적습니다."
    >
      <Card className="p-5">
        {Object.keys(prices).length > 0 && (
          <ul className="mb-4 divide-y divide-line rounded-lg border border-line">
            {Object.entries(prices).map(([spec, price]) => (
              <li key={spec} className="flex items-center gap-3 py-1 pr-1.5 pl-3.5 text-sm">
                <span className="min-w-0 flex-1 truncate">{spec}</span>
                <span className="tabular text-ink-2 text-xs">
                  읽기 {money(price.input)} · 쓰기 {money(price.output)}
                </span>
                <IconButton
                  size="sm"
                  label="지우기"
                  onClick={() => onSave(Object.fromEntries(Object.entries(prices).filter(([key]) => key !== spec)))}
                >
                  <X />
                </IconButton>
              </li>
            ))}
          </ul>
        )}
        <form
          className="flex flex-wrap items-center gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            add();
          }}
        >
          <Input
            aria-label="모델"
            placeholder="제공자:모델. 예: ollama:qwen3"
            list="models-without-price"
            value={model}
            onChange={(e) => setModel(e.target.value)}
            className="min-w-52 flex-1"
          />
          <datalist id="models-without-price">
            {without.map((m) => (
              <option key={m.id} value={m.id} />
            ))}
          </datalist>
          <Input
            type="number"
            min={0}
            step="any"
            aria-label="읽기 단가(100만 토큰에 달러)"
            placeholder="읽기 $"
            value={input}
            onChange={(e) => setInput(e.target.value)}
            className="w-24"
          />
          <Input
            type="number"
            min={0}
            step="any"
            aria-label="쓰기 단가(100만 토큰에 달러)"
            placeholder="쓰기 $"
            value={output}
            onChange={(e) => setOutput(e.target.value)}
            className="w-24"
          />
          <Button type="submit" icon={<Plus />} disabled={!/^[\w-]+:.+/.test(model.trim()) || !input || !output}>
            더하기
          </Button>
        </form>
        <p className="mt-2 text-ink-3 text-xs">100만 토큰에 몇 달러인지 적습니다.</p>
      </Card>
    </Section>
  );
}

function Screen() {
  const [theme, setTheme] = useState<Theme>(savedTheme);
  const [notify, setNotify] = useSaved("notify", false);
  const [permission, setPermission] = useState(() => ("Notification" in window ? Notification.permission : "denied"));
  const toggle = async (on: boolean) => {
    if (on && permission !== "granted") {
      const answer = "Notification" in window ? await Notification.requestPermission() : "denied";
      setPermission(answer);
      if (answer !== "granted") {
        toast.error("브라우저가 알림을 막고 있습니다. 주소창 왼쪽의 사이트 설정에서 허용해 주세요");
        return;
      }
    }
    setNotify(on);
  };
  return (
    <Section title="화면" hint="이 브라우저에만 저장됩니다.">
      <Card className="space-y-1.5 p-5">
        <Row label="밝기">
          <Segmented
            label="밝기"
            value={theme}
            onChange={(next) => {
              setTheme(next);
              applyTheme(next);
            }}
            choices={[
              { value: "light", label: "밝게" },
              { value: "dark", label: "어둡게" },
              { value: "system", label: "PC 설정대로" },
            ]}
          />
        </Row>
        <Switch
          label={
            <span className="inline-flex items-center gap-1.5">
              <Bell className="size-4 text-ink-3" /> 바탕 화면 알림
            </span>
          }
          hint="다른 창을 보고 있을 때 작업이 끝나거나 답이 필요하면 알립니다"
          checked={notify && permission === "granted"}
          onChange={toggle}
        />
      </Card>
    </Section>
  );
}

function About({ about }: { about: Settings["about"] }) {
  const { data: health } = useQuery({ queryKey: ["health"], queryFn: api.health, refetchInterval: 30_000 });
  const address = `${window.location.origin}/mcp`;
  return (
    <Section title="이 서버">
      <Card className="p-5">
        <dl className="grid grid-cols-[auto_1fr] gap-x-6 gap-y-2 text-sm [&>dt]:text-ink-3">
          <dt>버전</dt>
          <dd>
            {about.version}
            {health && <span className="ml-2 text-ink-3">{health.busy ? `지금 ${health.busy}개 실행 중` : "쉬는 중"}</span>}
          </dd>
          <dt>DB 스키마</dt>
          <dd className="font-mono text-xs leading-5">{about.schema}</dd>
          <dt>파일 폴더</dt>
          <dd className="min-w-0 break-all font-mono text-xs leading-5">{about.data_dir}</dd>
          <dt>지식 검색</dt>
          <dd>
            {!about.embedding_model
              ? "낱말(BM25)만. 뜻으로도 찾으려면 .env에 BATON_EMBEDDING_MODEL=local:bge-m3를 적으세요"
              : !about.vector
                ? "낱말(BM25)만. 뜻으로도 찾으려면 DB에 pgvector가 필요합니다"
                : `낱말(BM25) + 뜻(${about.embedding_model})`}
            {about.vector && about.embedded < about.chunks && (
              <span className="ml-2 text-ink-3">{`뜻으로 찾을 준비 중 ${about.embedded}/${about.chunks}조각`}</span>
            )}
            {about.embedding_error && <p className="text-red">{about.embedding_error}</p>}
          </dd>
          <dt>HTTP API</dt>
          <dd>
            <a
              href="/api/docs"
              target="_blank"
              rel="noreferrer"
              className="inline-flex items-center gap-1 text-blue hover:underline"
            >
              문서 열기 <ExternalLink className="size-3.5" />
            </a>
          </dd>
        </dl>
        <div className="mt-5 border-line border-t pt-4 text-sm">
          <p className="font-medium">다른 AI에서 바톤 부르기 (MCP)</p>
          <p className="mt-0.5 mb-2 text-ink-3 text-xs">
            Claude Code나 다른 MCP 클라이언트에 이 주소를 더하면 작업을 맡기고, 결과를 받고, 지식을 찾을 수 있습니다.
          </p>
          <Copyable text={`claude mcp add --transport http baton ${address}`} />
        </div>
      </Card>
    </Section>
  );
}

function Copyable({ text }: { text: string }) {
  return (
    <div className="flex items-center gap-2 rounded-lg bg-sunken py-1.5 pr-1.5 pl-3.5">
      <code className="min-w-0 flex-1 overflow-x-auto whitespace-nowrap font-mono text-xs">{text}</code>
      <IconButton
        size="sm"
        label="복사"
        onClick={() =>
          navigator.clipboard.writeText(text).then(
            () => toast.success("복사했습니다"),
            () => toast.error("복사하지 못했습니다"),
          )
        }
      >
        <Copy />
      </IconButton>
    </div>
  );
}
