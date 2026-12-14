import { expect, test } from "@playwright/test";

const router = `http://127.0.0.1:${process.env.E2E_ROUTER_PORT ?? 18767}`;
const picker = `${router}/#/?view=devices`;

test.beforeEach(async ({ request }) => {
  const response = await request.post(`${router}/api/active-device`, {
    data: { device_id: "hiwonder.armpi-ultra", confirm: true },
  });
  expect(response.ok()).toBeTruthy();
});

test("three device families retain five entries including the Thor leader and follower", async ({ page }) => {
  await page.goto(picker);
  const rows = page.locator(".device-row");
  await expect(rows.getByRole("heading")).toHaveText(["ArmPi Ultra", "AgileX PiPER X", "钛虎 AGX"]);
  await expect(rows.getByRole("img")).toHaveCount(3);
  await rows.getByRole("img").evaluateAll(images =>
    Promise.all(images.map(image => (image as HTMLImageElement).decode())));
  await expect(rows.locator(".device-variant:enabled")).toHaveCount(5);
  const piper = page.getByRole("region", { name: "AgileX PiPER X" });
  const variants = piper.locator(".device-variant");
  await expect(variants.locator("strong")).toHaveText(["单臂 + 夹爪", "双臂", "单臂 + 灵巧手"]);
  await expect(variants.nth(1)).toBeEnabled();
  await expect(variants.nth(1)).toContainText("Thor · ums-piper");
  await variants.first().focus();
  await page.keyboard.press("Tab");
  await expect(variants.nth(1)).toBeFocused();
  await page.keyboard.press("Tab");
  await expect(variants.last()).toBeFocused();

  const positions = await variants.evaluateAll(nodes =>
    nodes.map(node => node.getBoundingClientRect().x));
  expect(positions[0]).toBeLessThan(positions[1]);
  expect(positions[1]).toBeLessThan(positions[2]);

  await page.setViewportSize({ width: 360, height: 780 });
  await piper.getByRole("button", { name: "设备详情" }).click();
  await expect(piper.locator(".device-id")).toHaveCount(3);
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

const thor = router + "/#/devices/agilex.piper-x-thor";

test("Thor exposes five read-only device pages and opens only selected video streams", async ({ page }) => {
  const writes: string[] = [];
  const reads: string[] = [];
  const streams: string[] = [];
  await page.addInitScript(() => sessionStorage.setItem("studio.capture-target", "orin-ckw"));
  await page.route("**/api/active-device", route => {
    writes.push(route.request().url());
    return route.abort();
  });
  await page.route("**/_studio-lan/thor-arm-links", route => route.fulfill({ json: {
    observed_at: new Date().toISOString(),
    links: { can_leader1: { state: "UP", rx_packets: 42, tx_packets: 0, rx_errors: 0, tx_errors: 0 } },
  } }));
  await page.route("**/api/capture/**", route => {
    const url = new URL(route.request().url());
    if (route.request().method() !== "GET") {
      writes.push(url.pathname);
      return route.abort();
    }
    if (url.pathname.includes("/stream/")) {
      streams.push(url.pathname + url.search);
      return route.fulfill({ contentType: "image/svg+xml", body: '<svg xmlns="http://www.w3.org/2000/svg"/>' });
    }
    reads.push(url.pathname + url.search);
    return route.fulfill({ json: {
      ok: true, mode: "idle", connected: true, preview_enabled: true,
      cameras: ["top", "left_wrist"], dataset: "/private/batch", task: "hidden task",
    } });
  });
  await page.goto(picker);
  await page.getByRole("button", { name: /双臂.*ums-piper/ }).click();
  await expect(page).toHaveURL(thor);
  const nav = page.locator(".device-sidebar");
  await expect(nav.locator(".device-nav-label")).toHaveText([
    "设备总览", "双臂状态", "相机预览", "诊断", "设备档案",
  ]);
  await expect(page.getByText("设备已连接", { exact: true })).toBeVisible();
  await expect(page.locator("main")).not.toContainText(/hidden task|private|录制|回合|采集工作台/);
  await expect(page.getByText("切换并进入")).toHaveCount(0);
  await nav.getByRole("link", { name: "双臂状态" }).click();
  await expect(page.getByText("接口已启用")).toHaveCount(1);
  await expect(page.getByText("未发现接口")).toHaveCount(1);
  await expect(page.getByText("42", { exact: true })).toBeVisible();
  await nav.getByRole("link", { name: "相机预览" }).click();
  await expect(page.locator("main button")).toHaveCount(2);
  expect(streams).toEqual([]);
  await page.getByRole("button", { name: "打开预览" }).first().click();
  await expect.poll(() => streams.slice()).toEqual(["/api/capture/stream/top?target=thor"]);
  await page.getByRole("button", { name: "关闭预览" }).click();
  await expect(page.locator(".thor-camera img")).toHaveCount(0);
  await page.getByRole("button", { name: "打开预览" }).last().click();
  await expect.poll(() => streams.at(-1)).toBe("/api/capture/stream/left_wrist?target=thor");
  await nav.getByRole("link", { name: "诊断" }).click();
  await expect(page.getByRole("heading", { name: "控制环时序" })).toBeVisible();
  await nav.getByRole("link", { name: "设备档案" }).click();
  await expect(page.getByText("can_follower1")).toBeVisible();
  expect([...new Set(reads)]).toEqual(["/api/capture/status?target=thor"]);
  expect(writes).toEqual([]);
});

test("Thor on mobile keeps all functions visible and does not manufacture offline readings", async ({ page }) => {
  await page.route(router + "/", async route => {
    const response = await route.fetch();
    const body = (await response.text()).replace("<html ", "<html data-studio-shared-review ");
    await route.fulfill({ response, body });
  });
  await page.setViewportSize({ width: 390, height: 844 });
  await page.route("**/_studio-lan/thor-arm-links", route => route.fulfill({ status: 503 }));
  await page.route("**/api/capture/**", route => route.fulfill({ status: 502 }));
  await page.goto(thor);
  await expect(page.getByText("接口状态未知")).toHaveCount(2);
  await expect(page.getByText("不可达", { exact: true })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  const functions = page.locator(".qc-lan-sidebar > .qc-lan-device-links .device-nav-link");
  await expect(functions).toHaveCount(5);
  for (const link of await functions.all()) await expect(link).toBeInViewport({ ratio: 1 });
  await page.locator(".device-sidebar").getByRole("link", { name: "相机预览" }).click();
  await expect(page.getByRole("button", { name: "打开预览" })).toHaveCount(2);
  await expect(page.locator(".thor-camera")).toHaveText(["状态未知", "状态未知"]);
  await expect(page.locator("main button:enabled")).toHaveCount(0);
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
});
