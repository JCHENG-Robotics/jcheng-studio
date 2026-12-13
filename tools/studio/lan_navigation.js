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

const reviewViews = new Set([
  "home", "catalog", "mine", "pool", "dispatch", "approvals", "history", "accounts", "training", "exports", "frames",
]);

function openReviewFromStudio() {
  const local = window.location.hostname === "127.0.0.1";
  if (!local && !window.location.hash && window.location.pathname === "/") {
    window.location.replace("/review-workbench/");
    return;
  }
  const route = new URL(window.location.hash.slice(1) || window.location.pathname, window.location.origin);
  if (route.pathname !== "/data-review" || route.searchParams.has("batch")) return;
  const requested = route.searchParams.get("view");
  const settings = local && requested === "settings";
  const destination = local
    ? new URL(settings ? "http://127.0.0.1:4178/review-workbench/" : "http://127.0.0.1:4178/review-workbench/shared.html")
    : new URL("/review-workbench/", window.location.origin);
  destination.searchParams.set("view", settings ? "settings" : requested === "database" || (local && !requested)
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
