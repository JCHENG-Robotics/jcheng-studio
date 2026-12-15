if (typeof crypto.randomUUID !== "function") {
  Object.defineProperty(crypto, "randomUUID", {
    value() {
      const bytes = crypto.getRandomValues(new Uint8Array(16));
      bytes[6] = (bytes[6] & 0x0f) | 0x40;
      bytes[8] = (bytes[8] & 0x3f) | 0x80;
      const hex = Array.from(bytes, (byte) => byte.toString(16).padStart(2, "0")).join("");
      return [hex.slice(0, 8), hex.slice(8, 12), hex.slice(12, 16),
        hex.slice(16, 20), hex.slice(20)].join("-");
    },
  });
}

;(() => {
// Installed only in the LAN Studio shell by the deployment.
document.documentElement.dataset.studioSharedReview = "1";

// Only the direct loopback entry needs the separate review process.
if (window.location.hostname !== "127.0.0.1") {
  document.documentElement.dataset.studioIntegrated = "1";
  if (!window.location.hash) {
    const { pathname, search } = window.location;
    const entry = pathname === "/" ? "/data-review?view=home" : pathname + search;
    window.history.replaceState(window.history.state, "", "/#" + entry);
  }
  return;
}

const reviewViews = new Set([
  "home", "catalog", "mine", "pool", "dispatch", "approvals", "history", "accounts", "training", "exports", "frames",
]);

function openReviewFromStudio() {
  const route = new URL(window.location.hash.slice(1) || window.location.pathname, window.location.origin);
  if (route.pathname !== "/data-review" || route.searchParams.has("batch")) return;
  const requested = route.searchParams.get("view") || route.searchParams.get("tab");
  const settings = requested === "settings";
  const destination = new URL(settings ? "http://127.0.0.1:4178/review-workbench/" : "http://127.0.0.1:4178/review-workbench/shared.html");
  destination.searchParams.set("view", settings ? "settings" : requested === "database" || !requested
    ? "catalog" : reviewViews.has(requested) ? requested : "mine");
  const dataset = route.searchParams.get("dataset");
  if (dataset) destination.searchParams.set("dataset", dataset);
  window.location.replace(destination.href);
}

window.addEventListener("hashchange", openReviewFromStudio);
window.addEventListener("popstate", openReviewFromStudio);
document.addEventListener("click", (event) => {
  const link = event.target instanceof Element && event.target.closest("a[href]");
  if (link instanceof HTMLAnchorElement && link.hash.startsWith("#/data-review")) {
    window.setTimeout(openReviewFromStudio, 0);
  }
}, true);
openReviewFromStudio();

})();
