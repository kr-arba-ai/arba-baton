import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Plus, RotateCcw, Trash2 } from "lucide-react";
import { useState } from "react";
import { api } from "@/lib/api";
import { cn } from "@/lib/cn";
import { modelName } from "@/lib/format";
import { useModels, useSettings, useTitle } from "@/lib/hooks";
import type { Agent, Effort, Team } from "@/lib/types";
import { AgentMark, useTeam } from "@/parts/agent";
import { McpServers } from "@/parts/mcp";
import { effortLabel, levelsOf, modelOf } from "@/parts/model";
import { Button } from "@/ui/button";
import { Badge, Loading, Page, PageHeader, Problem } from "@/ui/display";
import { Field, Input, Segmented, Select, Switch, Textarea } from "@/ui/form";
import { Dialog, useConfirm } from "@/ui/overlay";

/** 도구 묶음의 짧은 이름. 설명은 서버가 준다. */
const TOOL_NAMES: Record<string, string> = {
  read: "파일 읽기",
  write: "파일 쓰기",
  command: "명령 실행",
  web: "웹",
  knowledge: "지식",
  ask: "질문하기",
  memory: "기억하기",
};
const toolName = (id: string) => TOOL_NAMES[id] ?? id.replace(/^mcp:/, "");

const NEW: Agent = {
  id: "",
  name: "",
  summary: "",
  prompt: "",
  tools: ["read", "write", "ask"],
  model: "",
  effort: "",
  enabled: true,
  builtin: false,
  position: 60,
  changed: false,
  staff: false,
};

export function Component() {
  useTitle("에이전트 · 바톤");
  const [tab, setTab] = useState<"team" | "mcp">("team");
  return (
    <Page>
      <PageHeader
        title="에이전트"
        description={
          tab === "team"
            ? "총괄이 계획을 세우면서 단계마다 맞는 팀원을 고릅니다. 맡은 일, 쓸 도구, 모델을 바꿀 수 있습니다."
            : "MCP 서버를 연결하면 그 서버의 도구를 팀원에게 줄 수 있습니다."
        }
      >
        <Segmented
          label="볼 것"
          value={tab}
          onChange={setTab}
          choices={[
            { value: "team", label: "팀원" },
            { value: "mcp", label: "외부 도구" },
          ]}
        />
      </PageHeader>
      {tab === "team" ? <TeamList /> : <McpServers />}
    </Page>
  );
}

function TeamList() {
  const { data: team, error, refetch } = useTeam();
  const [editing, setEditing] = useState<Agent | null>(null);
  if (error) return <Problem error={error} retry={refetch} />;
  if (!team) return <Loading />;
  const staff = team.agents.filter((a) => a.staff);
  const workers = team.agents.filter((a) => !a.staff);
  return (
    <>
      <Section title="흐름을 이끄는 에이전트" agents={staff} onEdit={setEditing} />
      <Section title="단계를 맡는 에이전트" agents={workers} onEdit={setEditing}>
        <button
          type="button"
          onClick={() => setEditing(NEW)}
          className="flex min-h-32 items-center justify-center gap-2 rounded-xl border border-line-strong border-dashed text-ink-2 text-sm hover:border-ink-3 hover:bg-hover hover:text-ink"
        >
          <Plus className="size-4" /> 팀원 더하기
        </button>
      </Section>
      {editing && <Editor agent={editing} team={team} onClose={() => setEditing(null)} />}
    </>
  );
}

function Section({
  title,
  agents,
  onEdit,
  children,
}: {
  title: string;
  agents: Agent[];
  onEdit: (agent: Agent) => void;
  children?: React.ReactNode;
}) {
  return (
    <section className="mb-8">
      <h2 className="mb-3 font-semibold text-sm">{title}</h2>
      <div className="grid gap-3 sm:grid-cols-2">
        {agents.map((agent) => (
          <button
            key={agent.id}
            type="button"
            onClick={() => onEdit(agent)}
            className={cn(
              "flex flex-col rounded-xl border border-line bg-surface p-4 text-left shadow-card transition-colors hover:border-line-strong",
              !agent.enabled && "opacity-55",
            )}
          >
            <span className="flex items-center gap-3">
              <AgentMark id={agent.id} className="size-9 rounded-[11px]" />
              <span className="min-w-0 flex-1">
                <span className="flex items-center gap-2 font-semibold">
                  {agent.name}
                  {!agent.enabled && <Badge>쉬는 중</Badge>}
                  {agent.builtin && agent.changed && <Badge tone="blue">고침</Badge>}
                </span>
                <span className="block text-ink-3 text-xs">
                  {agent.model ? modelName(agent.model) : "기본 모델"}
                  {agent.effort && ` · 생각 ${effortLabel(agent.effort)}`}
                </span>
              </span>
            </span>
            <span className="mt-3 block flex-1 text-ink-2 text-sm">{agent.summary}</span>
            {agent.tools.length > 0 && (
              <span className="mt-3 flex flex-wrap gap-1.5">
                {agent.tools.map((tool) => (
                  <span key={tool} className="rounded-md bg-sunken px-2 py-0.5 text-ink-2 text-xs">
                    {toolName(tool)}
                  </span>
                ))}
              </span>
            )}
          </button>
        ))}
        {children}
      </div>
    </section>
  );
}

function Editor({ agent, team, onClose }: { agent: Agent; team: Team; onClose: () => void }) {
  const [draft, setDraft] = useState(agent);
  const [confirm, ask] = useConfirm();
  const queries = useQueryClient();
  const { data: settings } = useSettings();
  const { data: providers = [] } = useModels();
  const set = (change: Partial<Agent>) => setDraft({ ...draft, ...change });
  const done = () => {
    queries.invalidateQueries({ queryKey: ["team"] });
    onClose();
  };
  const save = useMutation({
    mutationFn: async () => {
      await (agent.id ? api.saveAgent(draft) : api.createAgent(draft));
    },
    onSuccess: done,
  });
  const reset = useMutation({ mutationFn: () => api.resetAgent(agent.id), onSuccess: done });
  const models = providers.flatMap((p) => p.models.map((m) => ({ value: m.id, label: modelName(m.id), hint: p.name })));
  if (draft.model && !models.some((m) => m.value === draft.model))
    models.push({ value: draft.model, label: modelName(draft.model), hint: "지금 연결되지 않은 모델" });
  const model = modelOf(draft.model, providers);
  const usual = settings?.efforts[model.id] || model.effort;
  return (
    <Dialog
      open
      wide
      onClose={onClose}
      title={
        <span className="flex items-center gap-3">
          <AgentMark id={agent.id || draft.name} className="size-8 rounded-[10px]" />
          {agent.id ? agent.name : "팀원 더하기"}
        </span>
      }
      footer={
        <>
          {agent.id && (!agent.builtin || agent.changed) && (
            <Button
              look="ghost"
              className="mr-auto"
              icon={agent.builtin ? <RotateCcw /> : <Trash2 />}
              onClick={() =>
                ask(
                  agent.builtin
                    ? {
                        title: "처음 모습으로 되돌릴까요?",
                        body: `‘${agent.name}’ 에 고친 내용이 모두 사라집니다.`,
                        action: "되돌리기",
                        run: () => reset.mutate(),
                      }
                    : {
                        title: "팀원을 지울까요?",
                        body: `‘${agent.name}’ 을 지웁니다. 이미 끝난 작업의 기록은 그대로 남습니다.`,
                        action: "지우기",
                        run: () => reset.mutate(),
                      },
                )
              }
            >
              {agent.builtin ? "처음으로" : "지우기"}
            </Button>
          )}
          <Button look="ghost" onClick={onClose}>
            그만두기
          </Button>
          <Button
            look="primary"
            busy={save.isPending}
            disabled={!draft.name.trim() || !draft.summary.trim() || !draft.prompt.trim()}
            onClick={() => save.mutate()}
          >
            저장
          </Button>
        </>
      }
    >
      <div className="grid gap-5 md:grid-cols-[1fr_17rem]">
        <div className="space-y-4">
          <Field label="이름">
            <Input value={draft.name} onChange={(e) => set({ name: e.target.value })} />
          </Field>
          <Field label="소개" hint={draft.staff ? undefined : "총괄이 이 한 줄을 보고 일을 맡깁니다"}>
            <Input value={draft.summary} onChange={(e) => set({ summary: e.target.value })} />
          </Field>
          <Field label="지시" hint="언제나 지켜야 할 것을 적습니다. 그때그때 할 일은 총괄이 따로 알려 줍니다.">
            <Textarea value={draft.prompt} onChange={(e) => set({ prompt: e.target.value })} className="min-h-56" />
          </Field>
        </div>
        <div className="space-y-4">
          <Field label="모델">
            <Select
              label="모델"
              value={draft.model}
              onChange={(next) => {
                const kept = levelsOf(modelOf(next, providers)).some((e) => e.value === draft.effort);
                set({ model: next, effort: kept ? draft.effort : "" });
              }}
              choices={[{ value: "", label: "작업에서 고른 모델", hint: "작업마다 다를 수 있습니다" }, ...models]}
            />
          </Field>
          {model.efforts.length > 0 && (
            <Field label="생각하는 정도" hint={draft.model ? undefined : "작업에서 고른 모델에 없으면 가장 가까운 정도로 합니다"}>
              <Select
                label="생각하는 정도"
                value={draft.effort}
                onChange={(effort: Effort) => set({ effort })}
                choices={[
                  draft.model
                    ? { value: "", label: `기본${usual && ` (${effortLabel(usual)})`}`, hint: "모델에 정해 둔 대로" }
                    : { value: "", label: "작업에서 고른 대로" },
                  ...levelsOf(model),
                ]}
              />
            </Field>
          )}
          {!draft.staff && (
            <fieldset>
              <legend className="mb-1 font-medium text-sm">쓸 수 있는 도구</legend>
              {Object.entries(team.toolsets).map(([id, about]) => (
                <Switch
                  key={id}
                  label={toolName(id)}
                  hint={about}
                  checked={draft.tools.includes(id)}
                  onChange={(on) => set({ tools: on ? [...draft.tools, id] : draft.tools.filter((t) => t !== id) })}
                />
              ))}
            </fieldset>
          )}
          {!draft.staff && (
            <div className="border-line border-t pt-3">
              <Switch
                label="일 맡기기"
                hint="끄면 총괄이 이 팀원에게 일을 주지 않습니다"
                checked={draft.enabled}
                onChange={(enabled) => set({ enabled })}
              />
            </div>
          )}
        </div>
      </div>
      {confirm}
    </Dialog>
  );
}
