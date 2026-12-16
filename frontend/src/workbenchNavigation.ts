// The LAN entry and loopback-only review process use different URL roots.
export const integrated = () => typeof document !== "undefined" &&
  document.documentElement.hasAttribute("data-studio-integrated");

export const captureKey = "studio.capture-target";
export function targetForDevice(id?: string): string | undefined {
  switch (id) {
    case "agilex.piper-x-thor": return "thor";
    case "agilex.piper-x": return "orin-ti5robot";
    case "agilex.piper-x-dexhand021s": return "orin-ckw";
    case "rokae.ar5": return "titan-agx";
    default: return undefined;
  }
}

export function capturePath(target?: string | null) {
  return target ? "/capture-workbench?" + new URLSearchParams({ target }) : "/capture-workbench";
}

export function reviewView(query: URLSearchParams) {
  const view = query.get("view") || query.get("tab");
  if (view === "database") return "catalog";
  if (view === "settings") return "delivery";
  return view || (query.has("task") ? "pool" : query.has("gallery") ? "catalog" : "mine");
}

export function reviewHref(view: string, params: Record<string, string> = {}) {
  const query = new URLSearchParams({ view, ...params });
  return (integrated() ? "/#/data-review?" : "./shared.html?") + query;
}

export function sharedApi() {
  return integrated() ? "/review-workbench/api/shared-qc/" : "./api/shared-qc/";
}
