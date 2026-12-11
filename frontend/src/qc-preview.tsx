import { createRoot } from "react-dom/client";
import { QcWorkspace } from "./features/dataset-qc/QcWorkspace";
import { sampleSnapshot } from "./features/dataset-qc/fixture";
import { snapshotSchema } from "./features/dataset-qc/model";

function loadSnapshot() {
  const embedded = document.getElementById("qc-snapshot");
  if (!embedded) return sampleSnapshot;
  return snapshotSchema.parse(JSON.parse(embedded.textContent ?? ""));
}

if (new URLSearchParams(window.location.search).get("view") === "collection") {
  window.location.replace("./capture-preview.html");
} else {
  const root = createRoot(document.getElementById("root")!);
  try {
    const view = new URLSearchParams(window.location.search).get("view");
    const reviewPage = window.location.pathname.endsWith(".review.html");
    root.render(<QcWorkspace homeHref={window.location.pathname.startsWith("/review-workbench/") ? import.meta.env.VITE_STUDIO_HOME_URL ?? "/" : undefined} snapshot={loadSnapshot()} initialPage={view === "settings" ? "settings" : reviewPage ? "episodes" : view === "database" ? "database" : "overview"}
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
