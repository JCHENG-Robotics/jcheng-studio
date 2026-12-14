import { expect, test, type Page } from "@playwright/test";

const router = `http://127.0.0.1:${process.env.E2E_ROUTER_PORT ?? 18767}`;
const orin = "agilex.piper-x";
const thor = "agilex.piper-x-thor";
const model = {
  id: "a".repeat(24), name: "ckpt_pi05_1127-merged_ema_rtc_10000/pretrained_model_ema",
  bytes: 9354045104, dimensions: 7, steps: 50, views: ["base", "wrist"], reason: "", dtype: "bfloat16",
};
const incompatible = { ...model, id: "b".repeat(24), name: "dual", dimensions: 14, reason: "14 维权重不匹配" };

async function mockStations(page: Page) {
  const state = {
    busy: "", configured: false, warning: false, error: false, mismatch: false,
    loaded: new Set<string>(), posts: [] as { action: string; confirmation?: string }[],
  };
  await page.route("**/_studio-lan/vla/**", async route => {
    const request = route.request();
    const host = request.url().split("/").pop()!;
    expect(["orin", "thor"]).toContain(host);
    const device = host === "orin" ? orin : thor;
    if (request.method() === "GET") {
      return route.fulfill({ json: {
        host, device_id: state.mismatch ? "wrong" : device, busy: state.busy, capture_idle: true,
        gateway_configured: state.configured, models: [incompatible, model],
        loaded: state.loaded.has(host) ? { id: model.id, elapsed_ms: 23000, gpu_warning: state.warning } : null,
      } });
    }
    const body = request.postDataJSON();
    state.posts.push(body);
    expect(request.headers()["x-studio-vla"]).toBe(device);
    expect(body.model_id).toBe(model.id);
    if (state.error) return route.fulfill({ status: 409, json: { detail: "模型加载失败" } });
    if (body.action === "load") state.loaded.add(host);
    if (body.action === "unload") state.loaded.delete(host);
    if (body.action === "preflight") return route.fulfill({ json: { ok: true, confirmation: "n".repeat(32) } });
    if (body.action === "execute") return route.fulfill({ json: { ok: true, request_id: "mock-only" } });
    if (body.action === "infer") {
      expect(body.task).toBe("整理桌面");
      return route.fulfill({ json: { ok: true, output: {
        shape: [1, 50, 7], min: -1, max: 1, elapsed_ms: 1895,
        first: [-0.12345, -0.23456, 0.12345, 0.23456, 0.34567, 0.45678, -0.54321],
      } } });
    }
    return route.fulfill({ json: { ok: true } });
  });
  return state;
}

test("Orin loads and unloads only with confirmation and never sends a trial to the gateway", async ({ page }) => {
  const state = await mockStations(page);
  const button = (name: string) => page.getByRole("button", { name, exact: true });
  await page.goto(router + "/#/devices/" + orin + "/vla");
  await expect(page.locator(".device-sidebar")).toContainText("VLA 推理");
  await expect(page.locator(".vla-model select")).toHaveValue(model.id);
  await expect(page.locator(".vla-model option").first()).toBeDisabled();
  page.once("dialog", d => d.dismiss());
  await button("加载权重").click();
  expect(state.posts).toHaveLength(0);
  state.error = true;
  page.once("dialog", d => d.accept());
  await button("加载权重").click();
  await expect(page.getByText("模型加载失败")).toBeVisible();
  await expect(button("试推理")).toBeDisabled();
  state.error = false;
  page.once("dialog", d => d.accept());
  await button("加载权重").click();
  await expect(button("卸载模型")).toBeEnabled();
  await expect(button("试推理")).toBeDisabled();
  await page.getByLabel("任务指令").fill("整理桌面");
  await button("试推理").click();
  await expect(page.locator(".vla-output")).toContainText("1 × 50 × 7");
  await expect(button("检查实机条件")).toBeDisabled();
  await expect(button("确认实机执行")).toBeDisabled();
  await page.setViewportSize({ width: 390, height: 844 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  page.once("dialog", d => d.accept());
  await button("卸载模型").click();
  await expect(page.getByText("模型已卸载。")).toBeVisible();
  await expect(page.locator(".vla-output")).toHaveCount(0);
  expect(state.posts.map(p => p.action)).toEqual(["load", "load", "infer", "unload"]);
});

test("Thor is isolated from the loaded Orin model and refuses a busy host or mismatched reply", async ({ page }) => {
  const state = await mockStations(page);
  state.loaded.add("orin");
  state.warning = state.configured = true;
  await page.goto(router + "/#/devices/" + orin + "/vla");
  await expect(page.locator(".vla")).toContainText("GPU 兼容性警告");
  await page.getByLabel("任务指令").fill("整理桌面");
  await expect(page.getByRole("button", { name: "检查实机条件" })).toBeDisabled();
  state.busy = "FlowDAgger";
  await page.goto(router + "/#/devices/" + thor + "/vla");
  await expect(page.locator(".vla")).toContainText("FlowDAgger");
  await expect(page.locator(".vla")).toContainText("Thor · ums-piper");
  await expect(page.getByLabel("任务指令")).toHaveValue("");
  await expect(page.getByRole("button", { name: "加载权重" })).toBeDisabled();
  await expect(page.locator(".device-sidebar")).not.toContainText("相机预览");
  state.mismatch = true;
  await page.getByRole("button", { name: "刷新状态" }).click();
  await expect(page.locator(".vla")).toContainText("主机与设备不匹配");
  await expect(page.getByRole("button", { name: "加载权重" })).toBeDisabled();
  expect(state.posts).toHaveLength(0);
});

test("only the simulated gateway receives the separately confirmed, unchanged Thor task", async ({ page }) => {
  const state = await mockStations(page);
  state.loaded.add("thor");
  state.configured = true;
  await page.goto(router + "/#/devices/" + thor + "/vla");
  const check = page.getByRole("button", { name: "检查实机条件" });
  const submit = page.getByRole("button", { name: "确认实机执行" });
  await page.getByLabel("任务指令").fill("测试任务");
  await expect(submit).toBeDisabled();
  await check.click();
  await expect(submit).toBeEnabled();
  await page.getByLabel("任务指令").fill("已改任务");
  await expect(submit).toBeDisabled();
  await check.click();
  page.once("dialog", d => d.dismiss());
  await submit.click();
  expect(state.posts.map(p => p.action)).toEqual(["preflight", "preflight"]);
  page.once("dialog", d => d.accept());
  await submit.click();
  await expect(page.locator(".vla")).toContainText("网关已接收请求 mock-only");
  await expect(submit).toBeDisabled();
  expect(state.posts.at(-1)).toMatchObject({ action: "execute", confirmation: "n".repeat(32), task: "已改任务" });
});
