import { Graph as Layout, layout } from "@dagrejs/dagre";
import {
  Background,
  BackgroundVariant,
  BaseEdge,
  Controls,
  type Edge,
  type EdgeProps,
  getBezierPath,
  Handle,
  type Node,
  type NodeProps,
  Position,
  ReactFlow,
  ReactFlowProvider,
  useReactFlow,
} from "@xyflow/react";
import { ClipboardCheck, FileCheck2, Waypoints } from "lucide-react";
import { memo, useEffect, useMemo, useRef } from "react";
import { cn } from "@/lib/cn";
import { useMedia } from "@/lib/hooks";
import type { Step, StepSpec } from "@/lib/types";
import { AgentMark, useAgentName } from "@/parts/agent";
import { StepMark } from "@/parts/status";
import { Empty } from "@/ui/display";
import type { RunState } from "./reducer";
import { useRun } from "./store";
import { activity, isActive, isWaiting, useShownStep, useView, useWorked } from "./view";

const STEP = { width: 190, height: 76 };
const GATE = { width: 68, height: 34 };
const EDGE = 24; // 그림 둘레에 비워 두는 너비
const READABLE = 0.55; // 전체를 담느라 이보다 작아지면 글씨를 읽을 수 없다

type StepNode = Node<{ id: string }, "step">;
/** 단계가 아닌 자리. 검토가 단계를 더하면 그 뒤에 검토가 한 번 더 있다(round로 구분한다). */
interface Gate extends Record<string, unknown> {
  name: "plan" | "review" | "report";
  round: number;
  turn: number;
}
type GateNode = Node<Gate, "gate">;
type Link = Edge<{ from: string | Gate; to: string | Gate }, "baton">;

const GATES = { plan: ["계획", Waypoints], review: ["검토", ClipboardCheck], report: ["보고", FileCheck2] } as const;

/** 단계들의 의존 관계. 모양이 바뀔 때만 다시 놓고, 상태는 각 노드가 알아서 읽는다. */
export function Graph() {
  return (
    <ReactFlowProvider>
      <Canvas />
    </ReactFlowProvider>
  );
}

function Canvas() {
  const { selectStep } = useView();
  const flow = useReactFlow();
  const box = useRef<HTMLDivElement>(null);
  const chosen = useShownStep();
  const active = useRun(isActive);
  // 계획을 쓰는 동안에는 지금까지 써진 단계를 그린다. 제목까지 나온 단계만 id가 다 써진 것이다.
  const shape = useRun((s) => {
    const turn = s.draft?.steps?.length ? s.run.turn : (chosen?.turn ?? s.run.turn);
    const steps: Partial<StepSpec>[] = s.steps.filter((x) => x.turn === turn);
    const drawn = steps.length ? steps : (s.draft?.steps ?? []).filter((x) => x.id && x.title);
    const added = s.reviews.filter((r) => r.turn === turn && r.added.length).map((r) => r.added);
    return JSON.stringify([drawn.map((x) => [x.id, x.after ?? []]), added, turn]);
  });
  const review = useRun((s) => s.run.options.review);
  const { nodes, edges } = useMemo(() => {
    const [steps, added, turn] = JSON.parse(shape);
    return arrange(steps, { review, added, turn });
  }, [shape, review]);

  // 단계가 늘거나 칸의 크기가 바뀌면 전체가 보이게 맞춘다. 좁아서 다 담을 수 없으면 지금 보는 단계를 가운데에 둔다
  const focus = nodes.find((n) => n.id === chosen?.id)?.id ?? nodes[0]?.id;
  useEffect(() => {
    const room = box.current;
    if (!room || !focus) return;
    let moved = false;
    const show = () => {
      const { width, height } = flow.getNodesBounds(nodes);
      const zoom = Math.min(room.clientWidth / (width + 2 * EDGE), room.clientHeight / (height + 2 * EDGE));
      if (zoom >= READABLE) flow.fitView({ padding: EDGE, maxZoom: 1.05 });
      else flow.fitView({ nodes: [{ id: focus }], minZoom: 0.8, maxZoom: 0.8, duration: moved ? 0 : 300 });
      moved = true;
    };
    const observer = new ResizeObserver(show); // 보기 시작할 때도 한 번 부른다
    observer.observe(room);
    return () => observer.disconnect();
  }, [nodes, focus, flow]);

  if (!nodes.length)
    return (
      <div className="flex h-full items-center justify-center">
        <Empty icon={<Waypoints />} title={active ? "아직 단계가 없습니다" : "단계 없이 바로 답한 요청입니다"}>
          {active && "팀이 나눠서 할 일이면 계획이 서는 대로 여기에 그려집니다."}
        </Empty>
      </div>
    );
  return (
    <div ref={box} className="dag h-full">
      <ReactFlow
        nodes={nodes}
        edges={edges}
        nodeTypes={nodeTypes}
        edgeTypes={edgeTypes}
        onNodeClick={(_, node) => node.type === "step" && selectStep(node.id)}
        nodesDraggable={false}
        nodesConnectable={false}
        nodesFocusable={false}
        edgesFocusable={false}
        elementsSelectable={false}
        minZoom={0.3}
        maxZoom={1.6}
        zoomOnDoubleClick={false}
        aria-label="단계 그래프"
      >
        <Background variant={BackgroundVariant.Dots} gap={20} size={1.2} color="var(--line-strong)" />
        <Controls showInteractive={false} position="bottom-left" fitViewOptions={{ padding: EDGE, maxZoom: 1.05 }} />
      </ReactFlow>
    </div>
  );
}

/**
 * 왼쪽에서 오른쪽으로 놓는다. 앞 단계가 없는 것은 계획에서, 뒤 단계가 없는 것은 검토나 보고로 이어진다. 검토가 더한
 * 단계(`added`, 검토 순서대로)는 그 검토 뒤에 놓고, 다시 검토로 잇는다.
 */
export function arrange(
  steps: [id: string, after: string[]][],
  { review, added = [], turn = 1 }: { review: boolean; added?: string[][]; turn?: number },
): { nodes: (StepNode | GateNode)[]; edges: Link[] } {
  if (!steps.length) return { nodes: [], edges: [] };
  const reviews = review && steps.length > 1 ? added.length + 1 : 0; // 한 단계짜리는 그 단계의 확인으로 충분해 전체 검토를 하지 않는다
  const known = new Set(steps.map(([id]) => id));
  const needed = new Set(steps.flatMap(([, after]) => after));
  const round = (id: string) => added.findIndex((ids) => ids.includes(id)) + 1;
  const checked = (n: number) => (n < reviews ? `#review${n}` : "#report"); // n 번째 묶음의 단계들이 끝나면 가는 곳
  const pairs: [string, string][] = steps.flatMap(([id, after]) => {
    const before = after.filter((d) => known.has(d));
    const from = round(id) ? checked(round(id) - 1) : "#plan";
    return (before.length ? before : [from]).map((d): [string, string] => [d, id]);
  });
  pairs.push(...steps.filter(([id]) => !needed.has(id)).map(([id]): [string, string] => [id, checked(round(id))]));
  if (reviews) pairs.push([checked(reviews - 1), "#report"]);

  const graph = new Layout();
  graph.setGraph({ rankdir: "LR", nodesep: 18, ranksep: 30 });
  graph.setDefaultEdgeLabel(() => ({}));
  const gates: Record<string, Gate> = { "#plan": { name: "plan", round: 0, turn } };
  for (let n = 0; n < reviews; n++) gates[checked(n)] = { name: "review", round: n, turn };
  gates["#report"] = { name: "report", round: 0, turn };
  for (const id in gates) graph.setNode(id, { ...GATE });
  for (const [id] of steps) graph.setNode(id, { ...STEP });
  for (const [from, to] of pairs) graph.setEdge(from, to);
  layout(graph);
  const at = (id: string) => graph.node(id) as { x: number; y: number };

  // dagre는 선이 덜 겹치게만 하고 위아래 순서는 신경 쓰지 않는다. 계획에 적힌 순서와 거꾸로면 통째로 뒤집는다.
  const spots = steps.map(([id]) => at(id));
  const order = spots.flatMap((a, i) => spots.slice(i + 1).map((b) => (a.x === b.x ? Math.sign(b.y - a.y) : 0)));
  const flip = order.reduce((sum, n) => sum + n, 0) < 0 ? -1 : 1;

  const place = (id: string, size: typeof STEP) => {
    const { x, y } = at(id);
    // 크기를 미리 알려 준다. 그러면 다 그린 뒤에 재지 않아도 되어 처음부터 전체가 보이게 맞출 수 있다.
    return { id, position: { x: x - size.width / 2, y: flip * y - size.height / 2 }, ...size, measured: size };
  };
  return {
    nodes: [
      ...Object.entries(gates).map(([id, data]): GateNode => ({ ...place(id, GATE), type: "gate", data })),
      ...steps.map(([id]): StepNode => ({ ...place(id, STEP), type: "step", data: { id } })),
    ],
    edges: pairs.map(([from, to]) => {
      const data = { from: gates[from] ?? from, to: gates[to] ?? to };
      return { id: `${from}>${to}`, source: from, target: to, type: "baton", data };
    }),
  };
}

/** 선이 닿는 자리. 화면에서 이을 일은 없으므로 보이지 않는다. */
const Ends = () => (
  <>
    <Handle type="target" position={Position.Left} className="!opacity-0" isConnectable={false} />
    <Handle type="source" position={Position.Right} className="!opacity-0" isConnectable={false} />
  </>
);

const StepCard = memo(({ data }: NodeProps<StepNode>) => {
  const step = useRun((s) => s.steps.find((x) => x.id === data.id));
  const drafted = useRun((s) => (step ? undefined : s.draft?.steps?.find((x) => x.id === data.id)));
  if (step) return <Live step={step} />;
  return (
    <div
      style={STEP}
      className="flex animate-in items-start gap-2 rounded-xl border border-line-strong border-dashed bg-surface/70 px-3 py-2.5"
    >
      <Ends />
      <AgentMark id={drafted?.role ?? ""} className="size-6 rounded-lg" />
      <p className="line-clamp-2 min-w-0 flex-1 text-[13px] text-ink-2 leading-[1.35]">{drafted?.title}</p>
    </div>
  );
});

function Live({ step }: { step: Step }) {
  const shown = useShownStep()?.id === step.id;
  const waiting = useRun((s) => isWaiting(s, step.id));
  const now = useRun((s) => activity(s, step));
  const running = useRun((s) => step.status === "running" && isActive(s)) && !waiting;
  const time = useWorked(step);
  const agentName = useAgentName();
  return (
    <div
      style={STEP}
      className={cn(
        "flex cursor-pointer flex-col justify-between rounded-xl border border-line-strong bg-surface px-3 py-2.5 shadow-card transition-[border-color,box-shadow]",
        step.status === "pending" && !waiting && "border-dashed",
        (step.status === "skipped" || step.status === "cancelled") && "opacity-60",
        step.status === "done" && "border-green-line",
        step.status === "failed" && "border-red-line",
        running && "border-blue ring-3 ring-blue/15",
        waiting && "border-amber-fill ring-3 ring-amber-fill/20",
        shown && "shadow-pop outline-2 outline-ink/70 outline-offset-2",
      )}
    >
      <Ends />
      <div className="flex items-start gap-2">
        <AgentMark id={step.role} className="size-6 rounded-lg" />
        <p className="line-clamp-2 min-w-0 flex-1 font-medium text-[13px] leading-[1.35]">{step.title}</p>
      </div>
      <div className="flex items-center gap-1.5 text-[11.5px] text-ink-3">
        <StepMark status={waiting ? "waiting" : step.status} className="size-3.5 [&_svg]:size-2.5" />
        <span className={cn("min-w-0 flex-1 truncate", running && "text-blue", waiting && "text-amber")}>
          {now || agentName(step.role)}
        </span>
        {step.attempt > 1 && <span className="shrink-0">{step.attempt}번째</span>}
        <span className="tabular shrink-0">{time}</span>
      </div>
    </div>
  );
}

type Flow = "idle" | "moving" | "passed";

/** 계획, 검토, 보고가 어디까지 갔는지. */
function gateFlow(s: RunState, { name, round, turn }: Gate): Flow {
  const here = s.run.status === "running" && s.at.node === name && s.at.turn === turn;
  if (name === "review") {
    const finished = s.reviews.filter((r) => r.turn === turn).length;
    if (finished !== round) return finished > round ? "passed" : "idle";
    return here ? "moving" : "idle";
  }
  if (turn < s.run.turn) return "passed"; // 지난 요청
  if (here) return "moving";
  return s.nodes[name]?.status === "ok" ? "passed" : "idle";
}

const GateCard = memo(({ data }: NodeProps<GateNode>) => {
  const [label, Icon] = GATES[data.name];
  const flow = useRun((s) => gateFlow(s, data));
  return (
    <div
      style={GATE}
      className={cn(
        "flex items-center justify-center gap-1.5 rounded-full border border-line-strong border-dashed bg-surface font-medium text-[12.5px] text-ink-3 [&_svg]:size-3.5",
        flow === "passed" && "border-green-line border-solid text-ink [&_svg]:text-green",
        flow === "moving" && "border-blue border-solid text-blue ring-3 ring-blue/15",
      )}
    >
      <Ends />
      <Icon />
      {label}
    </div>
  );
});

/** 앞 단계가 끝나고 뒤 단계가 일하는 동안 바톤이 선을 따라 건너간다. */
const BatonEdge = memo((props: EdgeProps<Link>) => {
  const { from, to } = props.data ?? { from: "", to: "" };
  const still = useMedia("(prefers-reduced-motion: reduce)");
  const flow = useRun((s): Flow => {
    const reached = (id: string | Gate): Flow => {
      if (typeof id !== "string") return gateFlow(s, id);
      const step = s.steps.find((x) => x.id === id);
      if (step?.status === "running") return isActive(s) && !isWaiting(s, id) ? "moving" : "passed";
      return step?.status === "done" || step?.status === "failed" ? "passed" : "idle";
    };
    return reached(from) === "passed" ? reached(to) : "idle";
  });
  const [path] = getBezierPath(props);
  return (
    <>
      <BaseEdge
        path={path}
        style={{
          stroke: flow === "moving" ? "var(--blue)" : flow === "passed" ? "var(--green)" : "var(--line-strong)",
          strokeWidth: flow === "moving" ? 2 : 1.5,
          strokeDasharray: flow === "idle" ? "4 4" : undefined,
          strokeOpacity: flow === "passed" ? 0.55 : 1,
        }}
      />
      {flow === "moving" && !still && (
        <g>
          <rect x={-9} y={-3} width={18} height={6} rx={3} fill="var(--orange)" />
          <rect x={-4} y={-3} width={2} height={6} fill="var(--surface)" />
          <rect x={2} y={-3} width={2} height={6} fill="var(--surface)" />
          <animateMotion
            dur="1.9s"
            repeatCount="indefinite"
            path={path}
            rotate="auto"
            calcMode="spline"
            keyTimes="0;1"
            keySplines="0.45 0 0.3 1"
          />
        </g>
      )}
    </>
  );
});

const nodeTypes = { step: StepCard, gate: GateCard };
const edgeTypes = { baton: BatonEdge };
