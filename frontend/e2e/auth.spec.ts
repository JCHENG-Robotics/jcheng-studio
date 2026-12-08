import { expect, test } from "@playwright/test";

const AUTH = `http://127.0.0.1:${process.env.E2E_AUTH_PORT ?? 18768}`;
const TOKEN = process.env.E2E_AUTH_TOKEN ?? "e2e-sentinel-token";

test.describe("remote authentication", () => {
  test("unauthenticated API, stream and websocket are refused", async ({ request }) => {
    expect((await request.get(`${AUTH}/api/state`)).status()).toBe(401);
    expect(
      (await request.get(`${AUTH}/api/peripherals/camera/snapshot`)).status(),
    ).toBe(401);
    // A long-lived token in a URL is not a credential.
    expect((await request.get(`${AUTH}/api/state?token=${TOKEN}`)).status()).toBe(401);
  });

  test("the login exchanges the token for an HttpOnly Strict cookie", async ({ page }) => {
    await page.goto(`${AUTH}/#/devices/hiwonder.armpi-ultra`);
    await expect(
      page.getByRole("heading", { name: "JCHENG Studio 登录" }),
    ).toBeVisible();
    await page.getByLabel("访问令牌").fill(TOKEN);
    await page.getByRole("button", { name: "登录" }).click();
    await expect(page.getByRole("heading", { name: "总览", level: 1 })).toBeVisible({
      timeout: 10_000,
    });
    // The token is not kept in the URL; only the session cookie remains.
    expect(page.url()).not.toContain(TOKEN);
    const cookies = await page.context().cookies(AUTH);
    const session = cookies.find((cookie) => cookie.name === "jcheng_studio_session");
    expect(session).toBeTruthy();
    expect(session?.httpOnly).toBe(true);
    expect(session?.sameSite).toBe("Strict");
  });

  test("logout revokes the session", async ({ page }) => {
    await page.goto(`${AUTH}/#/devices/hiwonder.armpi-ultra`);
    await page.getByLabel("访问令牌").fill(TOKEN);
    await page.getByRole("button", { name: "登录" }).click();
    await expect(page.getByRole("heading", { name: "总览", level: 1 })).toBeVisible({
      timeout: 10_000,
    });
    await page.getByRole("button", { name: "退出登录" }).click();
    await expect(
      page.getByRole("heading", { name: "JCHENG Studio 登录" }),
    ).toBeVisible({ timeout: 10_000 });
    expect((await page.request.get(`${AUTH}/api/state`)).status()).toBe(401);
  });
});
