import { createRoot } from "react-dom/client";
import { CollectionWorkspace } from "./features/dataset-qc/CollectionWorkspace";
import { PCP_CAPTURE_PROFILE } from "./features/dataset-qc/pcpCapture";

const container = document.getElementById("root")!;
createRoot(container).render(
  <CollectionWorkspace initialPcp={new URLSearchParams(window.location.search).get("profile") === PCP_CAPTURE_PROFILE}>
    <a className="qc-button" href={container.dataset.reviewHref}>数据审查工作台</a>
  </CollectionWorkspace>,
);
