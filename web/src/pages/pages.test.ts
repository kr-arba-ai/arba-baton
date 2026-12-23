import { expect, test } from "vitest";
import { roundUp } from "@/parts/charts";
import { draw } from "./structure";
import { eachDay } from "./usage";

test("눈금은 가장 큰 값보다 작지 않은 반듯한 수다", () => {
  expect([0, 0.7, 1, 13, 21, 260, 999].map(roundUp)).toEqual([1, 1, 1, 20, 25, 500, 1000]);
});

test("쓰지 않은 날도 0으로 채운다", () => {
  const used = { key: "2026-03-01", calls: 3, errors: 0, input_tokens: 1, cached_tokens: 0, output_tokens: 1, cost_usd: 0.1 };
  const days = eachDay([used], 3, new Date(2026, 2, 2));
  expect(days.map((d) => [d.key, d.calls])).toEqual([
    ["2026-02-28", 0],
    ["2026-03-01", 3],
    ["2026-03-02", 0],
  ]);
});

test("서버가 알려 준 그래프를 위에서 아래로 그린다", () => {
  const ids = ["__start__", "plan", "confirm", "step:work", "step:verify", "__end__"];
  const pairs = [
    ["__start__", "plan"],
    ["plan", "confirm"],
    ["confirm", "plan"],
    ["confirm", "step:work"],
    ["step:work", "step:verify"],
    ["step:work", "step:work"],
    ["step:verify", "__end__"],
  ] as const;
  const { nodes, edges, group } = draw({
    nodes: ids.map((id) => ({ id, name: id, kind: "node" }) as never),
    edges: pairs.map(([source, target]) => ({ source, target, conditional: false })),
  });
  expect(nodes.map((n) => n.id)).toEqual(ids);
  const y = (id: string) => nodes.find((n) => n.id === id)?.y as number;
  expect(ids.map(y)).toEqual(ids.map(y).toSorted((a, b) => a - b));
  expect(edges.every((e) => /^M[\d.,-]+C/.test(e.path) && !e.path.includes("NaN"))).toBe(true);
  const inside = nodes.filter((n) => n.id.startsWith("step:"));
  expect(group && inside.every((n) => n.x >= group.x && n.y >= group.y && n.y + n.height <= group.y + group.height)).toBe(true);
});

test("노드 옆으로 멀리 돌아가는 선도 그림 안에 든다", () => {
  const ids = ["__start__", "pick", "plan", "write", "save", "__end__"];
  const pairs = ["__start__>pick", "pick>plan", "pick>__end__", "plan>write", "plan>save", "write>save", "save>pick"];
  const { width, nodes, edges } = draw({
    nodes: ids.map((id) => ({ id, name: id })),
    edges: pairs.map((pair) => {
      const [source = "", target = ""] = pair.split(">");
      return { source, target, conditional: false };
    }),
  });
  const across = edges.flatMap((e) => [...e.path.matchAll(/(-?[\d.]+),-?[\d.]+/g)].map((m) => Number(m[1])));
  expect(Math.min(...across, ...nodes.map((n) => n.x))).toBeGreaterThanOrEqual(0);
  expect(Math.max(...across, ...nodes.map((n) => n.x + n.width))).toBeLessThanOrEqual(width);
});
