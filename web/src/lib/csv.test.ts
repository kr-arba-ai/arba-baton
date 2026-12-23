import { expect, test } from "vitest";
import { isNumeric, parseTable } from "./csv";

test("따옴표 안의 쉼표, 줄바꿈, 따옴표는 글의 일부다", () => {
  expect(parseTable('이름,말\r\n가나,"안녕, ""친구""\n반가워"\r\n다라,\r\n', ",")).toEqual([
    ["이름", "말"],
    ["가나", '안녕, "친구"\n반가워'],
    ["다라", ""],
  ]);
});

test("마지막 줄바꿈이 없어도 되고, 빈 줄은 뺀다", () => {
  expect(parseTable("a\tb\n\n1\t2", "\t")).toEqual([
    ["a", "b"],
    ["1", "2"],
  ]);
  expect(parseTable("", ",")).toEqual([]);
});

test("숫자로 볼 칸", () => {
  expect(["12", "1,234.5", "-3%", "$0.51", "+7"].every(isNumeric)).toBe(true);
  expect(["2026-12-22", "약 3", "", "1.2.3", "-"].some(isNumeric)).toBe(false);
});
