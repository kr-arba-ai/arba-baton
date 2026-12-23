import { expect, test } from "vitest";
import type { KnowledgeDocument } from "@/lib/types";
import { callsFor, unfiled } from "./view";

const document = (more: Partial<KnowledgeDocument>) =>
  ({ status: "ready", chunk_count: 6, wiki: "", ...more }) as KnowledgeDocument;

test("위키에 넣을 문서는 다 읽었고 글이 있고 아직 넣지 않은 것이다", () => {
  const waiting = document({ wiki: "waiting" });
  const all = [document({ wiki: "done" }), document({ chunk_count: 0 }), document({ status: "indexing" }), waiting];
  expect(unfiled(all)).toEqual([waiting]);
  expect(unfiled()).toEqual([]);
});

test("모델을 부를 횟수는 글의 수만큼 늘고, 긴 문서는 나눠 읽는 만큼 늘어난다", () => {
  const calls = (...counts: number[]) => callsFor(counts.map((chunk_count) => ({ chunk_count })));
  expect(calls()).toBe(0);
  expect(calls(1)).toBe(4);
  expect(calls(6)).toBe(6);
  expect(calls(40), "한 번에 여덟 개까지만 쓴다").toBe(10);
  expect(calls(80)).toBe(20);
  expect(calls(6, 80)).toBe(26);
});
