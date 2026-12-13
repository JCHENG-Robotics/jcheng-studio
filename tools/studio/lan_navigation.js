// Installed only in the LAN Studio shell by the deployment.
document.documentElement.dataset.studioSharedReview = "1";

const reviewViews = new Set([
  "home", "catalog", "mine", "pool", "dispatch", "approvals", "history", "accounts", "training", "exports", "frames",
]);

function openReviewFromStudio() {
  const local = window.location.port === "18806" && window.location.hostname === "127.0.0.1";
  if (!local && !window.location.hash && window.location.pathname === "/") {
    window.location.replace("/review-workbench/shared.html");
    return;
  }
  const route = new URL(window.location.hash.slice(1) || window.location.pathname, window.location.origin);
  if (route.pathname !== "/data-review" || route.searchParams.has("batch")) return;
  const requested = route.searchParams.get("view");
  const destination = local
    ? new URL("http://127.0.0.1:4178/review-workbench/shared.html")
    : new URL("/review-workbench/shared.html", window.location.origin);
  destination.searchParams.set("view", local
    ? (requested === "settings" || requested === "training" ? requested : "database")
    : (requested === "database" ? "catalog" : reviewViews.has(requested) ? requested : "mine"));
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
