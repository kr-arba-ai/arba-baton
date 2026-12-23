import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CircleAlert, Plug, Plus, RefreshCw, Trash2 } from "lucide-react";
import { useState } from "react";
import { api } from "@/lib/api";
import type { McpServer } from "@/lib/types";
import { Button, IconButton } from "@/ui/button";
import { Badge, Card, Empty, Loading, Problem } from "@/ui/display";
import { Field, Input, Segmented, Select, Switch, Textarea } from "@/ui/form";
import { Dialog, useConfirm } from "@/ui/overlay";
import { Inline } from "./markdown";

const TRUST: { value: McpServer["trust"]; label: string; hint: string }[] = [
  { value: "ask", label: "쓸 때마다 묻기", hint: "처음 연결하는 서버에 알맞습니다" },
  { value: "readonly", label: "바꾸는 일만 묻기", hint: "읽기만 한다고 표시된 도구는 바로 씁니다. 표시는 서버가 한 것입니다" },
  { value: "always", label: "묻지 않기", hint: "직접 만들었거나 믿는 서버에만 쓰세요" },
];

const NEW: McpServer = {
  id: "",
  name: "",
  config: { command: "" },
  trust: "ask",
  enabled: true,
  tools: [],
  error: "",
  checked_at: null,
};

/** 외부 MCP 서버. 연결하면 도구 목록을 받아 두고, 에이전트에게 `mcp:이름` 묶음으로 줄 수 있다. */
export function McpServers() {
  const queries = useQueryClient();
  const [editing, setEditing] = useState<McpServer | null>(null);
  const { data: servers, error, refetch } = useQuery({ queryKey: ["mcp"], queryFn: api.mcpServers });
  const check = useMutation({
    mutationFn: api.checkMcpServer,
    onSettled: () => queries.invalidateQueries({ queryKey: ["mcp"] }),
  });
  if (error) return <Problem error={error} retry={refetch} />;
  if (!servers) return <Loading />;
  const add = (
    <Button look="primary" icon={<Plus />} onClick={() => setEditing(NEW)}>
      서버 연결하기
    </Button>
  );
  return (
    <>
      {servers.length ? (
        <>
          <div className="mb-3">{add}</div>
          <Card className="divide-y divide-line overflow-hidden">
            {servers.map((server) => (
              <div key={server.id} className="flex items-start gap-3 px-4 py-3.5">
                <Plug className="mt-0.5 size-4.5 shrink-0 text-ink-3" />
                <button type="button" onClick={() => setEditing(server)} className="group min-w-0 flex-1 text-left">
                  <span className="flex flex-wrap items-center gap-2">
                    <span className="font-medium text-sm group-hover:underline">{server.name}</span>
                    {!server.enabled ? (
                      <Badge>꺼 둠</Badge>
                    ) : server.error ? (
                      <Badge tone="red">
                        <CircleAlert /> 연결 안 됨
                      </Badge>
                    ) : (
                      <Badge tone="green">도구 {server.tools.length}개</Badge>
                    )}
                  </span>
                  <code className="mt-0.5 block truncate font-mono text-ink-3 text-xs">{address(server)}</code>
                  {server.error && (
                    <span className="mt-1 line-clamp-3 block text-red text-xs">
                      <Inline text={server.error} />
                    </span>
                  )}
                  {!server.error && server.tools.length > 0 && (
                    <span className="mt-1 line-clamp-2 block text-ink-2 text-xs">
                      {server.tools.map((t) => t.name).join(", ")}
                    </span>
                  )}
                </button>
                {server.enabled && (
                  <IconButton
                    size="sm"
                    label="다시 연결"
                    disabled={check.isPending}
                    onClick={() => check.mutate(server.id)}
                    className={check.isPending && check.variables === server.id ? "[&_svg]:animate-spin" : undefined}
                  >
                    <RefreshCw />
                  </IconButton>
                )}
              </div>
            ))}
          </Card>
        </>
      ) : (
        <Card>
          <Empty icon={<Plug />} title="연결한 서버가 없습니다" action={add}>
            Notion, GitHub, 사내 시스템처럼 MCP(Model Context Protocol) 서버가 있는 도구를 에이전트에게 줄 수 있습니다.
          </Empty>
        </Card>
      )}
      {editing && <Editor server={editing} onClose={() => setEditing(null)} />}
    </>
  );
}

const address = ({ config }: McpServer) => config.url || [config.command, ...(config.args ?? [])].join(" ");

const toLines = (values: Record<string, string> = {}) =>
  Object.entries(values)
    .map(([k, v]) => `${k}=${v}`)
    .join("\n");

const fromLines = (text: string): Record<string, string> =>
  Object.fromEntries(
    text
      .split("\n")
      .filter((line) => line.includes("="))
      .map((line) => [line.slice(0, line.indexOf("=")).trim(), line.slice(line.indexOf("=") + 1).trim()]),
  );

function Editor({ server, onClose }: { server: McpServer; onClose: () => void }) {
  const queries = useQueryClient();
  const [confirm, ask] = useConfirm();
  const [name, setName] = useState(server.name);
  const [way, setWay] = useState<"program" | "http">(server.config.url ? "http" : "program");
  const [command, setCommand] = useState(server.config.command ?? "");
  const [args, setArgs] = useState((server.config.args ?? []).join("\n"));
  const [url, setUrl] = useState(server.config.url ?? "");
  const [secrets, setSecrets] = useState(toLines(server.config.url ? server.config.headers : server.config.env));
  const [trust, setTrust] = useState(server.trust);
  const [enabled, setEnabled] = useState(server.enabled);
  const done = () => {
    queries.invalidateQueries({ queryKey: ["mcp"] });
    queries.invalidateQueries({ queryKey: ["team"] });
    onClose();
  };
  const save = useMutation({
    mutationFn: async () => {
      const config =
        way === "http"
          ? { url: url.trim(), headers: fromLines(secrets) }
          : {
              command: command.trim(),
              args: args
                .split("\n")
                .map((a) => a.trim())
                .filter(Boolean),
              env: fromLines(secrets),
            };
      const next = { ...server, name, config, trust, enabled };
      await (server.id ? api.saveMcpServer(next) : api.addMcpServer(next));
    },
    onSuccess: done,
  });
  const remove = useMutation({ mutationFn: () => api.deleteMcpServer(server.id), onSuccess: done });
  const nameOk = /^[a-z][a-z0-9_]{0,30}$/.test(name);
  return (
    <Dialog
      open
      onClose={onClose}
      title={server.id ? server.name : "MCP 서버 연결하기"}
      footer={
        <>
          {server.id && (
            <Button
              look="ghost"
              className="mr-auto"
              icon={<Trash2 />}
              onClick={() =>
                ask({
                  title: "연결을 지울까요?",
                  body: `‘${server.name}’ 의 도구를 에이전트가 더는 쓸 수 없습니다.`,
                  action: "지우기",
                  run: () => remove.mutate(),
                })
              }
            >
              지우기
            </Button>
          )}
          <Button look="ghost" onClick={onClose}>
            그만두기
          </Button>
          <Button
            look="primary"
            busy={save.isPending}
            disabled={!nameOk || !(way === "http" ? url.trim() : command.trim())}
            onClick={() => save.mutate()}
          >
            {enabled ? "저장하고 연결" : "저장"}
          </Button>
        </>
      }
    >
      <div className="space-y-4">
        <Field label="이름" hint="영문 소문자, 숫자, 밑줄. 도구 이름 앞에 붙습니다">
          <Input placeholder="예: github" value={name} onChange={(e) => setName(e.target.value)} aria-invalid={!nameOk} />
        </Field>
        <Segmented
          label="연결 방법"
          className="w-full"
          value={way}
          onChange={setWay}
          choices={[
            { value: "program", label: "이 PC의 프로그램 (stdio)" },
            { value: "http", label: "주소 (HTTP)" },
          ]}
        />
        {way === "program" ? (
          <>
            <Field label="실행할 프로그램" hint="연결하면 이 PC에서 실행됩니다. 믿을 수 있는 것만 적으세요">
              <Input placeholder="예: npx" value={command} onChange={(e) => setCommand(e.target.value)} className="font-mono" />
            </Field>
            <Field label="인자" hint="한 줄에 하나씩">
              <Textarea value={args} onChange={(e) => setArgs(e.target.value)} className="font-mono" />
            </Field>
          </>
        ) : (
          <Field label="주소">
            <Input placeholder="https://…/mcp" value={url} onChange={(e) => setUrl(e.target.value)} className="font-mono" />
          </Field>
        )}
        <Field
          label={way === "http" ? "헤더" : "환경 변수"}
          hint={`한 줄에 하나씩 이름=값. 키는 .env에 두고 \${이름}으로 적으면 이곳에 값이 남지 않습니다`}
        >
          <Textarea
            placeholder={way === "http" ? "Authorization=Bearer ${MY_TOKEN}" : "API_KEY=${MY_KEY}"}
            value={secrets}
            onChange={(e) => setSecrets(e.target.value)}
            className="min-h-16 font-mono"
          />
        </Field>
        <Field label="허락">
          <Select label="허락" value={trust} onChange={setTrust} choices={TRUST} />
        </Field>
        <Switch label="켜 두기" checked={enabled} onChange={setEnabled} />
      </div>
      {confirm}
    </Dialog>
  );
}
