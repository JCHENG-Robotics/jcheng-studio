/**
 * Shared JSON HTTP helper for same-origin Studio, LAN and review endpoints.
 *
 * It centralises the conventions the pages previously re-implemented per
 * fetch(): same-origin credentials, no-store caching, JSON body encoding,
 * the structured error envelope (`{error: {message}}` or `{detail}`), and the
 * global 401 event. Callers catch `HttpError` when they need the status or
 * raw body; `error.message` is always human-readable.
 */
export class HttpError extends Error {
  constructor(
    message: string,
    readonly status: number,
    readonly data: unknown = null,
  ) {
    super(message);
    this.name = "HttpError";
  }
}

export interface HttpOptions extends Omit<RequestInit, "body"> {
  /** An object is JSON-encoded; strings/FormData/Blob pass through. */
  body?: unknown;
  /** Dispatch the global studio:auth-required event on 401 (default true). */
  notifyAuth?: boolean;
}

export function errorMessage(data: unknown, status: number): string {
  if (data && typeof data === "object") {
    const record = data as Record<string, unknown>;
    const error = record.error;
    if (typeof error === "string" && error) return error;
    if (
      error &&
      typeof error === "object" &&
      typeof (error as { message?: unknown }).message === "string" &&
      (error as { message: string }).message
    ) {
      return (error as { message: string }).message;
    }
    if (typeof record.detail === "string" && record.detail) return record.detail;
  }
  if (typeof data === "string" && data.trim()) return data;
  return `HTTP ${status}`;
}

export function errorDetail(data: unknown): string | undefined {
  if (data && typeof data === "object") {
    const detail = (data as Record<string, unknown>).detail;
    if (typeof detail === "string" && detail) return detail;
  }
  return undefined;
}

export async function httpRequest<T = unknown>(
  url: string,
  options: HttpOptions = {},
): Promise<T> {
  const { body, notifyAuth = true, headers, ...init } = options;
  const merged = new Headers(headers);
  let payload: BodyInit | undefined;
  if (body !== undefined) {
    const isRaw =
      typeof body === "string" ||
      (typeof FormData !== "undefined" && body instanceof FormData) ||
      (typeof Blob !== "undefined" && body instanceof Blob);
    if (isRaw) {
      payload = body as BodyInit;
    } else {
      payload = JSON.stringify(body);
      if (!merged.has("Content-Type")) merged.set("Content-Type", "application/json");
    }
  }
  const response = await fetch(url, {
    credentials: "same-origin",
    cache: "no-store",
    ...init,
    headers: merged,
    ...(payload !== undefined ? { body: payload } : {}),
  });
  const text = await response.text();
  let data: unknown = null;
  let parsed = false;
  if (text) {
    try {
      data = JSON.parse(text);
      parsed = true;
    } catch {
      data = text;
    }
  }
  if (!response.ok) {
    if (response.status === 401 && notifyAuth && typeof window !== "undefined") {
      window.dispatchEvent(new CustomEvent("studio:auth-required"));
    }
    throw new HttpError(errorMessage(data, response.status), response.status, data);
  }
  if (!parsed && text && typeof data === "string") {
    // Non-JSON success body: return it as text; callers that expect JSON only
    // reach here on malformed upstream responses and will fail their parse.
    return data as unknown as T;
  }
  return data as T;
}
