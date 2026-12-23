import { asking, expect, finish, start, status, test, unfold, VOTE } from "./app";

test("계획을 고쳐 시작하고, 묻는 것에 답하고, 결과를 열어 본다", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: "점심 투표 페이지" }).click();
  await expect(page.getByLabel("맡길 일")).toHaveValue(/투표 페이지를 만들고/);
  await page.keyboard.press("Enter");
  await page.waitForURL(/\/runs\/\w+$/);

  await expect(asking(page)).toContainText("이 계획대로 시작할까요?");
  await expect(page.locator(".react-flow__node-step")).toHaveCount(3);
  await asking(page).getByRole("button", { name: "직접 고치기" }).click();
  const editor = page.getByRole("dialog", { name: "계획 고치기" });
  await editor.getByLabel("할 일").nth(2).fill("짧은 안내문 쓰기");
  await editor.getByRole("button", { name: "이대로 시작하기" }).click();
  await expect(editor).toBeHidden();

  await expect(asking(page)).toContainText("투표 마감 시간은 언제로 할까요?");
  await asking(page).getByRole("button", { name: "12:00" }).click();
  await expect(asking(page)).toContainText("html.parser");
  await page.keyboard.press("Control+Enter");
  await expect(status(page, "끝남")).toBeVisible();

  const talk = page.getByRole("region", { name: "대화" });
  await expect(talk).toContainText("마감 시간(12:00)");
  await expect(talk.getByRole("button", { name: /짧은 안내문 쓰기/ })).toBeHidden(); // 끝나면 답이 먼저 보이게 접는다
  await unfold(page);
  await expect(talk).toContainText("전체 검토를 통과했습니다");

  // 안내문은 첫 확인에서 마감 시간이 빠져 돌아왔다가 고쳐졌다
  const work = page.getByRole("region", { name: "진행 상황" });
  await talk.getByRole("button", { name: /짧은 안내문 쓰기/ }).click();
  await work.getByRole("radio", { name: "진행" }).click();
  await expect(work).toContainText("부족한 점이 있어 돌려보냈습니다");
  await expect(work).toContainText("확인을 통과했습니다");
  await work.getByRole("radio", { name: "지시" }).click();
  await expect(work).toContainText("다 됐다고 볼 기준");

  await talk.getByRole("button", { name: "index.html" }).last().click();
  const made = page.frameLocator('iframe[title="index.html"]');
  await made.getByRole("button", { name: /비빔밥/ }).click();
  await expect(made.getByRole("button", { name: /비빔밥/ })).toContainText("3표");
  await work.getByRole("radio", { name: "소스" }).click();
  await expect(work.locator("pre").last()).toContainText("<!doctype html>", { ignoreCase: true });
  await work.getByRole("button", { name: "안내문.md" }).click();
  await expect(work).toContainText("12:00에 마감");

  await work.getByRole("tab", { name: "추적" }).click();
  await work.getByRole("button", { name: /총괄/ }).first().click();
  const call = page.getByRole("dialog", { name: "총괄 호출" });
  await expect(call).toContainText("보낸 것");
  await expect(call).toContainText("받은 것");
  await call.getByRole("button", { name: "닫기" }).click();
});

test("계획을 되돌려 보내면 다시 세운다", async ({ page }) => {
  await start(page);
  await expect(page.locator(".react-flow__node-step")).toHaveCount(3);
  await page.getByLabel("글로 답하기").fill("안내문은 빼 줘");
  await page.keyboard.press("Enter");
  await expect(page.locator(".react-flow__node-step")).toHaveCount(2);
  await expect(page.getByRole("region", { name: "대화" })).toContainText("안내문은 빼 줘");

  await asking(page).getByRole("button", { name: "시작하기" }).click();
  await asking(page).getByRole("button", { name: "알아서 정해 줘" }).click();
  await asking(page).getByRole("button", { name: "거절" }).click();
  await expect(status(page, "끝남")).toBeVisible();
  await page.locator(".react-flow__node-step", { hasText: "투표 페이지 만들기" }).click();
  await expect(page.getByRole("region", { name: "진행 상황" })).toContainText("명령은 돌리지 못했으니");
});

test("실행할 명령을 고쳐서 허락한다", async ({ page }) => {
  await start(page);
  await asking(page).getByRole("button", { name: "시작하기" }).click();
  await expect(asking(page)).toContainText("투표 마감 시간은 언제로 할까요?");
  await page.getByLabel("글로 답하기").fill("13:15");
  await page.keyboard.press("Enter");
  await asking(page).getByRole("button", { name: "고치기", exact: true }).click();
  await asking(page).getByLabel("실행할 명령").fill("python -c \"print('고친 명령')\"");
  await asking(page).getByRole("button", { name: "고친 대로 실행" }).click();
  await expect(status(page, "끝남")).toBeVisible();
  await expect(page.getByRole("region", { name: "대화" })).toContainText("13:15");
  await unfold(page);
  await page
    .getByRole("button", { name: /투표 페이지 만들기/ })
    .first()
    .click();
  const work = page.getByRole("region", { name: "진행 상황" });
  await work.getByRole("radio", { name: "진행" }).click();
  await expect(work).toContainText("고쳐서 허락했습니다");
  await work.getByRole("button", { name: /명령 실행/ }).click();
  await expect(work.locator("pre").last()).toContainText("고친 명령");
});

test("멈추고 잇고, 취소했다가 잇고, 이어서 요청한다", async ({ page }) => {
  await start(page);
  await asking(page).getByRole("button", { name: "시작하기" }).click();
  await page.getByRole("button", { name: "멈추기" }).click();
  await expect(page.getByText("멈춰 있습니다.")).toBeVisible();
  await page.getByRole("button", { name: "이어서 하기" }).click();
  await expect(asking(page)).toContainText("투표 마감 시간은 언제로 할까요?");

  await page.getByRole("button", { name: "더 보기" }).click();
  await page.getByRole("menuitem", { name: "취소" }).click();
  await expect(page.getByText("취소한 작업입니다.")).toBeVisible();
  await expect(asking(page)).toBeHidden();
  await page.getByRole("button", { name: "이어서 하기" }).click();
  await finish(page, "question");

  await page.getByLabel("이어서 요청하기").fill("고마워. 너는 누구야?");
  await page.keyboard.press("Enter");
  await expect(page.getByRole("region", { name: "대화" })).toContainText("데모 모델입니다");
  await expect(status(page, "끝남")).toBeVisible();
});

test("지난 시점에서 갈라 낸다", async ({ page }) => {
  await start(page);
  await finish(page);
  const first = page.url();
  await page.getByRole("tab", { name: "시점" }).click();
  await page.getByRole("listitem").filter({ hasText: "보고 직전" }).getByRole("button", { name: "여기서 다시" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "새 작업으로 시작" }).click();
  await expect(page.getByText("갈라 낸 작업을 시작했습니다")).toBeVisible();
  await page.waitForURL((url) => url.href !== first);
  await expect(status(page, "끝남")).toBeVisible();
  await expect(page.getByRole("region", { name: "대화" })).toContainText("점심 메뉴 투표 페이지와 팀에 보낼 안내문을");
  await page.getByRole("link", { name: "원래 작업" }).click();
  await page.waitForURL(first);
});

test("이름을 바꾸고 지운다", async ({ page }) => {
  await start(page, "너는 누구야?");
  await expect(status(page, "끝남")).toBeVisible();
  await page.getByRole("button", { name: "더 보기" }).click();
  await page.getByRole("menuitem", { name: "이름 바꾸기" }).click();
  await page.getByLabel("작업 이름").fill("지울 작업");
  await page.keyboard.press("Enter");
  await expect(page.getByRole("heading", { name: "지울 작업" })).toBeVisible();
  const line = page.getByRole("link", { name: "지울 작업" });
  await expect(line).toBeVisible();

  await page.getByRole("button", { name: "더 보기" }).click();
  await page.getByRole("menuitem", { name: "지우기" }).click();
  await page.getByRole("alertdialog").getByRole("button", { name: "지우기" }).click();
  await page.waitForURL("/");
  await expect(line).toHaveCount(0);
});

test("파일을 붙여 맡긴다", async ({ page }) => {
  await page.goto("/");
  await page.locator("input[type=file]").setInputFiles([
    { name: "매출.csv", mimeType: "text/csv", buffer: Buffer.from("월,매출\n1,120\n2,135\n") },
    { name: "뺄 파일.txt", mimeType: "text/plain", buffer: Buffer.from("필요 없음") },
  ]);
  await page.getByRole("button", { name: "뺄 파일.txt 빼기" }).click();
  await page.getByLabel("맡길 일").fill("이 파일을 봐 줘");
  await page.getByRole("button", { name: "보내기" }).click();
  await page.waitForURL(/\/runs\/\w+$/);
  await page.getByRole("button", { name: "매출.csv" }).click();
  const work = page.getByRole("region", { name: "진행 상황" });
  await expect(work).toContainText("inputs/매출.csv");
  await expect(work.getByRole("row", { name: "2 2 135" }), "CSV는 표로 보인다").toBeVisible();
  await work.getByRole("radio", { name: "소스" }).click();
  await expect(work.locator("pre").last()).toContainText("2,135");
  await expect(work).not.toContainText("뺄 파일");
});

test("승인함에서 답한다", async ({ page }) => {
  await page.request.post("/api/runs", { data: { message: VOTE } });
  await page.goto("/approvals");
  await expect(asking(page)).toContainText("점심 메뉴 투표 페이지와 안내문");
  await asking(page).getByRole("button", { name: "다시 세워 달라고 하기" }).click();
  await page.getByPlaceholder("어떻게 바꾸면 좋을지 적어 주세요").fill("안내문은 필요 없어");
  await asking(page).getByRole("button", { name: "보내기" }).click();
  await expect(asking(page)).toContainText("안내문은 빼고 투표 페이지만 만듭니다.");
  await asking(page)
    .getByRole("button", { name: /투표 페이지 만들기/ })
    .click();
  await expect(asking(page)).toContainText("파일 하나로 열리는 투표 페이지를 만든다");
  await asking(page).getByRole("button", { name: "시작하기" }).click();
  await asking(page).getByLabel("답").fill("12:30");
  await asking(page).getByRole("button", { name: "답하기" }).click();
  await asking(page).getByRole("button", { name: "거절" }).click();
  await page.getByPlaceholder("왜 안 되는지").fill("명령은 쓰지 마");
  await asking(page).getByRole("button", { name: "보내기" }).click();
  await expect(page.getByText("기다리는 일이 없습니다")).toBeVisible();
  const toast = page.getByRole("listitem").filter({ hasText: "작업이 끝났습니다" });
  await toast.getByRole("button", { name: "보기" }).click();
  await page.waitForURL(/\/runs\/\w+$/);
  await expect(page.getByRole("region", { name: "대화" })).toContainText("점심 메뉴 투표 페이지를 만들었습니다");
});

test.describe("휴대폰", () => {
  test.use({ viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true });

  test("대화와 진행 상황을 오가며 답한다", async ({ page }) => {
    await start(page);
    await asking(page).getByRole("button", { name: "시작하기" }).click();
    await page.getByRole("radio", { name: "진행 상황" }).click();
    await expect(page.locator(".react-flow__node-step")).toHaveCount(3);
    await page.getByRole("radio", { name: "대화" }).click();
    await finish(page, "question");
    await page.getByRole("button", { name: "메뉴 열기" }).click();
    await page.getByRole("dialog", { name: "메뉴" }).getByRole("link", { name: "작업", exact: true }).click();
    await expect(page.getByRole("heading", { name: "작업", exact: true })).toBeVisible();
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
    expect(overflow).toBe(0);
  });
});
