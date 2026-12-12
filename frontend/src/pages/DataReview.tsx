import { useEffect, useState, type ChangeEvent } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { QcWorkspace } from "../features/dataset-qc/QcWorkspace";
import { sampleSnapshot } from "../features/dataset-qc/fixture";
import { snapshotSchema, type QcSnapshot } from "../features/dataset-qc/model";

export function DataReview({ snapshot = sampleSnapshot, onSnapshotChange }: {
  snapshot?: QcSnapshot;
  onSnapshotChange: (snapshot: QcSnapshot) => void;
}) {
  const [search] = useSearchParams();
  const override = import.meta.env.VITE_STUDIO_LIVE_REVIEW;
  const [localReview, setLocalReview] = useState<string | null>(null);
  useEffect(() => {
    if (override) return;
    const controller = new AbortController();
    fetch("/api/router/review-workbench", { signal: controller.signal })
      .then(async (response) => {
        if (response.ok) return response.json();
        // Older resident services expose only the mounted review API.
        if (response.status !== 404) return null;
        const live = await fetch("/review-workbench/api/review-capabilities", { signal: controller.signal });
        return live.ok && live.headers.get("content-type")?.includes("application/json")
          ? { href: "/review-workbench/" } : null;
      })
      .then((config) => {
        if (config?.href === "/review-workbench/") setLocalReview(config.href);
      })
      .catch(() => {});
    return () => controller.abort();
  }, [override]);
  const destination = override || localReview;
  const view = search.get("view");
  const target = destination ? new URL(destination, window.location.origin) : undefined;
  if (target && view === "settings") target.searchParams.set("view", "settings");
  const href = target?.href;
  useEffect(() => {
    if (href) window.location.replace(href);
  }, [href]);
  const [error, setError] = useState("");
  async function importSnapshot(event: ChangeEvent<HTMLInputElement>) {
    const input = event.currentTarget;
    const file = input.files?.[0];
    input.value = "";
    if (!file) return;
    try {
      if (file.size > 8 * 1024 * 1024) throw new Error("snapshot");
      onSnapshotChange(snapshotSchema.parse(JSON.parse(await file.text())));
      setError("");
    } catch {
      setError("无法读取质检快照。请选择兼容的 JSON 文件。");
    }
  }
  if (href) return <main className="page-loading"><a href={href}>打开数据审查工作台</a></main>;
  return <QcWorkspace snapshot={snapshot} homeTo="/"
    captureLink={<Link className="qc-button" to="/capture-workbench">数据采集工作台</Link>}
    headerExtra={<>
      <label className="qc-button qc-import-snapshot">导入快照
        <input aria-label="导入质检快照" type="file" accept="application/json,.json" onChange={(event)=>void importSnapshot(event)}/>
      </label>
      <Link className="qc-button" to="/">设备选择</Link>
    </>}
    banner={error ? <p className="qc-alert" role="alert">{error}</p> : null}
  />;
}
