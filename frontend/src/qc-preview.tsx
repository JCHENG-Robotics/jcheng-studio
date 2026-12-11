import { createRoot } from "react-dom/client";
import { QcWorkspace } from "./features/dataset-qc/QcWorkspace";
import { sampleSnapshot } from "./features/dataset-qc/fixture";
import { snapshotSchema } from "./features/dataset-qc/model";

function loadSnapshot() {
  const embedded = document.getElementById("qc-snapshot");
  if (!embedded) return sampleSnapshot;
  return snapshotSchema.parse(JSON.parse(embedded.textContent ?? ""));
}

const root = createRoot(document.getElementById("root")!);
try {
  const view = new URLSearchParams(window.location.search).get("view");
  root.render(<QcWorkspace snapshot={loadSnapshot()} initialPage={view === "collection" ? "collection" : "overview"} />);
} catch {
  root.render(
    <main style={{ maxWidth: 560, margin: "12vh auto", padding: 24, fontFamily: "system-ui" }}>
      <h1>无法加载质检快照</h1>
      <p>快照格式无效或文件不完整。请重新生成页面后再打开。</p>
    </main>,
  );
}
