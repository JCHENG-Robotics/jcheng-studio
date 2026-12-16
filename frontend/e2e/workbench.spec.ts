import { expect, test, type Page } from "@playwright/test";
import { readFileSync } from "node:fs";

const batch = "thor-piper_20261215_123456";
const revision = "piper_20261215_123456";
const dataset = "shared:测试&录制+01";
const catalog = ["first", dataset].map(id => ({
  id, name: id, scenario: "实验室", task: "放置", assigned: 0, episodeCount: 1,
}));

async function lab(page: Page) {
  // Only load the built frontend. The mock server on loopback supplies device APIs.
  const html = readFileSync("dist/index.html", "utf8").replace("<html ", "<html data-studio-integrated data-studio-shared-review ");
  await page.route(/\/$/, route => route.request().isNavigationRequest()
    ? route.fulfill({ contentType: "text/html", body: html }) : route.continue());
  await page.route("**/review-workbench/api/shared-qc/state?*", route => route.fulfill({ json: {
    actor: { name: "QA", role: "reviewer" }, datasets: catalog, tasks: [], requests: [],
    batches: [], learning: { status: "missing" }, frameEpisodes: [],
  }}));
  await page.route("**/_studio-lan/capture-batches", route => route.fulfill({ json: {
    batches: [{ batch, revision, title: "测试采集", count: 1, status: "matched", dataset }], invalid: [],
  }}));
  await page.route("**/_studio-lan/thor-datasets/*.json", route => route.fulfill({ json: {
    schema: "studio.dataset-qc-preview.v1",
    dataset: { id: batch, revision, title: "测试采集", platform: "Thor", dateLabel: "", format: "LeRobot",
      sample: false, training: "pending" },
    batches: [{ id: batch, name: "托盘", timeLabel: "" }],
    episodes: [{ id: 0, batchId: batch, sourceId: 0, frames: 10, technical: "pending", verdict: "pending", note: "", views: {} }],
  }}));
  await page.route("**/api/ckw-review/episodes", route => route.fulfill({ json: [
    { review: null }, { review: { verdict: "pass" } }, { review: { verdict: "pending" } },
  ] }));
  await page.route("**/api/capture/targets", route => route.fulfill({ json: { targets: [
    { id: "orin-ckw", label: "本机", configured: false }, { id: "thor", label: "Thor", configured: false },
  ] }}));
}

test("LAN navigation stays in Studio and preserves the exact shared dataset", async ({ page }) => {
  await lab(page);
  const documents: string[] = [];
  const writes: string[] = [];
  page.on("request", request => {
    if (request.resourceType() === "document") documents.push(request.url());
    if (request.method() !== "GET") writes.push(request.url());
  });
  await page.goto("/#/data-review?tab=database");
  await expect(page.getByRole("heading", { name: "数据总库", exact: true })).toBeVisible();
  await page.getByRole("row").filter({ hasText: dataset }).getByRole("link", { name: "质检" }).click();
  await expect(page.getByLabel("数据集", { exact: true })).toHaveValue(dataset);
  await page.getByLabel("数据集", { exact: true }).selectOption("first");
  await expect(page).toHaveURL(/dataset=first/);
  await page.getByRole("link", { name: "采集批次" }).click();
  await expect(page.getByText("3 个回合，1 个已有初审结论")).toBeVisible();
  await page.getByRole("link", { name: "批次回放" }).click();
  await expect(page.getByText("历史初审 · 只读")).toBeVisible();
  await expect(page.getByRole("button", { name: "记录审核" })).toHaveCount(0);
  await page.getByRole("link", { name: "打开共享任务池" }).click();
  await expect(page.getByLabel("数据集", { exact: true })).toHaveValue(dataset);
  await page.goBack();
  await page.getByRole("link", { name: "返回数据总库" }).click();
  await expect(page.getByRole("heading", { name: "数据总库", exact: true })).toBeVisible();
  expect(documents).toHaveLength(1);
  expect(writes).toEqual([]);
});

test("missing dataset, unknown batch and absent host never silently select a replacement", async ({ page }) => {
  await lab(page);
  await page.goto("/#/data-review?view=pool&dataset=removed");
  await expect(page.getByText(/指定数据集未入库/)).toBeVisible();
  await expect(page.getByLabel("数据集", { exact: true })).toHaveCount(0);
  await page.goto("/#/data-review?batch=wrong");
  await expect(page.getByText(/无法识别此采集批次/)).toBeVisible();
  await page.goto("/#/capture-workbench?target=removed");
  await expect(page.getByText(/原采集主机不可用/)).toBeVisible();
  await page.getByRole("combobox", { name: "采集主机" }).selectOption("thor");
  await expect(page).toHaveURL(/target=thor/);
  await page.getByRole("link", { name: "查看采集批次" }).click();
  await page.getByRole("link", { name: "数据采集", exact: true }).click();
  await expect(page.getByRole("combobox", { name: "采集主机" })).toHaveValue("thor");
});

test("a phone can navigate from the overview to the capture batch index", async ({ page }) => {
  await lab(page);
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/#/data-review?view=home");
  await page.getByRole("main").getByRole("link", { name: "采集批次" }).click();
  await expect(page.getByRole("link", { name: "打开共享任务池" })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBeTruthy();
});

test("registry isolates offline devices, quarantines bad indexes and pins review versions", async ({ page }) => {
  await lab(page);
  const revision = "a".repeat(64);
  const batch = { batchId: "b".repeat(64), revision, count: 1, reviewed: 0, passed: 0, failed: 0, provisional: 0 };
  await page.route("**/_studio-lan/capture-batches", route => route.fulfill({ json: {
    batches: [], invalid: [], registry: {
      scanned: "2026-12-01T08:00:00Z", available: true,
      sources: [
        { label: "Orin", target: "orin-ti5robot", status: "offline", batches: [] },
        { label: "ckw", target: "orin-ckw", status: "ok", batches: [{ ...batch, index: 0, savedAt: "2026-01-02T06:05:04Z" }] },
      ],
      groups: [{ ...batch, dataset, title: "待派发组", issues: [] },
        { ...batch, dataset: "first", batchId: "other", title: "异常组", issues: ["指纹无效"] }],
    },
  }}));
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/#/data-review?view=batches");
  await expect(page.getByText("暂时离线")).toBeVisible();
  await expect(page.getByText("2 个回合组 · 2 个回合")).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBeTruthy();
  await page.getByRole("checkbox", { name: /仅看异常/ }).check();
  await expect(page.getByText("指纹无效")).toBeVisible();
  await expect(page.getByRole("link", { name: "查看进度" })).toHaveCount(0);
  await page.getByRole("checkbox", { name: /仅看异常/ }).uncheck();
  await page.getByRole("link", { name: "查看进度" }).click();
  await expect(page.getByText(/登记版本已变化/)).toBeVisible();
  await page.getByRole("link", { name: "返回采集批次" }).click();
  await page.getByText("1 个回合，0 个已有初审结论").click();
  await page.getByRole("link", { name: /回合 0 ·/ }).click();
  await expect(page.getByText(/指定回合已变化/)).toBeVisible();
  await expect(page.getByRole("button", { name: /保存审核/ })).toHaveCount(0);
});

test("unified account routes and logout follow the current LAN role", async ({ page }) => {
  await lab(page);
  let role = "collector";
  await page.route("**/api/auth/status", route => route.fulfill({ json: {
    required: true, authenticated: !!role, unified: true, actor: role ? { name: "QA", role } : null,
  } }));
  await page.route("**/api/auth/logout", route => {
    role = "";
    return route.fulfill({ json: { authenticated: false } });
  });
  const nav = page.getByRole("navigation", { name: "Studio 导航" });
  await page.goto("/#/data-review?view=services");
  await expect(page.getByRole("heading", { name: "工作区总览" })).toBeVisible();
  await expect(nav.getByRole("link", { name: "数据采集", exact: true })).toBeVisible();
  await expect(nav.getByRole("link", { name: /账号管理|后台服务|任务池|数据总库/ })).toHaveCount(0);
  role = "reviewer";
  await page.reload();
  await expect(nav.getByRole("link", { name: "我的任务" })).toBeVisible();
  await expect(nav.getByRole("link", { name: /设备选择|数据采集|账号管理|后台服务/ })).toHaveCount(0);
  await page.goto("/#/devices/rokae.ar5");
  await expect(page).toHaveURL(/data-review\?view=home/);
  await page.getByRole("button", { name: "退出账号" }).click();
  await expect(page.getByLabel("访问密钥")).toBeVisible();
  await expect(nav).toHaveCount(0);
});

test("manager sees service status and one confirmed recovery action", async ({ page }) => {
  await lab(page);
  await page.route("**/api/auth/status", route => route.fulfill({ json: {
    required: true, authenticated: true, unified: true, actor: { name: "QA", role: "manager" },
  } }));
  const writes: unknown[] = [];
  await page.route("**/_studio-lan/services", route => {
    if (route.request().method() === "POST") {
      writes.push(route.request().postDataJSON());
      return route.fulfill({ status: 202, json: { submitted: true } });
    }
    return route.fulfill({ json: { at: new Date().toISOString(), units: [
      { id: "review", title: "共享审核", state: "failed", action: "恢复服务", restart: true, restarts: 2 },
      { id: "agx", title: "AGX 采集通道", state: "inactive", action: null, restart: false, restarts: 0 },
    ] } });
  });
  await page.goto("/#/data-review?view=services");
  const region = page.getByRole("region", { name: "后台服务状态" });
  await expect(region.getByRole("button")).toHaveCount(1);
  page.once("dialog", dialog => dialog.dismiss());
  await region.getByRole("button", { name: "恢复服务" }).click();
  expect(writes).toEqual([]);
  page.once("dialog", dialog => dialog.accept());
  await region.getByRole("button", { name: "恢复服务" }).click();
  await expect(page.getByText(/共享审核的启动请求已提交/)).toBeVisible();
  expect(writes).toEqual([{ unit: "review" }]);
});

test("delivery tracks retries, review handoff and the exact archive revision on mobile", async ({ page }) => {
  await lab(page);
  await page.route("**/api/auth/status", route => route.fulfill({ json: {
    required: true, authenticated: true, unified: true, actor: { name: "QA", role: "manager" },
  } }));
  const key = "b".repeat(64), revision = "a".repeat(64);
  const at = new Date().toISOString();
  const writes: unknown[] = [];
  await page.route("**/_studio-lan/services", route => {
    writes.push(route.request().postDataJSON());
    return route.fulfill({ status: 202, json: { submitted: true } });
  });
  await page.route("**/_studio-lan/delivery", route => route.fulfill({ json: {
    configured: true, location: "/archive", status: { at, archived: 1, queued: 1, held: 1,
      sources: { "orin-ti5robot": "ready", "titan-agx": "ready" }, direct: { "orin-ti5robot": "ready" } },
    items: [
      { item: "test", stage: "archived", target: "orin-ti5robot", label: "测试回合", archive: key, revision,
        dataset: "studio-archive:" + key, attempts: 2, history: [{ stage: "archived", at }, { stage: "reading", at, problem: "校验失败" }],
        counts: { queued: 1, assigned: 0, approval: 0, done: 0, requeued: 0, rereview: 0, unplanned: 0 }, manifests: 0 },
      { item: "held", stage: "checking", target: "titan-agx", label: "待核对回合", attempts: 1, history: [], problem: "缺少相机" },
    ],
  } }));
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/#/data-review?view=delivery");
  await expect(page.getByText("文件直连 · 正常")).toBeVisible();
  await expect(page.getByRole("link", { name: "查看任务" })).toHaveAttribute("href", new RegExp(key + "&revision=" + revision));
  await page.getByText("原件位置").click();
  await expect(page.getByText("/archive/" + key + "/raw")).toBeVisible();
  await page.getByText(/处理 2 次/).click();
  await expect(page.getByText(/校验失败/)).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  await page.getByLabel("筛选归档记录").selectOption("held");
  await expect(page.getByText("测试回合")).toHaveCount(0);
  await expect(page.getByText(/缺少相机/)).toBeVisible();
  page.once("dialog", dialog => dialog.accept());
  await page.getByRole("button", { name: "重新扫描并重试" }).click();
  await expect(page.getByText(/已提交归档请求/)).toBeVisible();
  expect(writes).toEqual([{ unit: "archive" }]);
});

test("shared review reports the pinned source and never offers raw transfers", async ({ page }) => {
  await lab(page);
  await page.route("**/api/auth/status", route => route.fulfill({ json: {
    required: true, authenticated: true, unified: true, actor: { name: "QA", role: "manager" },
  } }));
  let available = true;
  await page.route("**/_studio-lan/delivery", route => route.fulfill({ json: {
    configured: false, items: [], source: { host: "shared.test", root: "/data/实验室", available,
      groups: 2, episodes: 10, galleries: 1, images: 21, waiting: 0, at: new Date().toISOString() },
  } }));
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/#/data-review?view=delivery");
  await expect(page.getByText("shared.test", { exact: true })).toBeVisible();
  await expect(page.getByText("1 个图像集 · 21 张图像")).toBeVisible();
  await expect(page.getByRole("link", { name: "打开数据总库" })).toBeVisible();
  await expect(page.getByRole("button", { name: "重新扫描并重试" })).toHaveCount(0);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  available = false;
  await page.getByRole("button", { name: "刷新", exact: true }).click();
  await expect(page.getByText(/共享源未通过核对/)).toBeVisible();
  await expect(page.getByRole("link", { name: "打开数据总库" })).toHaveCount(0);
});

test("request and receipt keep the source and shared revisions pinned", async ({ page }) => {
  await lab(page);
  const target = "orin-ti5robot";
  const batchId = "b".repeat(64), revision = "a".repeat(64), version = "f".repeat(64);
  const record = { batchId, revision, count: 1, reviewed: 0, passed: 0, failed: 0, provisional: 0 };
  const choice = { dataset, title: "共享回合组", version, first: 7, episodes: [7] };
  await page.route("**/api/auth/status", route => route.fulfill({ json: {
    required: true, authenticated: true, unified: true, actor: { name: "QA", role: "manager" },
  } }));
  await page.route("**/_studio-lan/capture-batches", route => route.fulfill({ json: {
    batches: [], invalid: [], registry: {
      scanned: "2026-12-01T08:00:00Z", available: true, intakeEnabled: true,
      sources: [{ label: "Orin", target, status: "ok", batches: [record] }], groups: [],
    },
  } }));
  await page.route("**/_studio-lan/delivery", route => route.fulfill({ json: {
    configured: false, items: [], source: { host: "shared.test", root: "/data/实验室", available: true,
      groups: 1, episodes: 10, galleries: 0, images: 0, waiting: 0, at: new Date().toISOString() },
  } }));
  const writes: unknown[] = [];
  await page.route("**/_studio-lan/intake", route => {
    if (route.request().method() === "POST") {
      writes.push(route.request().postDataJSON());
      return route.fulfill({ json: { id: 5 } });
    }
    const row = { id: 5, target, batchId, revision, count: 1, frames: 120, requester: "QA",
      created: "2026-12-01T08:00:00Z", stage: "waiting", choices: [choice] };
    return route.fulfill({ json: { available: true, requests: writes.length === 0 ? [] :
      [writes.length === 1 ? row : { ...row, ...choice, stage: "registered" }] } });
  });
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/#/data-review?view=batches");
  await page.getByText("1 个回合，0 个已有初审结论").click();
  await page.getByRole("button", { name: "申请入库" }).click();
  await page.getByRole("link", { name: "前往入库核对" }).click();
  await page.getByText("核对入库记录").click();
  await page.getByLabel("共享数据集与回合").selectOption({ label: "共享回合组 · 回合 7" });
  await page.getByPlaceholder("外部入库清单或工单编号").fill("TEST-7");
  await page.getByRole("button", { name: "确认已入库" }).click();
  expect(writes).toEqual([{ action: "request", target, batchId, revision }]);
  await page.getByRole("checkbox", { name: /已按凭据/ }).check();
  await page.getByRole("button", { name: "确认已入库" }).click();
  await expect(page.getByText("已入库", { exact: true })).toBeVisible();
  expect(writes[1]).toEqual({ action: "confirm", target, id: 5, batchId, revision,
    dataset, version, first: 7, reference: "TEST-7" });
  await expect(page.locator(".qc-intake").getByRole("link", { name: "帧级诊断" }))
    .toHaveAttribute("href", new RegExp("revision=" + version));
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
});

test("legacy links preserve recorder and review task across reload and browser history", async ({ page }) => {
  await lab(page);
  await page.goto("/#/data-analysis?view=collection&target=thor");
  await expect(page.getByRole("combobox", { name: "采集主机" })).toHaveValue("thor");
  await expect(page).toHaveURL(/#\/capture-workbench\?target=thor/);
  await page.goto("/#/data-collection?target=orin-ckw");
  await expect(page.getByRole("combobox", { name: "采集主机" })).toHaveValue("orin-ckw");

  const task = { id: 42, version: 2, episode: 7, current: true, status: "assigned", reviewer: "QA" };
  await page.route("**/review-workbench/api/shared-qc/state?*", route => route.fulfill({ json: {
    actor: { name: "QA", role: "reviewer" }, datasets: catalog, tasks: [task], requests: [],
    registration: { revision: "r1", issues: [] }, learning: { status: "missing" }, frameEpisodes: [],
  }}));
  const details: string[] = [];
  await page.route("**/review-workbench/api/shared-qc/detail?*", route => {
    details.push(route.request().url());
    return route.fulfill({ json: { current: false, issues: [], note: "", views: {}, history: [] } });
  });
  const query = new URLSearchParams({ view: "mine", dataset, revision: "r1" });
  await page.goto("/#/review-workbench/shared.html?" + query);
  await page.getByRole("button", { name: "查看回合" }).click();
  await expect(page).toHaveURL("/#/data-review?" + query + "&task=42");
  await expect(page.getByText(/当前目录中没有这个回合版本/)).toBeVisible();
  await page.reload();
  await expect(page.getByText(/当前目录中没有这个回合版本/)).toBeVisible();
  await page.goBack();
  await expect(page.getByRole("button", { name: "查看回合" })).toBeVisible();
  await page.goto("/#/data-review?" + query + "&task=43");
  await expect(page.getByText(/该任务不在当前数据集/)).toBeVisible();
  await page.goto("/#/data-review?view=pool&task=42");
  await expect(page.getByText(/此链接缺少数据集/)).toBeVisible();
  query.set("revision", "old");
  await page.goto("/#/data-review?" + query + "&task=42");
  await expect(page.getByText(/登记版本已变化/)).toBeVisible();
  expect(details).toHaveLength(2);
  expect(details.every(value => new URL(value).searchParams.get("dataset") === dataset)).toBe(true);
});

test("Task F bookmark opens the local importer without showing a sample batch", async ({ page }) => {
  await lab(page);
  await page.goto("/#/data-review?batch=task-f");
  await expect(page.getByLabel("导入质检快照")).toBeAttached();
  await expect(page.getByText("示例数据")).toHaveCount(0);
  await page.getByRole("link", { name: "返回数据总库" }).click();
  await expect(page.getByRole("heading", { name: "数据总库", exact: true })).toBeVisible();
});

test("shared sidebar keeps its layout when switching between batches, capture and devices", async ({ page }) => {
  await lab(page);
  await page.route("**/api/auth/status", route => route.fulfill({ json: {
    required: true, authenticated: true, unified: true, actor: { name: "QA", role: "manager" },
  } }));
  const sidebar = page.getByRole("complementary", { name: "Studio 工作区" });
  const nav = sidebar.getByRole("navigation", { name: "Studio 导航" });
  const layout = () => sidebar.evaluate(rail => {
    const nav = rail.querySelector("nav")!;
    const origin = rail.getBoundingClientRect();
    return Array.from(rail.querySelectorAll(".qc-lan-brand, nav h2, nav a, .qc-account button"), node => {
      const rect = node.getBoundingClientRect();
      const style = getComputedStyle(node);
      if (style.display === "none") return [node.textContent, "hidden"];
      // A scrolled navigation list still has the same layout within its content.
      return [node.textContent, rect.left - origin.left + (nav.contains(node) ? nav.scrollLeft : 0),
        rect.top - origin.top + (nav.contains(node) ? nav.scrollTop : 0),
        rect.width, rect.height, style.fontSize, style.lineHeight];
    });
  });
  await page.goto("/#/data-review?view=batches");
  for (const width of [1440, 1050, 390]) {
    await page.setViewportSize({ width, height: 1040 });
    const batches = nav.getByRole("link", { name: "采集批次", exact: true });
    await batches.click();
    await expect(batches).toHaveAttribute("aria-current", "page");
    const heading = nav.getByRole("heading", { name: "数据工作区", includeHidden: true });
    if (width > 820) await expect(heading).toHaveCSS("margin-left", "10px");
    else await expect(heading).toBeHidden();
    const expected = await layout();
    for (const name of ["数据采集", "设备选择", "数据总库"]) {
      const link = nav.getByRole("link", { name, exact: true });
      await link.click();
      await expect(link).toHaveAttribute("aria-current", "page");
      expect(await layout(), name + " at " + width).toEqual(expected);
    }
  }
});
