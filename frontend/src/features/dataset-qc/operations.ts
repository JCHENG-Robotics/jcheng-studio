import { z } from "zod";

export const roles = ["管理员", "质检主管", "审核员", "访客"] as const;
export const reasonCodes = ["流程不完整", "人工协助", "未入槽", "松爪后移位", "画面证据不足", "其他"] as const;
const id = z.string().min(1);
const status = z.enum(["queued", "assigned", "active", "done"]);
export const taskStatus = { queued: "待派发", assigned: "已派发", active: "进行中", done: "已完成" } as const;
const schema = z.object({
  types: z.array(z.object({ id, name: id, description: z.string(), arm: z.string(), enabled: z.boolean() })),
  people: z.array(z.object({ name: id, role: z.enum(roles), active: z.boolean() })),
  tasks: z.array(z.object({
    id, episode: z.number().int(), batch: id, type: id, mode: z.enum(["sample", "full"]), version: z.number().int(),
    status, reviewer: z.string(), note: z.string(), created: z.string(), assignedAt: z.string().optional(),
  })),
  links: z.record(z.string(), z.string()),
  exports: z.array(z.object({ id, name: id, ids: z.array(z.number().int()), time: z.string() })),
  requests: z.array(z.object({ id, episode: z.number().int(), requester: id, note: id, status: z.enum(["待审批", "已同意", "已驳回"]), time: z.string() })),
  issues: z.array(z.object({ id, title: id, note: id, status: z.enum(["待处理", "已处理"]), time: z.string() })),
  settings: z.object({ source: z.string(), sample: z.number().int().positive(), threshold: z.number().min(0).max(100) }),
  audit: z.array(z.object({ event: id, detail: z.string(), time: z.string() })),
});
export type Operations = z.infer<typeof schema>;

export function initialOperations(title: string): Operations {
  return {
    types: [{ id: "default", name: title, description: "", arm: "单臂", enabled: true }],
    people: [], tasks: [], links: {}, exports: [], requests: [], issues: [],
    settings: { source: "当前离线快照", sample: 10, threshold: 5 }, audit: [],
  };
}

export function loadOperations(key: string, title: string, previousTitle = title) {
  try {
    const raw = localStorage.getItem(key);
    if (raw) {
      const state = schema.parse(JSON.parse(raw));
      return { ...state, types: state.types.map((type) =>
        type.id === "default" && type.name === previousTitle ? { ...type, name: title } : type) };
    }
  } catch {
    // Keep the original snapshot usable when the local workspace is unavailable.
  }
  return initialOperations(title);
}

export function localId() {
  return globalThis.crypto?.randomUUID?.() ?? `${Date.now()}-${Math.random().toString(36).slice(2)}`;
}

export function now() {
  return new Date().toISOString();
}

export function shortDate(timestamp: string) {
  return new Intl.DateTimeFormat("zh-CN", { dateStyle: "short", timeStyle: "short" }).format(new Date(timestamp));
}

export function downloadJson(name: string, content: unknown) {
  downloadText(name, JSON.stringify(content, null, 2) + "\n", "application/json");
}

export function downloadText(name: string, content: string, type: string) {
  const url = URL.createObjectURL(new Blob([content], { type }));
  const link = document.createElement("a");
  link.href = url;
  link.download = name;
  link.click();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}
