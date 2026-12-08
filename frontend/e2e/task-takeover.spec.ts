import { expect, test } from "@playwright/test";

// Dedicated pose-scope mock backend:
//   E2E_POSE=1 npm run test:e2e
// The task planning controls remain read-only; the legacy motion transport
// was retired in T12-B and must stay visibly disabled.
test.describe("Task Takeover (mock pose scope)", () => {
  test("renders the task surface with the retired motion entries disabled", async ({
    page,
  }) => {
    await page.goto("/#/task");
    await expect(
      page.getByRole("heading", { name: "任务接管", level: 1 }),
    ).toBeVisible();
    await expect(page.getByText(/legacy 运动已退役/).first()).toBeVisible();
    await expect(
      page.getByRole("button", { name: "准备（移动到观察位）" }),
    ).toBeDisabled();
    await expect(page.getByRole("button", { name: "运行任务（需确认）" })).toBeDisabled();
    await expect(page.getByRole("button", { name: "停止请求（已退役）" })).toBeDisabled();
  });

  test("selects the measured lying block and shows its planning facts", async ({
    page,
  }) => {
    await page.goto("/#/task");
    await expect(
      page.getByRole("heading", { name: "任务接管", level: 1 }),
    ).toBeVisible();

    const forms = page.locator("section", {
      has: page.getByRole("heading", { name: "抓取形态" }),
    });
    await expect(forms).toBeVisible();
    await expect(forms.getByRole("button", { name: /39.4 mm 木块/ })).toHaveAttribute(
      "aria-pressed",
      "true",
    );

    await forms.getByRole("button", { name: /蓝块·平躺/ }).click();
    await expect(forms).toContainText("j4 -0.500 rad（实测）");
    await expect(forms).toContainText("闭合寄存器 482");
    await expect(forms).toContainText("闭合 -0.05");
    await expect(forms).toContainText("基准位窗口");
    await expect(forms).toContainText("(0.233, 0.001) ± 12 mm");

    await expect(
      page.getByRole("button", { name: "准备（移动到观察位）" }),
    ).toBeDisabled();
    await expect(page.getByRole("button", { name: "运行任务（需确认）" })).toBeDisabled();
  });
});
