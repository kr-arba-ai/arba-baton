import { describe, expect, test } from "vitest";
import { ago, between, bytes, duration, modelName, money, tokens } from "./format";
import { splitBlocks } from "./markdown";

describe("숫자를 글로", () => {
  test.each([
    [0, "0ms"],
    [949, "949ms"],
    [1234, "1.2초"],
    [59_400, "59초"],
    [59_600, "1분"],
    [85_000, "1분 25초"],
    [3_600_000, "1시간"],
    [5_400_000, "1시간 30분"],
  ])("%d ms → %s", (ms, text) => expect(duration(ms)).toBe(text));

  test("토큰, 금액, 크기", () => {
    expect([999, 1000, 87_310, 244_704, 2_120_000].map(tokens)).toEqual(["999", "1k", "87.3k", "245k", "2.12M"]);
    expect([0, 0.00001, 0.0042, 0.509, 3.514].map(money)).toEqual(["$0", "<$0.0001", "$0.0042", "$0.509", "$3.51"]);
    expect([12, 4911, 3 * 1024 ** 2].map(bytes)).toEqual(["12B", "4.8KB", "3.0MB"]);
  });

  test("시각", () => {
    const now = Date.parse("2026-01-02T03:00:00Z");
    expect(ago("2026-01-02T02:59:50Z", now)).toBe("방금");
    expect(ago("2026-01-02T02:30:00Z", now)).toBe("30분 전");
    expect(ago("2026-01-01T03:00:00Z", now)).toBe("어제");
    expect(between("2026-01-02T03:00:00Z", null, now + 500)).toBe(500);
    expect(between("2026-01-02T03:00:00Z", "2026-01-02T02:00:00Z"), "시계가 어긋나도 음수가 되지 않는다").toBe(0);
  });

  test("모델 이름", () => {
    const names = {
      "claude-code:claude-opus-5-6": "Claude Opus 5.6",
      "anthropic:claude-fable-5": "Claude Fable 5",
      "codex:gpt-6-luna": "GPT-6 Luna",
      "openai:gpt-6.2": "GPT-6.2",
      "antigravity:gemini-helium": "Gemini Helium",
      "google_genai:gemini-4-hydrogen": "Gemini 4 Hydrogen",
      "strata:qwen4-35b-a3b-ud-q4_k_xl": "Qwen4 35B A3B",
      "strata:hy4-flash-q8_0": "Hy4 Flash",
      "ollama:qwen3:8b": "qwen3:8b",
      "demo:team": "데모 모델",
      "": "",
    };
    expect(Object.keys(names).map(modelName)).toEqual(Object.values(names));
  });
});

describe("마크다운 나누기", () => {
  test("빈 줄에서 나누되 코드 블록과 목록은 나누지 않는다", () => {
    const code = "```python\na = 1\n\nb = 2\n```";
    const list = "- 하나\n\n- 둘\n\n  이어지는 설명";
    expect(splitBlocks(`제목\n\n${code}\n\n${list}\n\n끝`).map((b) => b.trim())).toEqual(["제목", code, list, "끝"]);
  });

  test("아직 닫히지 않은 코드 블록은 한 덩어리다", () => {
    expect(splitBlocks("글\n\n```\n가\n\n나")).toHaveLength(2);
    expect(splitBlocks("````\n```\n\n```\n````\n\n끝")).toHaveLength(2);
    expect(splitBlocks("\n\n")).toEqual([]);
  });
});
