import type { Page } from "@playwright/test";
import { asking, expect, start, status, test } from "./app";

test("지식: 문서를 넣고, 찾아보고, 지운다", async ({ page }) => {
  await page.goto("/knowledge");
  await expect(page.getByText("등록한 문서가 없습니다")).toBeVisible();
  await page.getByRole("button", { name: "직접 적기" }).click();
  const writer = page.getByRole("dialog", { name: "문서 적기" });
  await writer.getByLabel("제목", { exact: true }).fill("휴가 규정");
  await writer.getByLabel("내용").fill("# 연차\n\n연차는 사흘 전에 신청한다.\n\n# 반차\n\n반차는 하루 전까지 신청한다.");
  await writer.getByRole("button", { name: "등록" }).click();
  const line = page.getByRole("listitem").filter({ hasText: "휴가 규정" });
  await expect(line).toContainText("2조각");

  const file = { name: "배포 순서.md", mimeType: "text/markdown", buffer: Buffer.from("# 배포\n\n금요일에는 배포하지 않는다.") };
  await page.getByLabel("올릴 파일").setInputFiles(file);
  await expect(page.getByRole("listitem").filter({ hasText: "배포 순서.md" })).toContainText("1조각");
  await page.getByLabel("올릴 파일").setInputFiles(file);
  await expect(page.getByText("이미 있는 문서입니다: 배포 순서.md")).toBeVisible();

  await page.getByRole("button", { name: "휴가 규정" }).click();
  const chunks = page.getByRole("dialog", { name: "휴가 규정" });
  await expect(chunks).toContainText("반차는 하루 전까지 신청한다.");
  await page.keyboard.press("Escape");

  await page.getByLabel("문서에서 찾기").fill("금요일에 배포해도 돼?");
  await page.keyboard.press("Enter");
  await expect(page.getByRole("listitem").first()).toContainText("금요일에는 배포하지 않는다.");
  await page.getByLabel("문서에서 찾기").fill("");
  await line.getByRole("button", { name: "지우기" }).click();
  await page.getByRole("alertdialog").getByRole("button", { name: "지우기" }).click();
  await expect(line).toHaveCount(0);

  await page.getByRole("radio", { name: "기억" }).click();
  await expect(page.getByText("기억해 둔 것이 없습니다")).toBeVisible();
});

test("에이전트: 고치고, 되돌리고, 더하고, 지운다", async ({ page }) => {
  await page.goto("/agents");
  const writer = page.getByRole("button", { name: /^문서/ });
  await writer.click();
  const editor = page.getByRole("dialog");
  await editor.getByLabel("소개").fill("짧고 쉬운 글을 쓴다");
  await editor.getByRole("switch", { name: /지식/ }).click();
  await editor.getByRole("button", { name: "저장" }).click();
  await expect(editor).toBeHidden();
  await expect(writer).toContainText("고침");
  await expect(writer).toContainText("짧고 쉬운 글을 쓴다");
  await writer.click();
  await editor.getByRole("button", { name: "처음으로" }).click();
  await page.getByRole("alertdialog").getByRole("button", { name: "되돌리기" }).click();
  await expect(editor).toBeHidden();
  await expect(writer).not.toContainText("고침");

  await page.getByRole("button", { name: "팀원 더하기" }).click();
  await editor.getByLabel("이름").fill("번역");
  await editor.getByLabel("소개").fill("한국어와 영어를 옮긴다");
  await editor.getByLabel("지시").fill("뜻을 바꾸지 않고 자연스럽게 옮긴다.");
  await editor.getByRole("combobox", { name: "생각하는 정도" }).click();
  await page.getByRole("option", { name: /높음/ }).first().click();
  await editor.getByRole("button", { name: "저장" }).click();
  const translator = page.getByRole("button", { name: /^번역/ });
  await expect(translator).toContainText("생각 높음");
  await translator.click();
  await editor.getByRole("button", { name: "지우기" }).click();
  await page.getByRole("alertdialog").getByRole("button", { name: "지우기" }).click();
  await expect(translator).toHaveCount(0);
});

test("외부 도구: MCP 서버를 연결해 에이전트에게 준다", async ({ page }) => {
  await page.goto("/agents");
  await page.getByRole("radio", { name: "외부 도구" }).click();
  await page.getByRole("button", { name: "서버 연결하기" }).click();
  const editor = page.getByRole("dialog");
  await editor.getByLabel(/^이름/).fill("seats");
  await editor.getByLabel("실행할 프로그램").fill("no-such-program");
  await editor.getByRole("button", { name: "저장하고 연결" }).click();
  await expect(page.getByText("연결 안 됨")).toBeVisible();

  await page.getByRole("button", { name: /^seats/ }).click();
  await editor.getByLabel("실행할 프로그램").fill("uv");
  await editor.getByLabel("인자").fill("run\npython\n-m\ntests.mcp_tools");
  await editor.getByRole("button", { name: "저장하고 연결" }).click();
  await expect(page.getByText("도구 2개")).toBeVisible();
  await expect(page.getByText("seats__list_seats, seats__book_seat")).toBeVisible();
  await page.getByRole("button", { name: "다시 연결" }).click();
  await expect(page.getByText("도구 2개")).toBeVisible();

  await page.getByRole("radio", { name: "팀원" }).click();
  await page.getByRole("button", { name: /^분석/ }).click();
  await editor.getByRole("switch", { name: /seats/ }).click();
  await editor.getByRole("button", { name: "저장" }).click();
  await expect(page.getByRole("button", { name: /^분석/ })).toContainText("seats");

  await page.getByRole("radio", { name: "외부 도구" }).click();
  await page.getByRole("button", { name: /^seats/ }).click();
  await editor.getByRole("button", { name: "지우기" }).click();
  await page.getByRole("alertdialog").getByRole("button", { name: "지우기" }).click();
  await expect(page.getByText("연결한 서버가 없습니다")).toBeVisible();
});

test("평가: 문제를 만들고, 돌리고, 결과를 본다", async ({ page }) => {
  await page.goto("/evals");
  await page.getByRole("button", { name: "예시 문제로 시작하기" }).click();
  await page.waitForURL(/\/evals\/\w+$/);
  await page.getByRole("button", { name: "문제 고치기" }).click();
  const editor = page.getByRole("dialog", { name: "문제 고치기" });
  await editor.getByRole("button", { name: "문제 더하기" }).click();
  await editor.getByLabel("문제 이름").last().fill("소개하기");
  await editor.getByLabel("맡길 일").last().fill("너는 누구야?");
  await editor.getByLabel("찾을 말").last().fill("데모 모델");
  await editor.getByRole("button", { name: "저장" }).click();
  await expect(editor).toBeHidden();

  await page.getByRole("button", { name: "돌려 보기" }).click();
  const starter = page.getByRole("dialog", { name: "돌려 보기" });
  await starter.getByLabel("메모").fill("첫 시도");
  await starter.getByRole("button", { name: /번 풀게 하기/ }).click();
  await expect(starter).toBeHidden();
  const mine = page.getByRole("row", { name: /소개하기/ });
  await expect(mine.getByRole("button")).toContainText("통과");
  await expect(page.getByRole("columnheader", { name: /첫 시도/ })).not.toContainText("푸는 중", { timeout: 40_000 });
  await mine.getByRole("button").click();
  const result = page.getByRole("dialog");
  await expect(result).toContainText("답에 있어야 할 말: 데모 모델");
  await page.keyboard.press("Escape");

  await page.getByRole("link", { name: "평가" }).first().click();
  await expect(page.getByRole("link", { name: /기본 점검/ })).toContainText("통과");
  await page.getByRole("link", { name: /기본 점검/ }).click();
  await page.getByRole("button", { name: "더 보기" }).click();
  await page.getByRole("menuitem", { name: "묶음 지우기" }).click();
  await page.getByRole("alertdialog").getByRole("button", { name: "지우기" }).click();
  await expect(page.getByText("아직 문제가 없습니다")).toBeVisible();
});

const QWEN = "strata:qwen4-35b-a3b-ud-q4_k_xl";
const box = (page: Page, name: string) => page.getByRole("combobox", { name, exact: true });
async function pick(page: Page, name: string, option: RegExp) {
  await box(page, name).click();
  await page.getByRole("option", { name: option }).click();
}

test("설정: 바꾼 것이 남는다", async ({ page }) => {
  await page.goto("/settings");
  await page.getByRole("button", { name: "동시에 하는 단계 늘리기" }).click();
  await page.getByLabel("모델", { exact: true }).fill("ollama:qwen3");
  await page.getByLabel(/읽기 단가/).fill("0.1");
  await page.getByLabel(/쓰기 단가/).fill("0.4");
  await page.getByRole("button", { name: "더하기", exact: true }).click();
  await expect(page.getByRole("listitem").filter({ hasText: "ollama:qwen3" })).toContainText("$0.4");
  await page.getByRole("radio", { name: "어둡게" }).click();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");

  await page.reload();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  await expect(page.getByText("4", { exact: true })).toBeVisible();
  await page.getByRole("listitem").filter({ hasText: "ollama:qwen3" }).getByRole("button", { name: "지우기" }).click();
  await expect(page.getByText("ollama:qwen3")).toHaveCount(0);
  await page.getByRole("radio", { name: "밝게" }).click();
  await page.getByRole("button", { name: "동시에 하는 단계 줄이기" }).click();
});

test("설정: 기본 모델, 가벼운 모델, 대신 쓸 모델이 생각하는 정도를 따로 정한다", async ({ page }) => {
  const main = "기본 모델이 생각하는 정도";
  const light = "가벼운 모델이 생각하는 정도";
  const standIn = "Qwen4 35B A3B 대신 쓸 때 생각하는 정도";
  const saved = async () => {
    const { efforts, light_effort, fallback_models, fallback_efforts } = await (await page.request.get("/api/settings")).json();
    return [efforts, light_effort, fallback_models, fallback_efforts];
  };
  await page.goto("/settings");
  await expect(box(page, main)).toContainText("보통 (기본)");
  await pick(page, main, /^낮음/);

  await expect(box(page, light)).toContainText("낮음 (기본)");
  await pick(page, light, /^높음/);
  await pick(page, "가벼운 모델", /^Qwen4/);
  await expect(box(page, light)).toContainText("높음"); // 바꾼 모델에도 있는 정도면 그대로 둔다
  await pick(page, light, /^끄기/);
  await pick(page, "가벼운 모델", /^데모 모델/);
  await expect(box(page, light)).toContainText("낮음 (기본)"); // 없는 정도면 처음으로 돌아간다
  await pick(page, light, /^높음/);

  await page.getByText("Strata (로컬)").click();
  await pick(page, "Qwen4 35B A3B 생각하는 정도", /^아주 높음/);
  await pick(page, "대신 쓸 모델 더하기", /^Qwen4/);
  await expect(box(page, standIn)).toContainText("아주 높음 (기본)"); // 고르지 않으면 그 모델의 평소 정도다
  await pick(page, standIn, /^끄기/);
  await expect.poll(saved).toEqual([{ "demo:team": "low", [QWEN]: "xhigh" }, "high", [QWEN], { [QWEN]: "none" }]);

  await start(page);
  await asking(page).getByRole("button", { name: "시작하기" }).click();
  await asking(page).getByRole("button", { name: "11:30" }).click();
  await expect(asking(page)).toContainText("html.parser"); // 첫 단계의 결과를 확인한 뒤다
  await page.getByRole("tab", { name: "추적" }).click();
  for (const [who, level] of Object.entries({ 총괄: "낮음", 검토: "높음" })) {
    await page
      .getByRole("button", { name: new RegExp(who) })
      .first()
      .click();
    const call = page.getByRole("dialog", { name: `${who} 호출` });
    await expect(call).toContainText(`생각하는 정도${level}`);
    await call.getByRole("button", { name: "닫기" }).click();
  }

  await page.goto("/settings");
  await expect(box(page, main)).toContainText("낮음");
  await expect(box(page, light)).toContainText("높음");
  await expect(box(page, standIn)).toContainText("끄기");
  await page.getByRole("button", { name: "빼기" }).click();
  await expect.poll(saved).toEqual([{ "demo:team": "low", [QWEN]: "xhigh" }, "high", [], {}]);
  await page.request.patch("/api/settings", { data: { efforts: {}, light_effort: "" } });
});

test("홈: 고른 선택을 기본값으로 저장한다", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: "계획부터 확인" }).click();
  await page.getByRole("menuitem", { name: /위험한 일만 확인/ }).click();
  await page.getByRole("button", { name: "세부 설정" }).click();
  await page.getByLabel("예산(달러)").fill("3");
  await page.getByRole("button", { name: "지금 고른 것을 기본값으로 저장" }).click();
  await expect(page.getByText("새 작업의 기본값으로 저장했습니다")).toBeVisible();
  await page.reload();
  await expect(page.getByRole("button", { name: "위험한 일만 확인" })).toBeVisible();
  await page.goto("/settings");
  await expect(page.getByLabel("예산(달러)")).toHaveValue("3");
  const defaults = { approval: "all", budget_usd: null };
  await page.request.patch("/api/settings", { data: { options: defaults } });
});

test("모델: 그 모델이 받는 만큼만 생각하는 정도를 고르고, 모델마다 따로 정해 둔다", async ({ page }) => {
  const menu = page.locator("main button", { hasText: /^(데모 모델|Qwen4)/ }); // 메뉴가 열려 있을 때도 본다
  const levels = page.getByRole("menuitemradio");
  const chosen = page.getByRole("menuitemradio", { checked: true });
  await page.goto("/");
  await expect(menu).toHaveText("데모 모델 · 보통");
  await menu.click();
  await expect(levels).toHaveText(["낮음", "보통", "높음"]);
  await levels.filter({ hasText: "높음" }).click();
  await expect(chosen).toHaveText("높음"); // 고른 뒤에도 메뉴가 열려 있어 모델까지 이어서 고를 수 있다
  await expect(menu).toHaveText("데모 모델 · 높음");
  await page.getByRole("menuitem", { name: "Qwen4 35B A3B" }).click();
  await expect(menu).toHaveText("Qwen4 35B A3B"); // 앞 모델에서 고른 정도를 가져오지 않는다

  await menu.click();
  await expect(levels).toHaveText(["기본", "끄기", "낮음", "높음", "아주 높음"]);
  await expect(chosen).toHaveText("기본");
  await levels.filter({ hasText: "아주 높음" }).click();
  await page.keyboard.press("Escape");
  await page.getByRole("button", { name: "세부 설정" }).click();
  await page.getByRole("button", { name: "지금 고른 것을 기본값으로 저장" }).click();
  await expect(page.getByText("새 작업의 기본값으로 저장했습니다")).toBeVisible();
  await expect(page.getByRole("button", { name: "지금 고른 것을 기본값으로 저장" })).toHaveCount(0);

  await page.goto("/settings");
  await expect(box(page, "기본 모델")).toContainText("Qwen4 35B A3B");
  await expect(box(page, "기본 모델이 생각하는 정도")).toContainText("아주 높음");
  await page.getByText("데모 (키 없이 체험)").click();
  await page.getByRole("combobox", { name: "데모 모델 생각하는 정도" }).click();
  await expect(page.getByRole("option")).toHaveText([/^낮음/, /^보통 \(기본\)/, /^높음/]);
  await page.getByRole("option", { name: /^낮음/ }).click();
  await expect
    .poll(async () => (await (await page.request.get("/api/settings")).json()).efforts)
    .toEqual({ [QWEN]: "xhigh", "demo:team": "low" });
  await page.request.patch("/api/settings", { data: { default_model: "demo:team", efforts: {} } });
});

test("구조: 칸을 누르면 설명이 바뀐다", async ({ page }) => {
  await page.goto("/structure");
  await page
    .getByRole("button", { name: /PostgreSQL/ })
    .first()
    .click();
  await expect(page.getByRole("complementary")).toContainText("PostgreSQL");
  await page.getByRole("radio", { name: "LangGraph 그래프" }).click();
  await page.getByRole("button", { name: /^dispatch/ }).click();
  await expect(page.getByRole("complementary")).toContainText("dispatch");
  await expect(page).toHaveURL(/part=dispatch/);
});

test("찾기, 목록, 없는 주소", async ({ page }) => {
  await start(page, "찾을 작업입니다. 너는 누구야?");
  await expect(status(page, "끝남")).toBeVisible();
  await page.keyboard.press("Control+k");
  await page.getByRole("combobox", { name: "작업이나 화면 찾기" }).fill("사용량");
  await page.keyboard.press("Enter");
  await expect(page.getByRole("heading", { name: "사용량" })).toBeVisible();
  await expect(page.getByText("모델 호출")).toBeVisible();

  await page.keyboard.press("Control+k");
  await page.getByRole("combobox", { name: "작업이나 화면 찾기" }).fill("찾을 작업");
  await expect(page.getByRole("option", { name: /데모 모델 소개/ })).toBeVisible();
  await page.keyboard.press("Escape");

  await page.goto("/runs");
  await page.getByLabel("작업 찾기").fill("찾을 작업");
  await expect(page.getByRole("main").getByRole("link", { name: /데모 모델 소개/ })).toHaveCount(1);
  await page.getByRole("combobox", { name: "상태" }).click();
  await page.getByRole("option", { name: "실패" }).click();
  await expect(page.getByText("찾는 작업이 없습니다")).toBeVisible();

  await page.goto("/no-such-page");
  await expect(page.getByText("없는 화면입니다")).toBeVisible();
});

test("API 문서", async ({ page }) => {
  await page.goto("/settings");
  const opened = page.waitForEvent("popup");
  await page.getByRole("link", { name: "문서 열기" }).click();
  const docs = await opened;
  await expect(docs.getByRole("heading", { name: /바톤 API/ })).toBeVisible();
  await docs.getByText("일을 맡긴다", { exact: true }).click();
  await expect(docs.getByRole("button", { name: "Try it out" })).toBeVisible();
});

test.describe("거절되는 요청", () => {
  test.use({ expected: [/404/] });

  test("없는 작업", async ({ page }) => {
    await page.goto("/runs/000000000000");
    await expect(page.getByText("없는 작업입니다")).toBeVisible();
    await page.getByRole("link", { name: "작업 목록 보기" }).click();
    await expect(page).toHaveURL(/\/runs$/);
  });
});

test.describe("연결", () => {
  test.use({ expected: [/ERR_INTERNET_DISCONNECTED/] });

  test("서버와 끊기면 알리고, 이어지면 사라진다", async ({ page, context }) => {
    await page.goto("/runs");
    await page.getByText("새 작업").first().waitFor();
    const banner = page.getByText("서버와 연결이 끊겼습니다");
    await context.setOffline(true);
    await expect(banner).toBeVisible();
    await context.setOffline(false);
    await expect(banner).toBeHidden();
  });
});
