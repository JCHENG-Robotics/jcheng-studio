import ReviewWorkspace from "./pages/ReviewWorkspace";
import { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import { QcWorkspace } from "./features/dataset-qc/QcWorkspace";
import { sampleSnapshot } from "./features/dataset-qc/fixture";
import { snapshotSchema } from "./features/dataset-qc/model";
import { isSharedMount } from "./qc-preview-mount";

function loadSnapshot() {
  const embedded = document.getElementById("qc-snapshot");
  if (!embedded) return sampleSnapshot;
  return snapshotSchema.parse(JSON.parse(embedded.textContent ?? ""));
}

function SharedReviewEntry() {
  const [search, setSearch] = useState(() => window.location.search);
  useEffect(() => {
    const sync = () => setSearch(window.location.search);
    window.addEventListener("studio-dataset-change", sync);
    return () => window.removeEventListener("studio-dataset-change", sync);
  }, []);
  return <ReviewWorkspace search={search} />;
}

if (isSharedMount(window.location.pathname)) {
  createRoot(document.getElementById("root")!).render(<SharedReviewEntry />);
} else if (new URLSearchParams(window.location.search).get("view") === "collection") {
  window.location.replace("./capture-preview.html");
} else {
  const root = createRoot(document.getElementById("root")!);
  try {
    const view = new URLSearchParams(window.location.search).get("view");
    const reviewPage = window.location.pathname.endsWith(".review.html");
    root.render(<QcWorkspace homeHref={window.location.pathname.startsWith("/review-workbench/") ? "http://127.0.0.1:18806/#/" : undefined} snapshot={loadSnapshot()} sharedReview={window.location.pathname.startsWith("/review-workbench/") && new URLSearchParams(window.location.search).get("mode") !== "offline"} initialPage={view === "settings" ? "settings" : view === "training" ? "training" : reviewPage ? "episodes" : view === "database" ? "database" : "overview"}
      captureLink={reviewPage ? <a className="qc-button" href="./index.html?view=database">返回数据总库</a> :
        <a className="qc-button" href="./capture-preview.html">数据采集工作台</a>} />);
  } catch {
    root.render(
      <main style={{ maxWidth: 560, margin: "12vh auto", padding: 24, fontFamily: "system-ui" }}>
        <h1>无法加载质检快照</h1>
        <p>快照格式无效或文件不完整。请重新生成页面后再打开。</p>
      </main>,
    );
  }
}
