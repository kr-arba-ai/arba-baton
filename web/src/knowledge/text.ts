/** 위키 글과 답에 적힌 근거 번호 `[3]`과 글 링크 `[[제목]]`을 다룬다. 문법은 서버의 domain/wiki.py와 같다. */

import type { Source, WikiText } from "@/lib/types";
import { pageUrl } from "./urls";

const CODE = /(^(?:```|~~~)[^\n]*\n[\s\S]*?^(?:```|~~~)[ \t]*$|`[^`\n]+`)/m;
const CITE = /[ \t]*(?<!\[)\[\^?([1-9]\d{0,2}(?:\s*[,\-–~]\s*\^?[1-9]\d{0,2})*)\](?![(\]])/g;
const LINK = /\[\[([^[\]|\n]+?)(?:\|([^[\]\n]+?))?\]\]/g;

/** 제목을 견줄 때 쓰는 모양. 대소문자와 빈칸의 차이는 같은 제목으로 본다. */
export const key = (title: string) => title.replace(/\s+/g, " ").trim().toLowerCase();

/** 코드는 그대로 두고 나머지 글에만 적용한다. */
const outsideCode = (text: string, change: (part: string) => string) =>
  text
    .split(CODE)
    .map((part, i) => (i % 2 ? part : change(part)))
    .join("");

/** `1, 3`이나 `2-4`처럼 적은 것을 번호들로 푼다. */
function spread(inside: string): number[] {
  return inside.split(",").flatMap((part) => {
    const [from = 0, to = from] = (part.match(/\d+/g) ?? []).map(Number);
    return to > from && to <= from + 20 ? Array.from({ length: to - from + 1 }, (_, i) => from + i) : [from];
  });
}

/** 글에 적힌 근거 번호들. */
export function numbersIn(text: string): Set<number> {
  const found = new Set<number>();
  outsideCode(text, (part) => {
    for (const [, inside = ""] of part.matchAll(CITE)) for (const n of spread(inside)) found.add(n);
    return part;
  });
  return found;
}

const escaped = (text: string) => text.trim().replace(/[\\*_~[\]<>]/g, "\\$&");

const JOINER = "\u2060"; // 보이지 않는 이음 글자. 번호가 문장에서 떨어져 혼자 다음 줄로 가지 않게 한다
const BETWEEN = /(?<=\(#cite\/\d+\)),(?=\u2060\[)/g; // `[1], [2]`의 쉼표
const BEFORE_STOP = /((?:\u2060\[\d+\]\(#cite\/\d+\))+)([.,!?])(?=\s|$)/g;

/** 번호는 `#cite/번호`로, 글 링크는 그 글의 주소로 잇는다. 모르는 번호는 그대로 두고, 없는 글은 글자로 남긴다. 번호는 문장 부호 뒤에 놓는다. */
export function linkUp(text: string, numbers: ReadonlySet<number>, known: (title: string) => boolean): string {
  return outsideCode(text, (part) =>
    part
      .replace(LINK, (_, title: string, label = title) =>
        known(title) ? `[${escaped(label)}](${pageUrl(title.trim())})` : escaped(label),
      )
      .replace(CITE, (whole, inside: string) => {
        const found = spread(inside).filter((n) => numbers.has(n));
        return found.length ? found.map((n) => `${JOINER}[${n}](#cite/${n})`).join("") : whole;
      })
      .replace(BETWEEN, "")
      .replace(BEFORE_STOP, "$2$1"),
  );
}

/** 쓰는 중인 글. 번호는 다 쓴 뒤에야 정해지므로 감추고, 아직 닫지 않은 괄호도 감춘다. */
export const whileTyping = (text: string) =>
  outsideCode(text, (part) => part.replace(LINK, (_, title: string, label = title) => escaped(label)).replace(CITE, "")).replace(
    /[ \t]*\[{1,2}[^[\]\n]*$/,
    "",
  );

/** 다른 곳에 붙여 넣을 글. 번호가 무엇을 가리키는지 끝에 적는다. */
export const withSources = (text: string, sources: Source[]) =>
  sources.length ? `${text}\n\n근거\n${sources.map((s) => `[${s.n}] ${where(s)}`).join("\n")}\n` : text;

/** `안내 > 휴가 > 연차`에서 `연차`. 문서 이름과 함께 보이므로 맨 끝만으로 알 수 있다. */
export const lastHeading = (heading: string) => heading.split(" > ").at(-1) ?? "";

export const where = ({ title, heading }: Pick<Source, "title" | "heading">) =>
  heading ? `${title} › ${lastHeading(heading)}` : title;

/** 본문의 소제목들. 목차를 만든다. */
export const headings = (body: string) =>
  [...body.replace(/^(```|~~~)[^\n]*\n[\s\S]*?^\1[ \t]*$/gm, "").matchAll(/^(#{2,3}) +(.+)$/gm)].map(
    ([, marks = "", text = ""]) => ({
      level: marks.length,
      text: text
        .replace(LINK, (_, title: string, label = title) => label)
        .replace(CITE, "")
        .replace(/[*_`]/g, ""),
    }),
  );

/** 다른 이름은 쉼표로 나눠 적는다. */
export const splitNames = (text: string) => [...new Set(text.split(",").map((name) => name.trim()))].filter(Boolean);

/** 지난 판이나 제안과 견줄 글. 제목과 요약이 바뀐 것도 보이게 본문 앞에 적는다. */
export const wholeText = ({ title, summary, aliases, body }: WikiText) =>
  [title, summary, `다른 이름: ${aliases.join(", ") || "없음"}`, "", body].join("\n");
