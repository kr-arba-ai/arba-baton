import { Graph as Layout, layout } from "@dagrejs/dagre";
import { useQuery } from "@tanstack/react-query";
import { ArrowDown, Copy, Workflow } from "lucide-react";
import { Fragment, type ReactNode, useMemo } from "react";
import { useSearchParams } from "react-router";
import { toast } from "sonner";
import { api } from "@/lib/api";
import { cn } from "@/lib/cn";
import { useMedia, useTitle } from "@/lib/hooks";
import type { GraphShape, Graphs } from "@/lib/types";
import { BANDS, CONDITIONS, NODES, PARTS, type Part, type Tint } from "@/parts/structure";
import { Button } from "@/ui/button";
import { Badge, Card, Loading, Page, PageHeader, Problem } from "@/ui/display";
import { Segmented } from "@/ui/form";
import { Dialog } from "@/ui/overlay";

const TINTS: Record<Tint, string> = {
  teal: "bg-teal-soft text-teal",
  blue: "bg-blue-soft text-blue",
  violet: "bg-violet-soft text-violet",
  orange: "bg-orange-soft text-orange",
  pink: "bg-pink-soft text-pink",
  green: "bg-green-soft text-green",
};

/** 그래프를 그리는 보기마다 무엇을 그리고, 처음에 어느 칸을 설명할지 */
const FLOWS: Record<string, { graphs: { name: keyof Graphs["graphs"]; title?: string }[]; first: string }> = {
  flow: { graphs: [{ name: "run" }], first: "plan" },
  knowledge: {
    graphs: [
      { name: "wiki", title: "위키로 정리하기" },
      { name: "ask", title: "지식에 묻기" },
    ],
    first: "wiki:write",
  },
};

/** 고른 칸은 주소에 남는다. 그래서 특정 설명을 링크로 보낼 수 있다. */
export function Component() {
  useTitle("구조 · 바톤");
  const [params, setParams] = useSearchParams();
  const wide = useMedia("(min-width: 1100px)");
  const { data, error, refetch } = useQuery({
    queryKey: ["graphs"],
    queryFn: api.graphs,
    staleTime: Number.POSITIVE_INFINITY,
  });
  const flow = FLOWS[params.get("view") ?? ""];
  const view = flow ? (params.get("view") as string) : "whole";
  const parts = flow ? NODES : PARTS;
  const chosen = params.get("part") ?? "";
  // 넓은 화면에는 설명 자리가 늘 있으므로 처음에는 가운데 것을 보여 준다
  const shown = parts[chosen] ? chosen : wide ? (flow?.first ?? "graph") : "";
  const part = parts[shown];
  const choose = (id: string) => setParams({ view, part: id }, { replace: true });

  return (
    <Page className="max-w-7xl">
      <PageHeader title="구조" description="칸을 누르면 하는 일, 이렇게 만든 이유, 구현 방법과 한계가 나옵니다.">
        <Segmented
          label="무엇을 볼지"
          value={view}
          onChange={(next) => setParams({ view: next }, { replace: true })}
          choices={[
            { value: "whole", label: "전체 구조" },
            { value: "flow", label: "LangGraph · 작업" },
            { value: "knowledge", label: "LangGraph · 지식" },
          ]}
        />
      </PageHeader>
      <div className="grid items-start gap-6 min-[1100px]:grid-cols-[minmax(0,1fr)_23rem]">
        {!flow ? (
          <Whole chosen={shown} onChoose={choose} />
        ) : error ? (
          <Problem error={error} retry={refetch} />
        ) : data ? (
          <Card className="@container overflow-hidden">
            <div className="flex flex-wrap items-center gap-x-5 gap-y-2 border-line border-b px-4 py-2.5 text-ink-2 text-xs">
              <span className="flex items-center gap-1.5">
                <Workflow className="size-3.5 text-ink-3" />
                서버가 돌리고 있는 그래프를 그대로 받아 그립니다
              </span>
              <Legend dashed={false}>언제나</Legend>
              <Legend dashed>조건에 따라</Legend>
            </div>
            <div className={cn("grid", flow.graphs.length > 1 && "@2xl:grid-cols-[3fr_2fr]")}>
              {flow.graphs.map(({ name, title }) => (
                <Flow key={name} name={name} title={title} graph={data.graphs[name]} chosen={shown} onChoose={choose} />
              ))}
            </div>
          </Card>
        ) : (
          <Loading />
        )}
        {wide && part && (
          <aside aria-label="고른 칸의 설명" className="sticky top-0">
            <Card key={`${view}/${shown}`} className="max-h-[calc(100dvh-4rem)] animate-in overflow-y-auto p-6">
              <PartName part={part} />
              <Explanation part={part} versions={data?.versions} />
            </Card>
          </aside>
        )}
      </div>
      {!wide && (
        <Dialog
          open={part !== undefined}
          onClose={() => setParams({ view }, { replace: true })}
          title={part && <PartName part={part} />}
        >
          {part && <Explanation part={part} versions={data?.versions} />}
        </Dialog>
      )}
    </Page>
  );
}

const PartName = ({ part }: { part: Part }) => (
  <div className="flex items-center gap-3">
    <span className="flex size-9 shrink-0 items-center justify-center rounded-lg bg-sunken text-ink-2">
      <part.icon className="size-4.5" />
    </span>
    <div className="min-w-0">
      <p className="font-bold text-lg leading-snug">{part.name}</p>
      <p className="font-normal text-ink-2 text-sm leading-snug">{part.role}</p>
    </div>
  </div>
);

function Explanation({ part, versions }: { part: Part; versions?: Record<string, string> }) {
  const version = part.version && versions?.[part.version];
  return (
    <div className="mt-5 space-y-5 text-sm leading-relaxed">
      <Section title="하는 일">
        <p>{part.what}</p>
      </Section>
      <Section title="이렇게 만든 이유">
        <p>{part.why}</p>
      </Section>
      <Section title="구현">
        <ul className="space-y-2">
          {part.how.map((line) => (
            <li
              key={line}
              className="relative pl-3.5 before:absolute before:top-[0.7em] before:left-0 before:size-1 before:rounded-full before:bg-ink-3"
            >
              {line}
            </li>
          ))}
        </ul>
      </Section>
      {part.limits && (
        <Section title="한계">
          <p>{part.limits}</p>
        </Section>
      )}
      <Section title="코드">
        <ul className="space-y-0.5 font-mono text-ink-2 text-xs">
          {part.code.map((file) => (
            <li key={file}>{file}</li>
          ))}
        </ul>
        {version && (
          <Badge className="mt-3 font-mono">
            {part.version} {version}
          </Badge>
        )}
      </Section>
    </div>
  );
}

const Section = ({ title, children }: { title: string; children: ReactNode }) => (
  <section>
    <h3 className="mb-1 font-semibold text-ink-3 text-xs">{title}</h3>
    {children}
  </section>
);

const COLUMNS: Record<number, string> = { 2: "grid-cols-2", 4: "grid-cols-2 @2xl:grid-cols-4" };

function Whole({ chosen, onChoose }: { chosen: string; onChoose: (id: string) => void }) {
  return (
    <div className="@container">
      {BANDS.map((band) => (
        <Fragment key={band.name}>
          <section aria-label={band.name} className="rounded-xl border border-line bg-sunken/60 p-3 pt-2.5">
            <h2 className="mb-2 px-1 font-semibold text-ink-2 text-xs">{band.name}</h2>
            <div className={cn("grid gap-2", COLUMNS[band.parts.length])}>
              {band.parts.map((id) => (
                <Box key={id} part={PARTS[id] as Part} tint={band.tint} chosen={id === chosen} onChoose={() => onChoose(id)} />
              ))}
            </div>
          </section>
          {band.next && (
            <p className="flex items-center justify-center gap-1.5 py-1.5 font-mono text-ink-3 text-xs">
              <ArrowDown aria-hidden className="size-3.5" />
              {band.next}
            </p>
          )}
        </Fragment>
      ))}
    </div>
  );
}

const Box = ({ part, tint, chosen, onChoose }: { part: Part; tint: Tint; chosen: boolean; onChoose: () => void }) => (
  <button
    type="button"
    aria-pressed={chosen}
    onClick={onChoose}
    className={cn(
      "flex flex-col rounded-lg border border-line bg-surface p-3 text-left shadow-card transition-[border-color,box-shadow] hover:border-line-strong hover:shadow-pop",
      chosen && "border-ink ring-1 ring-ink hover:border-ink",
    )}
  >
    <span className="flex items-center gap-2">
      <span className={cn("flex size-6 shrink-0 items-center justify-center rounded-md", TINTS[tint])}>
        <part.icon className="size-3.5" />
      </span>
      <span className="min-w-0 font-semibold text-sm leading-tight">{part.name}</span>
    </span>
    <span className="mt-1.5 block text-ink-2 text-xs leading-snug">{part.role}</span>
  </button>
);

const DOT = { width: 14, height: 14 };
const NODE = { width: 138, height: 50 };
const GROUP = "step";
const MARGIN = 6;

interface Point {
  x: number;
  y: number;
}
/** 선에 적을 말의 가운데 */
type Line = Partial<Point>;
interface Spot {
  id: string;
  x: number;
  y: number;
  width: number;
  height: number;
}
interface Drawn {
  width: number;
  height: number;
  nodes: Spot[];
  group?: Spot;
  edges: {
    id: string;
    from: string;
    to: string;
    conditional: boolean;
    path: string;
    label?: { text: string; x: number; y: number };
  }[];
}

const isDot = (id: string) => /__(start|end)__$/.test(id);

/** 서버가 알려 준 노드와 선을 위에서 아래로 놓는다. 노드가 늘거나 선이 바뀌어도 그림이 따라간다. */
export function draw({ nodes, edges }: Pick<GraphShape, "nodes" | "edges">): Drawn {
  const graph = new Layout({ compound: true, multigraph: true });
  graph.setGraph({ rankdir: "TB", nodesep: 46, edgesep: 26, ranksep: 34, marginx: MARGIN, marginy: MARGIN });
  graph.setDefaultEdgeLabel(() => ({}));
  for (const { id } of nodes) {
    graph.setNode(id, isDot(id) ? { ...DOT } : { ...NODE });
    if (id.startsWith(`${GROUP}:`)) {
      if (!graph.hasNode(GROUP)) graph.setNode(GROUP, {});
      graph.setParent(id, GROUP);
    }
  }
  for (const { source, target } of edges) {
    if (source === target) continue; // 스스로 돌아오는 선은 노드 모서리에 따로 그린다
    const text = CONDITIONS[`${source}>${target}`];
    graph.setEdge(source, target, text ? { width: text.length * 11 + 12, height: 20, labelpos: "c" } : {});
  }
  layout(graph);
  const { width = 0, height = 0 } = graph.graph() as { width?: number; height?: number };
  // dagre가 알려 주는 너비에는 돌아가는 선이 빠져 있다. 왼쪽으로 나간 만큼 모두 밀고 너비를 다시 잰다
  const bends = graph.edges().flatMap((edge) => (graph.edge(edge) as { points: Point[] }).points.map((p) => p.x));
  const left = Math.min(0, ...bends.map((x) => x - MARGIN));
  const spot = (id: string): Spot => {
    const { x, y, width, height } = graph.node(id) as Omit<Spot, "id">;
    return { id, x: x - left - width / 2, y: y - height / 2, width, height };
  };
  const route = (source: string, target: string) => {
    const { x, y, points } = graph.edge(source, target) as Line & { points: Point[] };
    return { x: x === undefined ? x : x - left, y, path: smooth(points.map((p) => ({ x: p.x - left, y: p.y }))) };
  };
  return {
    width: Math.max(width, ...bends.map((x) => x + MARGIN)) - left,
    height,
    nodes: nodes.map(({ id }) => spot(id)),
    group: graph.hasNode(GROUP) ? spot(GROUP) : undefined,
    edges: edges.map(({ source, target, conditional }) => {
      const id = `${source}>${target}`;
      const text = CONDITIONS[id];
      const line = source === target ? loop(spot(source)) : route(source, target);
      return {
        id,
        from: source,
        to: target,
        conditional,
        path: line.path,
        label: text && line.x !== undefined && line.y !== undefined ? { text, x: line.x, y: line.y } : undefined,
      };
    }),
  };
}

/** 노드의 오른쪽 위 모서리를 돌아 들어오는 선. */
function loop({ x, y, width }: Spot): Line & { path: string } {
  const right = x + width;
  return {
    path: `M${right - 24},${y}C${right - 24},${y - 34} ${right + 42},${y + 4} ${right},${y + 17}`,
    x: right + 34,
    y: y - 12,
  };
}

/** 점을 모두 지나면서 위아래로 출렁이지 않는 곡선(monotone cubic). 말이 놓인 자리도 지나므로 말이 선 위에 온다. */
function smooth(points: Point[]): string {
  const [first, ...rest] = points;
  if (!first) return "";
  const slope = (a?: Point, b?: Point) => (a && b ? (b.x - a.x) / (b.y - a.y || 1) : 0);
  const lean = points.map((point, i) => {
    const [before, after] = [slope(points[i - 1], point), slope(point, points[i + 1])];
    if (i === 0) return after;
    if (i === points.length - 1) return before;
    return before * after <= 0 ? 0 : Math.sign(before) * Math.min(Math.abs(before), Math.abs(after));
  });
  const curves = rest.map((to, i) => {
    const from = points[i] as Point;
    const third = (to.y - from.y) / 3;
    const [out, into] = [lean[i] as number, lean[i + 1] as number];
    return `C${from.x + out * third},${from.y + third} ${to.x - into * third},${to.y - third} ${to.x},${to.y}`;
  });
  return `M${first.x},${first.y}${curves.join("")}`;
}

/** 그래프끼리 노드 이름이 겹치지 않게 앞에 그래프의 이름을 붙인다. */
const named = (name: string, { nodes, edges }: GraphShape) => ({
  nodes: nodes.map((n) => ({ ...n, id: `${name}:${n.id}` })),
  edges: edges.map((e) => ({ ...e, source: `${name}:${e.source}`, target: `${name}:${e.target}` })),
});

interface FlowProps {
  name: string;
  /** 그래프를 여럿 나란히 그릴 때만 */
  title?: string;
  graph: GraphShape;
  chosen: string;
  onChoose: (id: string) => void;
}

function Flow({ name, title, graph, chosen, onChoose }: FlowProps) {
  const shape = useMemo(() => (title ? named(name, graph) : graph), [name, title, graph]);
  const drawn = useMemo(() => draw(shape), [shape]);
  const names = new Map(shape.nodes.map((n) => [n.id, n.name]));
  const copy = () =>
    navigator.clipboard.writeText(graph.mermaid).then(
      () => toast.success("Mermaid 글을 복사했습니다"),
      () => toast.error("복사하지 못했습니다"),
    );
  return (
    <section aria-label={title} className="min-w-0 not-first:border-line not-first:max-@2xl:border-t not-first:@2xl:border-l">
      <div className="flex items-center gap-2 px-4 pt-3">
        {title && <h2 className="font-semibold text-sm">{title}</h2>}
        <Button look="ghost" size="sm" icon={<Copy />} onClick={copy} className="ml-auto">
          Mermaid
        </Button>
      </div>
      <div className="overflow-x-auto p-5 pt-2">
        <div className="relative mx-auto" style={{ width: drawn.width, height: drawn.height }}>
          {drawn.group && (
            <div
              className="absolute rounded-xl border border-line-strong border-dashed bg-sunken/70"
              style={{ left: drawn.group.x, top: drawn.group.y, width: drawn.group.width, height: drawn.group.height }}
            >
              <span className="absolute top-2 left-3 font-medium text-ink-3 text-xs">단계마다 하나씩</span>
            </div>
          )}
          <svg aria-hidden="true" width={drawn.width} height={drawn.height} className="absolute inset-0 overflow-visible">
            <defs>
              {["var(--ink-3)", "var(--blue)"].map((color, i) => (
                <marker
                  key={color}
                  id={`${name}-arrow${i ? "-on" : ""}`}
                  viewBox="0 0 8 8"
                  refX="7"
                  refY="4"
                  markerWidth="7"
                  markerHeight="7"
                  orient="auto-start-reverse"
                >
                  <path d="M0,0.5 L7.5,4 L0,7.5 z" fill={color} />
                </marker>
              ))}
            </defs>
            {drawn.edges.map((edge) => {
              const on = edge.from === chosen || edge.to === chosen;
              return (
                <path
                  key={edge.id}
                  d={edge.path}
                  fill="none"
                  stroke={on ? "var(--blue)" : "var(--ink-3)"}
                  strokeOpacity={on ? 1 : 0.7}
                  strokeWidth={1.5}
                  strokeDasharray={edge.conditional ? "5 4" : undefined}
                  markerEnd={`url(#${name}-arrow${on ? "-on" : ""})`}
                />
              );
            })}
          </svg>
          {drawn.edges.map(
            ({ id, from, to, label }) =>
              label && (
                <span
                  key={id}
                  className={cn(
                    "absolute -translate-x-1/2 -translate-y-1/2 whitespace-nowrap rounded-full bg-surface px-1.5 text-2xs text-ink-2",
                    (from === chosen || to === chosen) && "font-medium text-blue",
                  )}
                  style={{ left: label.x, top: label.y }}
                >
                  {label.text}
                </span>
              ),
          )}
          {drawn.nodes.map(({ id, x, y, width, height }) => {
            const place = { left: x, top: y, width, height };
            const part = NODES[id];
            if (isDot(id)) return <span key={id} className="absolute rounded-full bg-ink-3" style={place} />;
            return (
              <button
                key={id}
                type="button"
                aria-pressed={id === chosen}
                disabled={!part}
                onClick={() => onChoose(id)}
                style={place}
                className={cn(
                  "absolute flex items-center gap-2.5 rounded-lg border border-line-strong bg-surface px-3 text-left shadow-card transition-shadow hover:shadow-pop",
                  id === chosen && "border-blue ring-3 ring-blue/15",
                )}
              >
                {part && <part.icon className={cn("size-4 shrink-0 text-ink-3", id === chosen && "text-blue")} />}
                <span className="min-w-0">
                  <span className="block truncate font-medium font-mono text-[13px] leading-tight">{names.get(id)}</span>
                  {part && <span className="block truncate text-2xs text-ink-2 leading-tight">{part.role}</span>}
                </span>
              </button>
            );
          })}
        </div>
      </div>
    </section>
  );
}

const Legend = ({ dashed, children }: { dashed: boolean; children: ReactNode }) => (
  <span className="flex items-center gap-1.5">
    <svg aria-hidden="true" width="22" height="6">
      <line x1="0" y1="3" x2="22" y2="3" stroke="var(--ink-3)" strokeWidth="1.5" strokeDasharray={dashed ? "5 4" : undefined} />
    </svg>
    {children}
  </span>
);
