import { expect, test } from "@playwright/test";

const ROUTER = `http://127.0.0.1:${process.env.E2E_ROUTER_PORT ?? 18767}`;

test.describe("device context fencing", () => {
  test.beforeEach(async ({ request }) => {
    // Restore the default console so tests do not depend on execution order.
    await request.post(`${ROUTER}/api/active-device`, {
      data: { device_id: "hiwonder.armpi-ultra", confirm: true },
    });
  });

  test("a stale tab cannot write to a switched console", async ({ browser }) => {
    const tabA = await browser.newContext();
    const tabB = await browser.newContext();
    const pageA = await tabA.newPage();
    const pageB = await tabB.newPage();
    try {
      await pageA.goto(`${ROUTER}/#/devices/hiwonder.armpi-ultra`);
      await expect(pageA.getByRole("heading", { name: "总览", level: 1 })).toBeVisible();
      const before = await (await pageA.request.get(`${ROUTER}/api/consoles`)).json();

      await pageB.goto(`${ROUTER}/#/devices/hiwonder.armpi-ultra`);
      await expect(pageB.getByRole("heading", { name: "总览", level: 1 })).toBeVisible();
      const switched = await pageB.request.post(`${ROUTER}/api/active-device`, {
        data: { device_id: "agilex.piper-x", confirm: true },
      });
      expect(switched.ok()).toBeTruthy();

      // A write from the tab that still carries the old context is refused
      // before it reaches any console.
      const stale = await pageA.request.post(`${ROUTER}/api/control/acquire`, {
        data: { session_id: "stale-tab" },
        headers: {
          "X-Studio-Device": before.active_device_id,
          "X-Studio-Context": before.context,
        },
      });
      expect(stale.status()).toBe(409);
      expect((await stale.json()).error.code).toBe("DEVICE_CONTEXT_CHANGED");

      const after = await (await pageB.request.get(`${ROUTER}/api/consoles`)).json();
      expect(after.active_device_id).toBe("agilex.piper-x");
    } finally {
      await tabA.close();
      await tabB.close();
    }
  });

  test("the stale UI reports the context change instead of silently retargeting", async ({
    page,
  }) => {
    await page.route("**/api/control/acquire", async (route) => {
      await route.fulfill({
        status: 409,
        contentType: "application/json",
        body: JSON.stringify({
          error: {
            code: "DEVICE_CONTEXT_CHANGED",
            message: "the device console changed; the stale request was not forwarded",
            details: { active_device_id: "agilex.piper-x" },
          },
        }),
      });
    });
    await page.goto(`${ROUTER}/#/devices/hiwonder.armpi-ultra`);
    await expect(page.getByRole("heading", { name: "总览", level: 1 })).toBeVisible();
    await page.getByRole("button", { name: "申请控制权" }).click();
    await expect(
      page.getByText(/DEVICE_CONTEXT_CHANGED|上下文已变化/).first(),
    ).toBeVisible({
      timeout: 10_000,
    });
  });
});
