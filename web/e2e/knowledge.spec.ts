import type { Page } from "@playwright/test";
import { expect, start, status, test } from "./app";

const DEPLOY = `# 배포 순서

주문 서비스를 운영 서버에 올리는 순서를 적는다.

## 배포 준비

배포하기 하루 전까지 변경 내역을 운영 채널에 알린다.

## 배포하기

카나리 서버 1대에 먼저 올리고 10분 동안 지켜본다. 오류가 없으면 나머지 서버에 차례로 올린다.

## 되돌리기

배포한 뒤 30분 안에 오류가 늘면 바로 앞 버전으로 되돌린다. 되돌리는 데는 3분이 걸린다.

## 알림

배포가 끝나면 운영 채널에 버전과 담당자를 남긴다.

## 권한

운영 서버에 올릴 권한은 당직자와 팀장에게 있다.
`;
const file = (name: string, text: string) => ({ name, mimeType: "text/markdown", buffer: Buffer.from(text) });

/** 앞의 시험이 남긴 문서와 글을 치우고 문서를 새로 넣는다. */
async function fill(page: Page, ...files: { name: string; text: string }[]) {
  for (const { id } of (await (await page.request.get("/api/wiki")).json()).pages)
    await page.request.delete(`/api/wiki/pages/${id}`);
  for (const { id } of await (await page.request.get("/api/documents")).json()) await page.request.delete(`/api/documents/${id}`);
  for (const { name, text } of files) await page.request.post("/api/documents", { data: { title: name, text } });
}

test("문서를 넣고, 찾아보고, 지운다", async ({ page }) => {
  await page.goto("/knowledge?tab=nothing"); // 주소의 탭 이름이 틀려도 알아서 고른다
  await expect(page.getByRole("radio", { name: "문서" })).toBeChecked();
  await expect(page.getByText("등록한 문서가 없습니다")).toBeVisible();
  await page.getByRole("button", { name: "직접 적기" }).click();
  const writer = page.getByRole("dialog", { name: "문서 적기" });
  await writer.getByLabel("제목", { exact: true }).fill("휴가 규정");
  await page.keyboard.press("Escape");
  await expect(writer, "적던 것이 있으면 실수로 닫히지 않는다").toBeVisible();
  await writer.getByLabel("내용").fill("# 연차\n\n연차는 사흘 전에 신청한다.\n\n# 반차\n\n반차는 하루 전까지 신청한다.");
  await writer.getByRole("button", { name: "등록" }).click();
  const line = page.getByRole("listitem").filter({ hasText: "휴가 규정" });
  await expect(line).toContainText("2조각");

  const deploy = file("배포 순서.md", "# 배포\n\n금요일에는 배포하지 않는다.");
  await page.getByLabel("올릴 파일").setInputFiles(deploy);
  await expect(page.getByRole("listitem").filter({ hasText: "배포 순서.md" })).toContainText("1조각");
  await page.getByLabel("올릴 파일").setInputFiles(deploy);
  await expect(page.getByText("이미 있는 문서입니다: 배포 순서.md")).toBeVisible();

  await line.getByRole("button", { name: "휴가 규정", exact: true }).click();
  await expect(page.getByRole("dialog", { name: "휴가 규정" })).toContainText("반차는 하루 전까지 신청한다.");
  await page.keyboard.press("Escape");

  await page.getByLabel("문서에서 찾기").fill("금요일에 배포해도 돼?");
  await page.keyboard.press("Enter");
  await page.getByRole("listitem").getByText("금요일에는 배포하지 않는다.").click();
  await expect(page.locator("[aria-current=true]")).toContainText("금요일에는 배포하지 않는다.");
  await page.keyboard.press("Escape");
  await page.getByLabel("문서에서 찾기").fill("");

  await page.getByLabel("올릴 파일").setInputFiles(file("배포 순서.md", "# 배포\n\n금요일 오후에는 배포하지 않는다."));
  await page.getByRole("button", { name: "옛것 지우기" }).click();
  await page.getByRole("alertdialog").getByRole("button", { name: "지우기" }).click();
  await expect(page.getByRole("listitem").filter({ hasText: "배포 순서.md" })).toHaveCount(1);
  await line.getByRole("button", { name: "휴가 규정 다루기" }).click();
  await page.getByRole("menuitem", { name: "지우기" }).click();
  await page.getByRole("alertdialog").getByRole("button", { name: "지우기" }).click();
  await expect(line).toHaveCount(0);

  await page.getByRole("radio", { name: "기억" }).click();
  await expect(page.getByText("기억해 둔 것이 없습니다")).toBeVisible();
});

test("위키로 정리하고, 근거를 열고, 고치고, 되돌린다", async ({ page }) => {
  await fill(page, { name: "배포 순서.md", text: DEPLOY });
  await page.goto("/knowledge?tab=wiki");
  await page.getByRole("button", { name: "위키로 정리하기" }).click();
  await expect(page.getByText("위키 정리가 끝났습니다")).toBeVisible();
  await expect(page.getByText("새로 쓴 글 4개")).toBeVisible();
  await page.getByRole("link", { name: /^배포 순서 요약/ }).click();
  await expect(page.getByRole("heading", { name: "배포 순서 요약", level: 1 })).toBeVisible();
  await page.getByRole("article").getByRole("link", { name: "배포하기" }).click();
  await expect(page.getByRole("heading", { name: "배포하기", level: 1 })).toBeVisible();

  await page.getByRole("button", { name: /^근거 1: 배포 순서.md › 배포하기/ }).click();
  await page.getByRole("button", { name: "문서에서 보기" }).click();
  await expect(page.getByRole("dialog", { name: "배포 순서.md" }).locator("[aria-current=true]")).toContainText(
    "카나리 서버 1대",
  );
  await page.goBack();
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await expect(page.getByRole("heading", { name: "배포하기", level: 1 })).toBeVisible();

  await page.getByRole("button", { name: "고치기" }).click();
  const editor = page.getByRole("dialog", { name: "글 고치기" });
  await editor.getByLabel("제목", { exact: true }).fill("배포하는 법");
  await editor
    .getByLabel("본문")
    .fill("금요일에는 배포하지 않는다.\n\n카나리 서버 1대에 먼저 올린다. [1]\n\n[[배포 준비]]를 먼저 읽는다.");
  await editor.getByRole("button", { name: "저장" }).click();
  await expect(editor).toBeHidden();
  await expect(page.getByRole("heading", { name: "배포하는 법", level: 1 })).toBeVisible();
  await expect(page.getByText("다른 이름: 배포하기")).toBeVisible();
  await expect(page.getByRole("navigation", { name: "이어진 글" })).toContainText("배포 준비");
  await page.goto(`/knowledge?page=${encodeURIComponent("배포하기")}`);
  await expect(page.getByRole("heading", { name: "배포하는 법", level: 1 }), "옛 제목으로도 열린다").toBeVisible();

  await page.getByRole("button", { name: "지난 판" }).click();
  const past = page.getByRole("dialog", { name: "지난 판" });
  await expect(past.locator("ins").filter({ hasText: "금요일에는" })).toBeVisible();
  await past.getByRole("button", { name: /^1판/ }).click();
  await past.getByRole("button", { name: "1판으로 되돌리기" }).click();
  await expect(page.getByText("1판으로 되돌렸습니다")).toBeVisible();
  await expect(page.getByRole("heading", { name: "배포하기", level: 1 })).toBeVisible();
  await expect(page.getByText("금요일에는 배포하지 않는다.")).toHaveCount(0);
});

test("사람이 고친 글에는 제안만 남기고, 받아들이면 새 판이 된다", async ({ page }) => {
  const pages = (await (await page.request.get("/api/wiki")).json()).pages as { id: string; title: string }[];
  expect(
    pages.map((p) => p.title),
    "앞의 시험에서 되돌린 글도 사람이 고친 글이다",
  ).toContain("배포하기");
  const more = DEPLOY.replace("10분 동안", "20분 동안");
  await page.request.post("/api/documents", { data: { title: "새 배포 순서.md", text: more } });
  await page.goto("/knowledge");
  await expect(page.getByText("위키에 없는 문서 1개")).toBeVisible();
  await page.getByRole("button", { name: "위키에 반영" }).click();
  await expect(page.getByText("위키 정리가 끝났습니다")).toBeVisible();
  await page.getByRole("link", { name: /모델이 새 내용을 제안했습니다/ }).click();
  const offer = page.getByRole("region", { name: "제안" });
  await expect(offer.locator("ins")).toContainText(["20분 동안"]);
  await offer.getByRole("button", { name: "받아들이기" }).click();
  await expect(offer).toHaveCount(0);
  await expect(page.getByRole("article")).toContainText("20분 동안");
});

test("묻고, 이어서 묻고, 좋은 답은 위키에 남긴다", async ({ page }) => {
  await fill(page, { name: "배포 순서.md", text: DEPLOY });
  await page.goto("/knowledge");
  await page.getByLabel("지식에 묻기").fill("오류가 늘면 되돌리는 데 얼마나 걸려?");
  await page.keyboard.press("Enter");
  await page.waitForURL(/ask=/);
  await expect(page.getByRole("region", { name: "근거" })).toContainText("되돌리기");
  await page.getByRole("button", { name: /^근거 1: 배포 순서.md › 되돌리기/ }).click();
  await expect(page.getByText("되돌리는 데는 3분이 걸린다.").last()).toBeVisible();
  await page.keyboard.press("Escape");
  await page.getByRole("button", { name: "위키에 남기기" }).click();
  await expect(page.getByRole("link", { name: "위키에 남겼습니다. 보기" })).toBeVisible();

  await page.getByLabel("이어서 묻기").fill("그럼 권한은 누구한테 있어?");
  await page.keyboard.press("Enter");
  await expect(page.getByRole("region", { name: "근거" })).toHaveCount(2);
  await expect(page.getByRole("region", { name: "근거" }).last()).toContainText("권한");
  await page.getByRole("button", { name: "모델 호출 기록" }).click();
  await expect(page.getByRole("dialog", { name: "모델 호출 기록" })).toContainText("사서");
  await page.keyboard.press("Escape");
  await page.getByRole("link", { name: "위키에 남겼습니다. 보기" }).click();
  await expect(page.getByText("물음과 답")).toBeVisible();
  await expect(page.getByRole("article")).toContainText("3분이 걸린다");

  await page.goto("/runs");
  await expect(page.getByText("오류가 늘면"), "물음은 작업 목록에 섞이지 않는다").toHaveCount(0);
  await page.goto("/knowledge");
  await page.getByRole("button", { name: "지난 물음" }).click();
  await page.getByRole("menuitem", { name: /오류가 늘면/ }).click();
  await page.getByRole("button", { name: "지우기" }).click();
  await page.getByRole("alertdialog").getByRole("button", { name: "지우기" }).click();
  await expect(page).toHaveURL(/knowledge$/);
});

test("작업의 답을 지식에 넣고, 빠른 찾기에서 지식에 묻는다", async ({ page }) => {
  await start(page, "너는 누구야?");
  await expect(status(page, "끝남")).toBeVisible();
  await page.getByRole("button", { name: "지식에 넣기" }).click();
  await page.getByRole("button", { name: "보기", exact: true }).click();
  await expect(page.getByRole("dialog", { name: "너는 누구야?" })).toContainText("데모 모델");
  await page.keyboard.press("Escape");

  await page.keyboard.press("Control+k");
  await page.getByRole("combobox", { name: "작업, 위키 글, 화면 찾기" }).fill("데모 모델은 무엇을 해?");
  await page.getByRole("option", { name: /^지식에 묻기/ }).click();
  await page.waitForURL(/ask=/);
  await expect(page.getByRole("region", { name: "근거" })).toContainText("너는 누구야?");
});
