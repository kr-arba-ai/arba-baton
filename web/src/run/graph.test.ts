import { expect, test } from "vitest";
import { arrange } from "./graph";

const place = (graph: ReturnType<typeof arrange>) => new Map(graph.nodes.map((n) => [n.id, n.position]));
const links = (graph: ReturnType<typeof arrange>) => graph.edges.map((e) => `${e.source}>${e.target}`).sort();

test("계획에서 보고까지 왼쪽에서 오른쪽으로, 나란한 단계는 적힌 순서대로 위에서 아래로 놓는다", () => {
  const graph = arrange(
    [
      ["a", []],
      ["b", []],
      ["c", []],
      ["sum", ["a", "b", "c"]],
    ],
    { review: true },
  );
  expect(links(graph)).toEqual(
    ["#plan>a", "#plan>b", "#plan>c", "a>sum", "b>sum", "c>sum", "sum>#review0", "#review0>#report"].sort(),
  );
  const at = place(graph);
  const x = (id: string) => at.get(id)?.x as number;
  const y = (id: string) => at.get(id)?.y as number;
  expect([x("#plan"), x("a"), x("sum"), x("#review0"), x("#report")]).toEqual(
    [x("#plan"), x("a"), x("sum"), x("#review0"), x("#report")].toSorted((m, n) => m - n),
  );
  expect(x("a")).toBe(x("c"));
  expect(y("a")).toBeLessThan(y("b"));
  expect(y("b")).toBeLessThan(y("c"));
});

test("검토가 더한 단계는 그 검토 뒤에 놓고 다시 검토로 잇는다", () => {
  const steps: [string, string[]][] = [
    ["a", []],
    ["b", ["a"]],
    ["fix", []],
  ];
  const graph = arrange(steps, { review: true, added: [["fix"]] });
  expect(links(graph)).toEqual(["#plan>a", "a>b", "b>#review0", "#review0>fix", "fix>#review1", "#review1>#report"].sort());
});

test("한 단계짜리나 검토를 끈 작업에는 검토가 없다", () => {
  expect(links(arrange([["a", []]], { review: true }))).toEqual(["#plan>a", "a>#report"].sort());
  const two: [string, string[]][] = [
    ["a", []],
    ["b", ["a", "지난 요청의 단계"]],
  ];
  expect(links(arrange(two, { review: false }))).toEqual(["#plan>a", "a>b", "b>#report"].sort());
  expect(arrange([], { review: true })).toEqual({ nodes: [], edges: [] });
});
