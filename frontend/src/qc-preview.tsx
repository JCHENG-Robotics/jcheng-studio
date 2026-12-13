import { WorkbenchSidebar, workbenchGroups, workbenchHref, type WorkbenchDestination } from "./components/WorkbenchSidebar";
import { useEffect, useState } from "react";
import { Icon } from "./features/dataset-qc/Icons";
import { SharedReview, sharedPages, type SharedPage } from "./features/dataset-qc/SharedReview";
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

type WorkbenchPage = SharedPage | "home";

function SharedReviewEntry() {
  const [search, setSearch] = useState(() => window.location.search);
  useEffect(() => {
    const sync = () => setSearch(window.location.search);
    window.addEventListener("studio-dataset-change", sync);
    return () => window.removeEventListener("studio-dataset-change", sync);
  }, []);
  const requested = new URLSearchParams(search);
  const view = requested.get("view");
  const page: WorkbenchPage = sharedPages.find(item => item.id === view)?.id ?? "home";
  const href = (target: WorkbenchDestination) => workbenchHref(target, requested);
  const current = workbenchGroups.flatMap(group => group.pages).find(item => item.id === page);
  return <div className="qc-lan-shell">
    <a className="qc-lan-skip" href="#studio-web-main">跳到工作区内容</a>
    <WorkbenchSidebar page={page} href={href} />
    <main id="studio-web-main" className={page === "home" ? "qc-lan-main qc-overview" : "qc-lan-main"}>
      <header className="qc-lan-header"><h1>{page === "home" ? "工作区总览" : current?.label}</h1>
      </header>
      {page === "home" ? <div className="qc-area-directory">
        {workbenchGroups.map(group => <section className="qc-area" key={group.label}>
          <div className="qc-area-heading">
            <h2>{group.label}</h2>
            <p>{group.description}</p>
          </div>
          <ul>{group.pages.map(item => <li key={item.id}>
            <a href={href(item.id)}><Icon name={item.icon} /><span>{item.label}</span><Icon name="chevron" size={15} /></a>
          </li>)}</ul>
        </section>)}
      </div> : <SharedReview page={page} standalone />}
    </main>
  </div>;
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
