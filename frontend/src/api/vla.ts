import { z } from "zod";
import { HttpError, httpRequest } from "./http";

const weight = z.object({
  id: z.string().regex(/^[a-f0-9]{24}$/), name: z.string(),
  bytes: z.number(), dimensions: z.number(), steps: z.number(),
  views: z.array(z.string()), reason: z.string(), dtype: z.string(),
});
const inventory = z.object({
  host: z.enum(["orin", "thor"]), device_id: z.string(),
  models: z.array(weight), busy: z.string(), capture_idle: z.boolean(), capture_unknown: z.boolean().optional(),
  gateway_configured: z.boolean(),
  loaded: z.object({ id: z.string(), elapsed_ms: z.number(), gpu_warning: z.boolean() }).nullable(),
});
const result = z.object({
  ok: z.boolean(), detail: z.string().optional(),
  confirmation: z.string().optional(), request_id: z.string().optional(),
  output: z.object({
    shape: z.array(z.number()), elapsed_ms: z.number(), min: z.number(), max: z.number(),
    first: z.array(z.number()).length(7),
  }).optional(),
});
export type VlaInventory = z.infer<typeof inventory>;
export type VlaOutput = NonNullable<z.infer<typeof result>["output"]>;
export type VlaAction = "load" | "unload" | "infer" | "preflight" | "execute";

export function vlaClient(device: string) {
  const host = device === "agilex.piper-x" ? "orin" : device === "agilex.piper-x-thor" ? "thor" : null;
  if (!host) throw new Error("此设备没有 VLA 推理主机。");
  async function call(body?: object) {
    const url = (import.meta.env.VITE_API_BASE ?? "").replace(/\/$/, "") + "/_studio-lan/vla/" + host;
    try {
      const data = await httpRequest<Record<string, unknown> | null>(url, {
        method: body ? "POST" : "GET",
        headers: body ? { "X-Studio-VLA": device } : {},
        body,
      });
      if (!data) throw new HttpError("未接入推理主机，请在局域网 Studio 中检查配置。", 502);
      return data;
    } catch (error) {
      if (error instanceof HttpError && error.data && typeof error.data === "object" &&
          typeof (error.data as { detail?: unknown }).detail === "string") {
        throw new Error((error.data as { detail: string }).detail);
      }
      throw new Error("未接入推理主机，请在局域网 Studio 中检查配置。");
    }
  }
  return {
    label: host === "thor" ? "Thor · ums-piper" : "Orin · ti5robot",
    async list() {
      const data = inventory.parse(await call());
      if (data.host !== host || data.device_id !== device) throw new Error("主机与设备不匹配，已阻止操作。");
      return data;
    },
    async send(action: VlaAction, model_id: string, task?: string, confirmation?: string, manual_idle?: boolean) {
      const parsed = result.parse(await call({ action, model_id, task, confirmation, manual_idle }));
      if (!parsed.ok) throw new Error(parsed.detail || "推理主机拒绝了本次请求。");
      return parsed;
    },
  };
}
