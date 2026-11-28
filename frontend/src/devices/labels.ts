import type { DeviceStatus } from "../api/types";
import type { Tone } from "../components/ui";

const DEVICE_STATUS: Record<DeviceStatus, string> = {
  available: "可用",
  read_only: "只读",
  simulated: "仿真",
  degraded: "降级",
  not_configured: "未配置",
  not_connected: "未接入",
  planned: "规划中",
  blocked: "已阻止",
  offline: "离线",
};

export function deviceStatusLabel(status: DeviceStatus): string {
  return DEVICE_STATUS[status] ?? status;
}

export function deviceStatusTone(status: DeviceStatus): Tone {
  switch (status) {
    case "available":
      return "ok";
    case "read_only":
    case "simulated":
      return "simulation";
    case "degraded":
    case "not_configured":
      return "warning";
    case "not_connected":
      return "neutral";
    case "planned":
      return "info";
    case "blocked":
      return "fault";
    case "offline":
      return "neutral";
    default:
      return "neutral";
  }
}

const PLATFORM_STATUS: Record<string, string> = {
  frozen: "Frozen · 只读保留",
  experimental: "Experimental · 候选",
  planned: "Planned · 未接入",
};

export function platformStatusLabel(status: string): string {
  return PLATFORM_STATUS[status] ?? status;
}

export function platformStatusTone(status: string): Tone {
  if (status === "frozen") return "neutral";
  if (status === "experimental") return "info";
  if (status === "planned") return "warning";
  return "neutral";
}

const DATA_STATUS: Record<string, string> = {
  measured: "已实测",
  partial: "部分公开数据",
  unknown: "数据未知",
};

export function dataStatusLabel(status: string): string {
  return DATA_STATUS[status] ?? status;
}

const ACCESS: Record<string, string> = {
  read: "只读",
  intent: "意图",
  offline: "离线",
  static: "档案",
};

export function accessLabel(access: string): string {
  return ACCESS[access] ?? access;
}
