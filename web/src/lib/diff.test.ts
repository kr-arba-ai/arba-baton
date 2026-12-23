import { expect, test } from "vitest";
import { compare, type Piece } from "./diff";

const MARK = { same: "", added: "+", removed: "-" };
const drawn = (lines: Piece[][]) => lines.map((line) => line.map((p) => `${MARK[p.kind]}${p.text}`).join("|"));

test("더하거나 뺀 줄만 표시한다", () => {
  expect(drawn(compare("하나\n둘\n셋", "하나\n셋\n넷"))).toEqual(["하나", "-둘", "셋", "+넷"]);
  expect(drawn(compare("같다", "같다"))).toEqual(["같다"]);
});

test("조금 고친 줄은 낱말까지, 많이 고친 줄은 통째로 견준다", () => {
  expect(drawn(compare("연차는 사흘 전에 신청한다.", "연차는 이틀 전에 신청한다."))).toEqual([
    "연차는 |-사흘|+이틀| 전에 신청한다.",
  ]);
  expect(drawn(compare("연차는 사흘 전에 신청한다.", "반차 규정이 바뀌었다."))).toEqual([
    "-연차는 사흘 전에 신청한다.",
    "+반차 규정이 바뀌었다.",
  ]);
});

test("빈 글과 견준다", () => {
  expect(drawn(compare("", "새 글"))).toEqual(["-", "+새 글"]);
});
