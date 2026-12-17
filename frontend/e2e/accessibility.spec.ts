import { expect, test, type Page } from "@playwright/test";
import { readFileSync } from "node:fs";

const AXE_SOURCE = readFileSync("node_modules/axe-core/axe.min.js", "utf8");
const WCAG_TAGS = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22a", "wcag22aa"];

type AxeViolation = {
  id: string;
  impact: string | null;
  help: string;
  nodes: Array<{ target: string[]; html: string; failureSummary?: string }>;
};

async function runAxe(page: Page): Promise<AxeViolation[]> {
  await page.evaluate((source) => {
    const script = document.createElement("script");
    script.textContent = source;
    document.head.appendChild(script);
  }, AXE_SOURCE);
  return page.evaluate(async (tags) => {
    const axe = (window as unknown as { axe: { run: (context: Document, options: object) => Promise<{ violations: AxeViolation[] }> } }).axe;
    const result = await axe.run(document, {
      runOnly: { type: "tag", values: tags },
      rules: {
        region: { enabled: true },
      },
    });
    return result.violations.map((violation) => ({
      id: violation.id,
      impact: violation.impact,
      help: violation.help,
      nodes: violation.nodes.map((node) => ({
        target: node.target as string[],
        html: node.html.slice(0, 220),
        failureSummary: node.failureSummary?.slice(0, 300),
      })),
    }));
  }, WCAG_TAGS);
}

const PAGES: Array<{ name: string; path: string; ready: string | RegExp }> = [
  { name: "device picker", path: "/", ready: /设备/ },
  { name: "ArmPi overview", path: "/devices/hiwonder.armpi-ultra", ready: /总览/ },
  { name: "ArmPi joints", path: "/devices/hiwonder.armpi-ultra/joints", ready: /关节/ },
  { name: "ArmPi teleop", path: "/devices/hiwonder.armpi-ultra/teleop", ready: /遥操作|Remote/ },
  { name: "ArmPi diagnostics", path: "/devices/hiwonder.armpi-ultra/diagnostics", ready: /诊断/ },
  { name: "ArmPi capabilities", path: "/devices/hiwonder.armpi-ultra/capabilities", ready: /能力/ },
  { name: "ArmPi settings", path: "/devices/hiwonder.armpi-ultra/settings", ready: /设置/ },
  { name: "ArmPi trajectory", path: "/devices/hiwonder.armpi-ultra/trajectory", ready: /轨迹/ },
  { name: "ArmPi events", path: "/devices/hiwonder.armpi-ultra/events", ready: /事件/ },
  { name: "PiPER overview", path: "/devices/agilex.piper-x", ready: /PiPER/ },
  { name: "PiPER joints", path: "/devices/agilex.piper-x/joints", ready: /PiPER/ },
  { name: "AR5 overview", path: "/devices/rokae.ar5", ready: /AR5|Rokae/i },
  { name: "capture workbench", path: "/capture-workbench", ready: /采集/ },
  { name: "data review", path: "/data-review", ready: /数据|审查|质检/ },
  { name: "ckw review", path: "/data-review/ckw", ready: /回合|ckw|审核/i },
];

test.describe("Accessibility audit", () => {
  for (const entry of PAGES) {
    test(`${entry.name} has no WCAG A/AA axe violations`, async ({ page }) => {
      await page.goto(`/#${entry.path}`);
      await expect(page.getByText(entry.ready).first()).toBeVisible({ timeout: 10_000 });
      await page.waitForTimeout(300);
      const violations = await runAxe(page);
      expect(violations, JSON.stringify(violations, null, 2)).toEqual([]);
    });
  }

  test("version mismatch notice stays inside a named landmark", async ({ page }) => {
    await page.route("**/api/build-info", async (route) => {
      const response = await route.fetch();
      const payload = (await response.json()) as { product_version?: string };
      payload.product_version = "0.0.0-mismatch-test";
      await route.fulfill({ response, json: payload });
    });
    await page.goto("/#/devices/hiwonder.armpi-ultra");
    await expect(page.getByText(/前后端构建版本不一致/)).toBeVisible();
    await expect(page.getByRole("region", { name: "系统通知" })).toBeVisible();
    const violations = await runAxe(page);
    expect(violations, JSON.stringify(violations, null, 2)).toEqual([]);
  });

  test("skip link moves focus to the main region without a pointer", async ({ page }) => {
    await page.goto("/#/devices/hiwonder.armpi-ultra");
    await expect(page.getByRole("heading", { name: "总览", level: 1 })).toBeVisible();
    await page.keyboard.press("Tab");
    const skip = page.getByRole("link", { name: "跳到主要内容" });
    await expect(skip).toBeFocused();
    await page.keyboard.press("Enter");
    expect(await page.evaluate(() => document.activeElement?.id)).toBe("studio-main");
  });

  test("event timeline rows select with the keyboard", async ({ page }) => {
    await page.goto("/#/devices/hiwonder.armpi-ultra/joints");
    await expect(page.getByRole("heading", { name: "关节控制", level: 1 })).toBeVisible();
    await page.getByLabel("目标 (rad)").fill("0.100");
    await page.getByRole("button", { name: "预览", exact: true }).click();
    await page.goto("/#/devices/hiwonder.armpi-ultra/events");
    await expect(page.getByRole("heading", { name: "事件时间线", level: 1 })).toBeVisible();
    const row = page.locator("tbody tr").first();
    await expect(row).toBeVisible();
    await row.focus();
    await page.keyboard.press("Enter");
    await expect(page.locator(".row-selected")).toHaveCount(1);
    const selected = await page.locator(".row-selected").getAttribute("aria-label");
    expect(selected).toBeTruthy();
    await expect(page.getByText(/事件详情/).first()).toBeVisible();
  });

  test("main pages do not overflow horizontally at desktop or mobile widths", async ({ page }) => {
    for (const width of [1280, 390]) {
      await page.setViewportSize({ width, height: width === 390 ? 844 : 800 });
      for (const entry of PAGES) {
        await page.goto(`/#${entry.path}`);
        await page.waitForTimeout(250);
        const overflow = await page.evaluate(() => ({
          scroll: document.documentElement.scrollWidth,
          inner: window.innerWidth,
        }));
        expect(
          overflow.scroll <= overflow.inner,
          `${entry.name} overflows at ${width}px: ${overflow.scroll} > ${overflow.inner}`,
        ).toBe(true);
      }
    }
  });
});
