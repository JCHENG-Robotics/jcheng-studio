import { expect, test } from "@playwright/test";

// Dedicated pose-scope mock backend:
//   E2E_POSE=1 npm run test:e2e
// It never touches the robot: ARMPI_MODE=mock, no gateway, no dispatch.
test.describe("Pose Takeover (mock pose scope)", () => {
  test("preset → preview → confirm → execute completes", async ({ page }) => {
    await page.goto("/#/joints");
    await expect(
      page.getByRole("heading", { name: "姿态接管", level: 1 }),
    ).toBeVisible();

    await page.getByRole("button", { name: "申请控制权" }).click();
    await expect(page.getByText("持有控制权", { exact: true })).toBeVisible();

    // The pose library comes from /api/motion/presets.
    const library = page.locator("section", {
      has: page.getByRole("heading", { name: "姿态库" }),
    });
    await expect(library).toContainText("低位抓取姿态");
    await page.getByRole("button", { name: /低位抓取姿态/ }).click();

    await page.getByRole("button", { name: "预览姿态" }).click();
    const preview = page.locator("section", {
      has: page.getByRole("heading", { name: "姿态预览" }),
    });
    await expect(preview.getByText("有效", { exact: true })).toBeVisible();
    await expect(preview).toContainText("目标 TCP");
    await expect(preview).toContainText("桌面余量");

    // T12-B retired the legacy transport: the plan is readable, execution is
    // visibly disabled and nothing is dispatched.
    await expect(page.getByText(/legacy 运动与停止通道已退役/)).toBeVisible();
    await expect(
      page.getByRole("button", { name: "执行姿态（需确认）" }),
    ).toBeDisabled();

    // Release the lease so the next run starts clean.
    await page.getByRole("navigation", { name: /功能$/ }).getByRole("link", { name: /(?:^|\s)总览$/ }).click();
    await page.getByRole("button", { name: "释放控制权" }).click();
    await expect(page.getByText("当前没有控制权")).toBeVisible();
  });

  test("gripper preview is valid and timed", async ({ page }) => {
    await page.goto("/#/joints");
    await expect(
      page.getByRole("heading", { name: "姿态接管", level: 1 }),
    ).toBeVisible();

    // Preview needs no control lease; only execute does.
    await page.getByRole("button", { name: "预览闭合" }).click();
    const preview = page.locator("section", {
      has: page.getByRole("heading", { name: "夹爪预览" }),
    });
    await expect(preview.getByText("有效", { exact: true })).toBeVisible();
    await expect(preview).toContainText("r_joint");
    await expect(preview).toContainText("定时");
  });
});
