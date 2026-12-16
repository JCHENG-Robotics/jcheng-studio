import { afterEach, describe, expect, it, vi } from "vitest";
import { errorMessage, httpRequest } from "./http";

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("httpRequest", () => {
  it("parses JSON and sends object bodies as JSON", async () => {
    const fetchMock = vi.fn(async () =>
      new Response(JSON.stringify({ ok: true }), { status: 200 }),
    );
    vi.stubGlobal("fetch", fetchMock);
    const result = await httpRequest<{ ok: boolean }>("/api/x", {
      method: "POST",
      body: { a: 1 },
    });
    expect(result).toEqual({ ok: true });
    expect(fetchMock).toHaveBeenCalledTimes(1);
    const [url, init] = fetchMock.mock.calls[0] as unknown as [string, RequestInit];
    expect(url).toBe("/api/x");
    expect(init.credentials).toBe("same-origin");
    expect(new Headers(init.headers).get("Content-Type")).toBe("application/json");
    expect(init.body).toBe('{"a":1}');
  });

  it("throws HttpError with structured or detail messages", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () =>
        new Response(JSON.stringify({ error: { code: "X", message: "bad" } }), { status: 409 }),
      ),
    );
    await expect(httpRequest("/api/y")).rejects.toMatchObject({
      name: "HttpError",
      status: 409,
      message: "bad",
    });
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => new Response(JSON.stringify({ detail: "no" }), { status: 401 })),
    );
    await expect(httpRequest("/api/z", { notifyAuth: false })).rejects.toMatchObject({
      status: 401,
      message: "no",
    });
  });

  it("extracts human-readable error text", () => {
    expect(errorMessage({ error: "x" }, 400)).toBe("x");
    expect(errorMessage({ error: { message: "m" } }, 400)).toBe("m");
    expect(errorMessage({ detail: "d" }, 400)).toBe("d");
    expect(errorMessage(null, 503)).toBe("HTTP 503");
  });
});
