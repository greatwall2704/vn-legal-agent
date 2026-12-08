import { expect, test, type Page } from "@playwright/test";

// End-to-end tests for Lookup mode (Tra cứu). Every test runs on the fake provider pair (api-e2e) and never calls Gemini.
// Each test deletes the history items it creates through the UI, so the real history (shared DB) is not mixed with test data.

const HET_LUOT_URL = process.env.E2E_HET_LUOT_URL ?? "http://ui-e2e-het-luot:3000";

/** Open the page and wait for the history list to finish loading, so counting items is not out of date. */
async function moTrang(page: Page, url: string): Promise<void> {
  await Promise.all([
    page.waitForResponse((r) => r.url().endsWith("/api/history") && r.ok()),
    page.goto(url),
  ]);
}

/** History item with exactly this question. */
function mucCoCauHoi(page: Page, cauHoi: string) {
  return page.getByTestId("lich-su-muc").filter({ hasText: cauHoi });
}

/** Delete the history item with this question through the UI (delete button, then confirm). Skip if there is no item. */
async function xoaMuc(page: Page, cauHoi: string): Promise<void> {
  const muc = mucCoCauHoi(page, cauHoi);
  if ((await muc.count()) === 0) return;
  // The delete button sits next to the open-item button on the same row
  await muc.locator("xpath=..").getByTestId("xoa-muc").click();
  await page.getByTestId("xac-nhan-xoa").click();
  await expect(mucCoCauHoi(page, cauHoi)).toHaveCount(0);
}

/** Clean up after a test: reopen the page and delete the test's item, in case the test stopped midway. */
async function donDep(page: Page, cauHoi: string, url = "/"): Promise<void> {
  if (cauHoi === "") return;
  await moTrang(page, url);
  await xoaMuc(page, cauHoi);
}

/** Send the question using the input box. */
async function hoiBangONhap(page: Page, cauHoi: string): Promise<void> {
  await page.getByTestId("o-nhap").fill(cauHoi);
  await page.getByTestId("nut-gui").click();
}

test("sample question → answer with citations, details, history; item survives F5", async ({ page }) => {
  // Every response must be read before the checks run, so collect the promises and await them at the end
  const bodies: Promise<string>[] = [];
  page.on("response", (r) => bodies.push(r.text().catch(() => "")));

  let cauHoi = "";
  try {
    await moTrang(page, "/");
    await expect(page.getByTestId("mo-ta-du-lieu")).not.toHaveText(/Đang tải/);
    const mau = page.getByTestId("cau-hoi-mau").first();
    await expect(mau).toBeVisible();
    cauHoi = (await mau.innerText()).trim();
    await donDep(page, cauHoi); // in case a previous run left an item with the same question
    await moTrang(page, "/");

    await mau.click();
    // Item 3: the first step is shown within 2 seconds (the bat_dau or xong event has arrived)
    await expect(page.getByTestId("buoc-hieu_cau_hoi")).toHaveAttribute("data-status", /bat_dau|xong/, {
      timeout: 2_000,
    });
    await expect(page.getByTestId("buoc-soan")).toHaveAttribute("data-status", /xong|loi/, { timeout: 150_000 });
    // Fake provider: facts step returns KHONG_CO (xong), issues step has no supplementary query (bo_qua)
    await expect(page.getByTestId("buoc-trich_du_kien")).toHaveAttribute("data-status", "xong");
    await expect(page.getByTestId("buoc-xac_dinh_van_de")).toHaveAttribute("data-status", "xong");
    await expect(page.getByTestId("buoc-tim_bo_sung")).toHaveAttribute("data-status", "bo_qua");

    await expect(page.getByTestId("trich-dan").first()).toBeVisible();
    await expect(page.getByTestId("luu-y-luat-su")).toContainText("không thay thế tư vấn luật sư");
    // Item 6c: the chat panel never shows raw codes N… or "[N"
    const traLoi = await page.getByTestId("tra-loi").innerText();
    expect(traLoi).not.toMatch(/\[N\d|(?<![\p{L}\d])N\d+[a-zđ]?(?![\p{L}\d])/u);

    await expect(page.getByTestId("chi-tiet-viet-lai")).not.toBeEmpty();
    expect(await page.getByTestId("chi-tiet-dieu").count()).toBeGreaterThan(0);
    await expect(page.getByTestId("chi-tiet-model")).not.toBeEmpty();
    await expect(page.getByTestId("chi-tiet-kiem-tra")).toContainText(/\d+\/\d+/);

    // Click a citation: the verbatim text comes from the DB, and the vbpl link
    await page.getByTestId("trich-dan").first().click();
    await expect(page.getByTestId("nguyen-van-dieu")).not.toBeEmpty();
    await expect(page.getByTestId("link-vbpl")).toHaveAttribute("href", /^https:\/\/vbpl\.vn\//);

    // The URL changes to /hoi-thoai/<uuid>, and after F5 the item and the answer are still there
    await expect(page).toHaveURL(/\/hoi-thoai\/[0-9a-f-]{36}$/);
    await expect(mucCoCauHoi(page, cauHoi)).toBeVisible();
    await moTrang(page, page.url());
    await expect(mucCoCauHoi(page, cauHoi)).toBeVisible();
    await expect(page.getByTestId("tra-loi")).not.toBeEmpty();

    // Item 12: no Gemini key in any response or in the HTML
    for (const b of await Promise.all(bodies)) expect(b).not.toMatch(/AIza[0-9A-Za-z_-]{35}/);
    expect(await page.content()).not.toMatch(/AIza[0-9A-Za-z_-]{35}/);

    await xoaMuc(page, cauHoi);
  } finally {
    await donDep(page, cauHoi);
  }
});

test("model breaks mid-stream: next model rewrites from scratch, partial text disappears", async ({ page }) => {
  // Fake provider: on the first call, a question containing GIAN_DOAN emits "Phần trả lời dở dang" and then cuts off
  const cauHoi = "Nam bao nhiêu tuổi thì được kết hôn? GIAN_DOAN";
  try {
    await moTrang(page, "/");
    await hoiBangONhap(page, cauHoi);
    await expect(page.getByTestId("buoc-soan")).toHaveAttribute("data-status", "xong", { timeout: 150_000 });

    await expect(page.getByTestId("thong-bao-viet-lai")).toBeVisible();
    const traLoi = page.getByTestId("tra-loi");
    await expect(traLoi).not.toContainText("dở dang");
    await expect(traLoi).toContainText("câu trả lời thử nghiệm");
    await expect(traLoi.getByTestId("trich-dan").first()).toBeVisible();
    await expect(page.getByTestId("thong-bao-loi")).toHaveCount(0);

    // Review from history (F5): only the rewritten version remains, and it is still flagged as rewritten
    await page.reload();
    await expect(page.getByTestId("tra-loi")).toContainText("câu trả lời thử nghiệm");
    await expect(page.getByTestId("tra-loi")).not.toContainText("dở dang");
    await expect(page.getByTestId("thong-bao-viet-lai")).toBeVisible();

    await xoaMuc(page, cauHoi);
  } finally {
    await donDep(page, cauHoi);
  }
});

test("fabricated citations never reach the screen", async ({ page }) => {
  const cauHoi = "Ly hôn thì ai được nuôi con dưới 36 tháng tuổi? TRICH_DAN_BIA";
  try {
    await moTrang(page, "/");
    await hoiBangONhap(page, cauHoi);
    await expect(page.getByTestId("buoc-soan")).toHaveAttribute("data-status", /xong|loi/, { timeout: 150_000 });

    // The answer contains no raw codes or fabricated Article numbers (N99, 999)
    const traLoi = await page.getByTestId("tra-loi").innerText();
    expect(traLoi).not.toContain("N99");
    expect(traLoi).not.toContain("999");

    // The warning is shown, and the details column lists the rejected citations
    await expect(page.getByTestId("canh-bao-trich-dan")).toBeVisible();
    await expect(page.getByTestId("chi-tiet-bi-loai").locator("li").first()).toBeVisible();

    await xoaMuc(page, cauHoi);
  } finally {
    await donDep(page, cauHoi);
  }
});

test("conversation: follow-up in the same conversation, select turn, new conversation, delete", async ({ page }) => {
  const cauHoi1 = "Nam bao nhiêu tuổi thì được kết hôn? E2E_HOI_THOAI";
  const cauHoi2 = "Nữ bao nhiêu tuổi thì được kết hôn? E2E_HOI_THOAI";
  const cauHoi3 = "Ly hôn thì con dưới 36 tháng ở với ai? E2E_HOI_THOAI_2";
  let urlCuoc1 = "";
  try {
    // Clean up items left over from the previous run (if any)
    await donDep(page, cauHoi1);
    await donDep(page, cauHoi3);

    // Conversation 1: ask the first question, then ask a follow-up in the same conversation using the input box
    await moTrang(page, "/");
    await hoiBangONhap(page, cauHoi1);
    await expect(page.getByTestId("buoc-soan").last()).toHaveAttribute("data-status", /xong|loi/, { timeout: 150_000 });

    await hoiBangONhap(page, cauHoi2);
    await expect(page.getByTestId("luot").nth(1).getByTestId("buoc-soan")).toHaveAttribute("data-status", /xong|loi/, {
      timeout: 150_000,
    });

    // Both turns are in one history item, and the URL is /hoi-thoai/<uuid>
    await expect(mucCoCauHoi(page, cauHoi1)).toHaveCount(1);
    await expect(page.getByTestId("luot")).toHaveCount(2);
    await expect(page).toHaveURL(/\/hoi-thoai\/[0-9a-f-]{36}$/);
    urlCuoc1 = page.url();

    // By default the technical details show turn 2. Each step below changes the selected turn, so every step is a real check.
    await expect(page.getByTestId("chi-tiet-luot")).toContainText("Lượt 2");
    // (1) Click turn 1 (from turn 2) selects turn 1
    await page.getByTestId("luot").first().getByTestId("cau-hoi-hien-thi").click();
    await expect(page.getByTestId("chi-tiet-luot")).toContainText("Lượt 1");
    // (2) Click turn 2 (from turn 1) selects turn 2
    await page.getByTestId("luot").nth(1).getByTestId("cau-hoi-hien-thi").click();
    await expect(page.getByTestId("chi-tiet-luot")).toContainText("Lượt 2");
    // (3) Click a citation in turn 1 (from turn 2) selects turn 1
    await page.getByTestId("luot").first().getByTestId("trich-dan").first().click();
    await expect(page.getByTestId("chi-tiet-luot")).toContainText("Lượt 1");

    // After F5 there are still two turns
    await moTrang(page, urlCuoc1);
    await expect(page.getByTestId("luot")).toHaveCount(2);

    // Conversation 2: clicking "new conversation" gives an empty screen, and asking one question creates its own item
    await page.getByTestId("cau-hoi-moi").click();
    await expect(page).toHaveURL((url) => url.pathname === "/");
    await expect(page.getByTestId("luot")).toHaveCount(0);

    await hoiBangONhap(page, cauHoi3);
    await expect(page.getByTestId("buoc-soan").last()).toHaveAttribute("data-status", /xong|loi/, { timeout: 150_000 });
    await expect(mucCoCauHoi(page, cauHoi3)).toHaveCount(1);
    await expect(mucCoCauHoi(page, cauHoi1)).toHaveCount(1);

    // Delete both conversations through the UI
    await xoaMuc(page, cauHoi3);
    await xoaMuc(page, cauHoi1);

    // Deleted conversation: opening the old path again shows "not found"
    await page.goto(urlCuoc1);
    await expect(page.getByText("Không tìm thấy cuộc hội thoại.")).toBeVisible();
  } finally {
    await donDep(page, cauHoi1);
    await donDep(page, cauHoi2); // in case a bug created a separate item for turn 2
    await donDep(page, cauHoi3);
  }
});

test("whole model chain out of quota: notice with reset time, Điều still shown, history records het_luot", async ({ page }) => {
  const cauHoi = "Điều kiện để kết hôn là gì?";
  try {
    await moTrang(page, HET_LUOT_URL + "/");
    await hoiBangONhap(page, cauHoi);
    await expect(page.getByTestId("thong-bao-loi")).toContainText("Đã hết lượt hỏi trong ngày", { timeout: 150_000 });
    await expect(page.getByTestId("thong-bao-loi")).toContainText(/\d{2}:\d{2} ngày \d{2}\/\d{2}\/\d{4}/);
    expect(await page.getByTestId("chi-tiet-dieu").count()).toBeGreaterThan(0);
    await expect(mucCoCauHoi(page, cauHoi)).toHaveAttribute("data-trang-thai", "het_luot");

    await xoaMuc(page, cauHoi);
  } finally {
    await donDep(page, cauHoi, HET_LUOT_URL + "/");
  }
});

test("no legal basis: not found, shows score and threshold, compose step skipped", async ({ page }) => {
  const cauHoi = "Ô tô vượt đèn đỏ bị phạt bao nhiêu tiền?";
  try {
    await moTrang(page, "/");
    await hoiBangONhap(page, cauHoi);
    await expect(page.getByTestId("buoc-soan")).toHaveAttribute("data-status", "bo_qua", { timeout: 150_000 });
    await expect(page.getByTestId("buoc-trich_du_kien")).toHaveAttribute("data-status", "bo_qua");
    await expect(page.getByTestId("tra-loi")).toContainText("Không tìm thấy quy định phù hợp");
    await expect(page.getByTestId("chi-tiet-nguong")).toContainText(/Điểm cao nhất (—|-?\d+\.\d{2}) \/ ngưỡng/);
    await expect(mucCoCauHoi(page, cauHoi)).toHaveAttribute("data-trang-thai", "khong_can_cu");

    await xoaMuc(page, cauHoi);
  } finally {
    await donDep(page, cauHoi);
  }
});
