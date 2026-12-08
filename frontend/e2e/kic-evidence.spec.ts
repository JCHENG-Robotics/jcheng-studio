import { expect, test } from "@playwright/test";

const report = {
  schema: "jcheng.kic.diagnostic.v1",
  offline_only: true,
  hardware_access: false,
  motion_authority: "none",
  dataset: { representation: "single_arm_7d" },
  mapping: { preferred: "synthetic_piper_mapping", applicability: "INFERRED" },
  model: { fingerprint: `sha256:${"a".repeat(64)}`, joint_count: 12, zero_link6_m: [0.1, 0, 0.2] },
  engines: {
    mujoco: { provided: true, verdict: "PASS" },
    gazebo: { provided: false, verdict: "NOT_PROVIDED" },
  },
  uncertainty: { provided: false },
  blocked: ["GAZEBO_EVIDENCE_NOT_PROVIDED"],
  status: { data_semantics: "INFERRED", reference_fk: "READY", physical_calibration: "NO" },
};

test("PiPER diagnostics reads local KIC reports and clears rejected evidence", async ({ page }) => {
  await page.goto("/#/devices/agilex.piper-x/diagnostics");
  const panel = page.locator("section").filter({
    has: page.getByRole("heading", { name: "KIC 离线运动学诊断" }),
  });
  const picker = panel.getByRole("button", { name: "打开 KIC 诊断 JSON" });
  await expect(panel.getByText("NOT_PROVIDED", { exact: true })).toBeVisible();

  // The device catalog may make read requests. The importer should never send
  // the file, its content, or a write to the backend.
  const unexpectedRequests: string[] = [];
  page.on("request", (request) => {
    if (request.method() !== "GET" || request.url().includes("synthetic_piper_mapping")) {
      unexpectedRequests.push(request.url());
    }
  });
  const load = async (body: unknown) => {
    const chooser = page.waitForEvent("filechooser");
    await picker.click();
    await (await chooser).setFiles({
      name: "diagnostic.json",
      mimeType: "application/json",
      buffer: Buffer.from(JSON.stringify(body)),
    });
  };
  await load(report);
  await expect(panel.getByRole("status")).toHaveText("已打开 diagnostic.json");
  await expect(panel.getByText("PASS", { exact: true })).toBeVisible();
  await expect(panel.getByText("NO", { exact: true })).toBeVisible();
  await expect(panel.getByText("GAZEBO_EVIDENCE_NOT_PROVIDED", { exact: true })).toBeVisible();
  await panel.getByText("模型、映射与不确定性", { exact: true }).click();
  await expect(panel.getByText("synthetic_piper_mapping", { exact: true })).toBeVisible();

  await load({ ...report, model: { joint_count: 0 } });
  await expect(panel.getByRole("alert")).toBeVisible();
  await expect(panel.getByText("PASS", { exact: true })).toHaveCount(0);

  await load({
    ...report,
    model: { joint_count: 0 },
    status: { ...report.status, reference_fk: "BLOCKED" },
    engines: { ...report.engines, mujoco: { provided: false, verdict: "NOT_PROVIDED" } },
    blocked: ["REFERENCE_FK_EVIDENCE_INCOMPLETE", "GAZEBO_EVIDENCE_NOT_PROVIDED"],
  });
  await expect(panel.getByText("BLOCKED", { exact: true })).toBeVisible();
  await expect(panel.getByText("REFERENCE_FK_EVIDENCE_INCOMPLETE", { exact: true })).toBeVisible();
  await load({ ...report, status: { ...report.status, physical_calibration: "YES" } });
  await expect(panel.getByRole("alert")).toBeVisible();
  await expect(panel.getByText("物理校准", { exact: true })).toHaveCount(0);
  expect(unexpectedRequests).toEqual([]);
});
