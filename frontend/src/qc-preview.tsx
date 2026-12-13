import { WorkbenchSidebar, workbenchGroups, workbenchHref, type WorkbenchDestination } from "./components/WorkbenchSidebar";
import { useEffect, useState } from "react";
import { Icon, type IconName } from "./features/dataset-qc/Icons";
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

const workflow: Array<{ page: WorkbenchPage | "capture"; name: string; icon: IconName; detail: string }> = [
  { page: "capture", name: "数据采集", icon: "video", detail: "选择采集主机，查看录制状态和已保存回合。" },
  { page: "pool", name: "质检任务", icon: "list", detail: "按数据集认领回合，查看证据并提交审核结论。" },
  { page: "training", name: "训练准入", icon: "shield", detail: "核对许可、采集授权、标定、动作口径与 Learning 报告。" },
  { page: "exports", name: "导出清单", icon: "download", detail: "生成候选或正式训练清单，查看历史导出。" },
];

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
    <main id="studio-web-main" className="qc-lan-main">
      <header className="qc-lan-header"><h1>{page === "home" ? "数据工作台" : current?.label}</h1>
        {page !== "home" && <a href={href("home")}>工作台总览</a>}
      </header>
      {page === "home" ? <section className="qc-panel qc-lan-workflow" aria-labelledby="studio-workflow-title">
        <div className="qc-lan-workflow-head"><h2 id="studio-workflow-title">数据流程</h2><a href={href("catalog")}>浏览数据总库 <Icon name="chevron" size={14}/></a></div>
        {workflow.map(stage => <a className="qc-lan-stage" href={href(stage.page)} key={stage.page}>
          <span className="qc-lan-stage-icon"><Icon name={stage.icon} size={20} /></span>
          <span><strong>{stage.name}</strong><span className="qc-lan-stage-detail">{stage.detail}</span></span>
          <Icon name="chevron" size={17} />
        </a>)}
        <div className="qc-lan-workflow-foot"><a href={href("mine")}>打开我的质检任务</a><a href={href("frames")}>打开帧级诊断</a></div>
      </section> : <SharedReview page={page} standalone />}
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
