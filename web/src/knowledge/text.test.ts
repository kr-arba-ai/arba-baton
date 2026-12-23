import { describe, expect, test } from "vitest";
import type { Source } from "@/lib/types";
import { headings, linkUp, numbersIn, splitNames, whileTyping, withSources } from "./text";

const link = (text: string) =>
  linkUp(text, new Set([1, 2, 3, 4]), (title) => ["연차", "반차(半日)"].includes(title.trim())).replaceAll("\u2060", "");

describe("근거 번호와 글 링크", () => {
  test.each([
    ["번호마다 하나씩 잇고 앞의 빈칸을 없앤다", "사흘 전 [1, 3] 하루", "사흘 전[1](#cite/1)[3](#cite/3) 하루"],
    [
      "문장 부호는 번호 앞으로 옮긴다",
      "사흘 전이고 [1], 끝이다 [2][3].",
      "사흘 전이고,[1](#cite/1) 끝이다.[2](#cite/2)[3](#cite/3)",
    ],
    ["번호 사이의 쉼표는 뺀다", "끝이다 [1], [2].", "끝이다.[1](#cite/1)[2](#cite/2)"],
    ["모르는 번호의 문장 부호는 그대로 둔다", "부록 [9]. 끝", "부록 [9]. 끝"],
    ["`2-4`는 셋이다", "길다[2-4]", "길다[2](#cite/2)[3](#cite/3)[4](#cite/4)"],
    ["모르는 번호는 글에 원래 있던 것이다", "부록 [9]와 [2026]", "부록 [9]와 [2026]"],
    ["있는 글만 잇는다", "[[연차]]와 [[없는 글]]", "[연차](/knowledge?page=%EC%97%B0%EC%B0%A8)와 없는 글"],
    [
      "보이는 글이 따로 있고, 주소의 괄호가 링크를 끊지 않는다",
      "[[반차(半日)|반나절]]",
      "[반나절](/knowledge?page=%EB%B0%98%EC%B0%A8%28%E5%8D%8A%E6%97%A5%29)",
    ],
    [
      "코드와 원래 있던 링크는 건드리지 않는다",
      "`a[1]` [2](https://a.b)\n```\nb[1]\n```",
      "`a[1]` [2](https://a.b)\n```\nb[1]\n```",
    ],
  ])("%s", (_, text, expected) => expect(link(text)).toBe(expected));

  test("본문에서 쓴 번호를 모은다", () => {
    expect([...numbersIn("하나 [1]. 둘 [2-3, 1]\n`a[9]`")]).toEqual([1, 2, 3]);
  });

  test("쓰는 동안에는 번호와 아직 닫지 않은 괄호를 감춘다", () => {
    const typed = "연차는 [1] [[연차 신청|신청]]한다 [2";
    expect(whileTyping(typed)).toBe("연차는 신청한다");
    expect(whileTyping("이어서 [[반")).toBe("이어서");
  });
});

test("복사할 때는 번호가 무엇인지 함께 적는다", () => {
  const source: Source = { n: 1, document_id: "d", position: 0, title: "휴가 규정", heading: "연차", content: "" };
  expect(withSources("사흘 전 [1]", [source])).toBe("사흘 전 [1]\n\n근거\n[1] 휴가 규정 › 연차\n");
  expect(withSources("모른다", [])).toBe("모른다");
});

test("목차는 코드 안의 #를 소제목으로 보지 않는다", () => {
  const body = "## 신청 [1]\n글\n```sh\n## 주석\n```\n### [[연차]] `쓰기`\n#### 작은 것";
  expect(headings(body)).toEqual([
    { level: 2, text: "신청" },
    { level: 3, text: "연차 쓰기" },
  ]);
});

test("다른 이름은 쉼표로 나누고 겹치는 것을 뺀다", () => {
  expect(splitNames(" 연가, 휴가 ,, 연가 ")).toEqual(["연가", "휴가"]);
});
