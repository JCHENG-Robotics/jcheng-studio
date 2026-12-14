import { expect, test } from "@playwright/test";

const router = `http://127.0.0.1:${process.env.E2E_ROUTER_PORT ?? 18767}`;
const picker = `${router}/#/?view=devices`;

test.beforeEach(async ({ request }) => {
  const response = await request.post(`${router}/api/active-device`, {
    data: { device_id: "hiwonder.armpi-ultra", confirm: true },
  });
  expect(response.ok()).toBeTruthy();
});

test("three device families retain four entries and a disabled PiPER dual arm", async ({ page }) => {
  await page.goto(picker);
  const rows = page.locator(".device-row");
  await expect(rows.getByRole("heading")).toHaveText(["ArmPi Ultra", "AgileX PiPER X", "钛虎 AGX"]);
  await expect(rows.getByRole("img")).toHaveCount(3);
  await rows.getByRole("img").evaluateAll(images =>
    Promise.all(images.map(image => (image as HTMLImageElement).decode())));
  await expect(rows.locator(".device-variant:enabled")).toHaveCount(4);
  const piper = page.getByRole("region", { name: "AgileX PiPER X" });
  const variants = piper.locator(".device-variant");
  await expect(variants.locator("strong")).toHaveText(["单臂 + 夹爪", "双臂", "单臂 + 灵巧手"]);
  await expect(variants.nth(1)).toBeDisabled();
  await expect(variants.nth(1)).toContainText("暂未开放");
  await variants.first().focus();
  await page.keyboard.press("Tab");
  await expect(variants.last()).toBeFocused();

  const positions = await variants.evaluateAll(nodes =>
    nodes.map(node => node.getBoundingClientRect().x));
  expect(positions[0]).toBeLessThan(positions[1]);
  expect(positions[1]).toBeLessThan(positions[2]);

  await page.setViewportSize({ width: 360, height: 780 });
  await piper.getByRole("button", { name: "设备详情" }).click();
  await expect(piper.locator(".device-id")).toHaveCount(2);
  await expect(piper.locator(".device-id").last()).toContainText("agilex.piper-x-dexhand021s");
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(360);
  await piper.getByRole("button", { name: "收起详情" }).click();
  await expect(piper.locator(".device-details-panel")).toBeHidden();
});

test("the active console and the local hand workstation open without activation", async ({ page }) => {
  let writes = 0;
  page.on("request", request => {
    if (request.url().endsWith("/api/active-device")) writes++;
  });
  await page.goto(picker);
  await page.getByRole("button", { name: /单臂 \+ 底盘/ }).press("Enter");
  await expect(page).toHaveURL(`${router}/#/devices/hiwonder.armpi-ultra`);
  await page.goto(picker);
  const hand = page.getByRole("button", { name: /单臂 \+ 灵巧手/ });
  await expect(hand).toContainText("进入工作站");
  await hand.press("Space");
  await expect(page).toHaveURL(`${router}/#/devices/agilex.piper-x-dexhand021s`);
  expect(writes).toBe(0);
});

test("switching is confirmed per variant and cancellation leaves the picker in place", async ({ page }) => {
  await page.goto(picker);
  const arm = page.getByRole("button", { name: /单臂 \+ 夹爪/ });
  page.once("dialog", dialog => dialog.dismiss());
  await arm.click();
  await expect(page).toHaveURL(picker);
  await expect(page.locator('.device-variant[aria-current]')).toContainText("单臂 + 底盘");
  page.once("dialog", dialog => dialog.accept());
  await arm.click();
  await expect(page).toHaveURL(`${router}/#/devices/agilex.piper-x`);
  await page.goto(picker);
  await expect(arm).toHaveAttribute("aria-current", "true");
  page.once("dialog", dialog => dialog.accept());
  await page.getByRole("button", { name: /双臂 \+ 底盘/ }).click();
  await expect(page).toHaveURL(`${router}/#/devices/rokae.ar5`);
});

test("a partial catalog never creates extra live targets or loses new devices", async ({ page }) => {
  await page.route("**/api/devices", async route => {
    const response = await route.fetch();
    const data = await response.json();
    const hand = data.devices.find((device: { id: string }) => device.id === "agilex.piper-x-dexhand021s");
    data.devices = [hand, { ...hand, id: "lab.other", display_name: "Other robot" }];
    await route.fulfill({ response, json: data });
  });
  await page.goto("/");
  await expect(page.locator(".device-row h2")).toHaveText(["AgileX PiPER X", "Other robot"]);
  await expect(page.locator(".device-variant:enabled")).toHaveCount(2);
  await expect(page.getByRole("button", { name: /单臂 \+ 夹爪/ })).toHaveCount(0);
  await expect(page.getByRole("button", { name: /暂未开放/ })).toBeDisabled();
});
