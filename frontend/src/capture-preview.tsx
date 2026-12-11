import { createRoot } from "react-dom/client";
import { CollectionWorkspace } from "./features/dataset-qc/CollectionWorkspace";

const container = document.getElementById("root")!;
createRoot(container).render(
  <CollectionWorkspace homeHref={window.location.pathname.startsWith("/review-workbench/") ? import.meta.env.VITE_STUDIO_HOME_URL ?? "/" : undefined}>
    <a className="qc-button" href={container.dataset.reviewHref}>数据审查工作台</a>
  </CollectionWorkspace>,
);
