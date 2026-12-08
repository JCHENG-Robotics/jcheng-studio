import { defineConfig, devices } from "@playwright/test";

const HARDWARE = process.env.ARMPI_E2E_HARDWARE === "1";
const POSE = process.env.E2E_POSE === "1" && !HARDWARE;

// The mock suite must never inherit real device coordinates. A hardware run is
// a separate, explicitly authorized session that sets ARMPI_E2E_HARDWARE=1.
if (!HARDWARE) {
  const forbidden = [
    "ARMPI_GATEWAY_URL",
    "ARMPI_GATEWAY_TOKEN",
    "ARMPI_CAMERA_GATEWAY_URL",
    "ARMPI_CAMERA_GATEWAY_TOKEN",
    "ARMPI_GATEWAY_V1_URL",
    "ARMPI_GATEWAY_V1_TOKEN",
    "JCHENG_CAPTURE_URL",
    "JCHENG_CAPTURE_TOKEN",
    "JCHENG_TELEOP_STATUS_URL",
    "ARMPI_PIPER_REPLAY",
    "ARMPI_SYSTEM_INTENT",
    "ARMPI_SYSTEM_STOP",
  ].filter((name) => Boolean(process.env[name]));
  if (forbidden.length > 0) {
    throw new Error(
      `refusing the offline E2E suite with a hardware-like environment: ${forbidden.join(
        ", ",
      )}`,
    );
  }
}

const PORT = Number(
  HARDWARE
    ? process.env.E2E_HARDWARE_PORT ?? 8767
    : POSE
      ? process.env.E2E_POSE_PORT ?? 18769
      : process.env.E2E_PORT ?? 18766,
);
const BASE_URL = `http://127.0.0.1:${PORT}`;

export default defineConfig({
  testDir: "./e2e",
  // One backend/database and one control lease: run the suite serially.
  fullyParallel: false,
  workers: 1,
  forbidOnly: Boolean(process.env.CI),
  retries: process.env.CI ? 1 : 0,
  reporter: [["list"], ["html", { open: "never" }]],
  use: {
    baseURL: BASE_URL,
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
    video: "off",
  },
  projects: [
    {
      name: "chromium",
      use: { ...devices["Desktop Chrome"] },
      // Hardware mode is an explicit, private-gateway run. The default suite
      // never points at the robot and never includes the hardware spec. The
      // pose suite needs its own pose-scope mock backend.
      testMatch: HARDWARE
        ? /hardware\.spec\.ts/
        : POSE
          ? /(pose-takeover|task-takeover)\.spec\.ts/
          : undefined,
      testIgnore: HARDWARE
        ? undefined
        : POSE
          ? /hardware\.spec\.ts/
          : /(hardware|pose-takeover|task-takeover)\.spec\.ts/,
    },
  ],
  webServer: HARDWARE
    ? {
        command: "bash e2e/start-backend-hardware.sh",
        env: {
          PATH: process.env.PATH ?? "",
          HOME: process.env.HOME ?? "",
          LANG: process.env.LANG ?? "C.UTF-8",
          TMPDIR: process.env.TMPDIR ?? "/tmp",
          STUDIO_PYTHON: process.env.STUDIO_PYTHON ?? "",
          STUDIO_TEST_ROOT: process.env.STUDIO_TEST_ROOT ?? "",
          E2E_HARDWARE_PORT: String(PORT),
          ARMPI_E2E_HARDWARE: "1",
          ARMPI_GATEWAY_URL: process.env.ARMPI_GATEWAY_URL ?? "",
          ARMPI_GATEWAY_TOKEN_FILE: process.env.ARMPI_GATEWAY_TOKEN_FILE ?? "",
        },
        url: `${BASE_URL}/api/health`,
        reuseExistingServer: false,
        timeout: 60_000,
      }
    : [
        {
          command: "bash e2e/start-backend.sh",
          env: {
            PATH: process.env.PATH ?? "",
            HOME: process.env.HOME ?? "",
            LANG: process.env.LANG ?? "C.UTF-8",
            TMPDIR: process.env.TMPDIR ?? "/tmp",
            STUDIO_PYTHON: process.env.STUDIO_PYTHON ?? "",
            STUDIO_TEST_ROOT: process.env.STUDIO_TEST_ROOT ?? "",
            E2E_PORT: String(PORT),
            E2E_POSE: POSE ? "1" : "",
          },
          url: `${BASE_URL}/api/health`,
          reuseExistingServer: false,
          timeout: 60_000,
        },
        {
          command: "bash e2e/start-router.sh",
          env: {
            PATH: process.env.PATH ?? "",
            HOME: process.env.HOME ?? "",
            LANG: process.env.LANG ?? "C.UTF-8",
            TMPDIR: process.env.TMPDIR ?? "/tmp",
            STUDIO_PYTHON: process.env.STUDIO_PYTHON ?? "",
            STUDIO_TEST_ROOT: process.env.STUDIO_TEST_ROOT ?? "",
            E2E_ROUTER_PORT: process.env.E2E_ROUTER_PORT ?? "18767",
          },
          url: `http://127.0.0.1:${process.env.E2E_ROUTER_PORT ?? 18767}/api/health`,
          reuseExistingServer: false,
          timeout: 60_000,
        },
        {
          command: "bash e2e/start-auth.sh",
          env: {
            PATH: process.env.PATH ?? "",
            HOME: process.env.HOME ?? "",
            LANG: process.env.LANG ?? "C.UTF-8",
            TMPDIR: process.env.TMPDIR ?? "/tmp",
            STUDIO_PYTHON: process.env.STUDIO_PYTHON ?? "",
            STUDIO_TEST_ROOT: process.env.STUDIO_TEST_ROOT ?? "",
            E2E_AUTH_PORT: process.env.E2E_AUTH_PORT ?? "18768",
            E2E_AUTH_TOKEN: process.env.E2E_AUTH_TOKEN ?? "e2e-sentinel-token",
          },
          url: `http://127.0.0.1:${process.env.E2E_AUTH_PORT ?? 18768}/api/health`,
          reuseExistingServer: false,
          timeout: 60_000,
        },
      ],
});
