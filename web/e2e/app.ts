import { test as base, expect, type Page } from "@playwright/test";

/** 화면에서 오류가 나면 실패한다. 일부러 거절당하는 요청을 보내는 시험은 `expected`에 그 말을 적는다. */
export const test = base.extend<{ expected: RegExp[]; noErrors: undefined }>({
  expected: [[], { option: true }],
  noErrors: [
    async ({ page, expected }, use) => {
      const problems: string[] = [];
      page.on("pageerror", (error) => problems.push(error.message));
      page.on("console", (message) => {
        if (["error", "warning"].includes(message.type())) problems.push(message.text());
      });
      // 실패한 시험이 남긴 작업이 승인함에 있으면 다음 시험이 헷갈린다
      for (const { run_id } of await (await page.request.get("/api/approvals")).json())
        await page.request.post(`/api/runs/${run_id}/cancel`);
      await use(undefined);
      expect(problems.filter((text) => !expected.some((e) => e.test(text)))).toEqual([]);
    },
    { auto: true },
  ],
});
export { expect };

export const VOTE = "팀원들이 점심 메뉴를 고를 수 있는 투표 페이지와 안내문을 만들어 줘";

/** 작업 화면이 답을 기다리는 칸. */
export const asking = (page: Page) => page.getByRole("region", { name: "답이 필요합니다" });
export const status = (page: Page, text: string) => page.locator("main header").first().getByText(text, { exact: true });

/** 끝난 작업은 계획을 한 줄로 접어 둔다. 눌러서 단계들을 편다. */
export const unfold = (page: Page) =>
  page
    .getByRole("region", { name: "대화" })
    .getByRole("button", { name: /단계 \d+개/ })
    .last()
    .click();

/** 홈에서 일을 맡기고 작업 화면이 열릴 때까지 기다린다. */
export async function start(page: Page, goal = VOTE) {
  await page.goto("/");
  await page.getByLabel("맡길 일").fill(goal);
  await page.getByRole("button", { name: "보내기" }).click();
  await page.waitForURL(/\/runs\/\w+$/);
}

/** 데모 작업이 묻는 것(계획, 마감 시간, 명령)에 차례로 답해 끝까지 간다. */
export async function finish(page: Page, from: "plan" | "question" | "tool" = "plan") {
  if (from === "plan") await asking(page).getByRole("button", { name: "시작하기" }).click();
  if (from !== "tool") await asking(page).getByRole("button", { name: "11:30" }).click();
  await asking(page).getByRole("button", { name: "허락", exact: true }).click();
  await expect(status(page, "끝남")).toBeVisible();
}
