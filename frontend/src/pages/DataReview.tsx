import { useEffect, useState, type ChangeEvent } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { QcWorkspace } from "../features/dataset-qc/QcWorkspace";
import { sampleSnapshot } from "../features/dataset-qc/fixture";
import { snapshotSchema, type QcSnapshot } from "../features/dataset-qc/model";

export function DataReview({ snapshot = sampleSnapshot, onSnapshotChange }: {
  snapshot?: QcSnapshot;
  onSnapshotChange: (snapshot: QcSnapshot) => void;
}) {
  const [error, setError] = useState("");
  const [search] = useSearchParams();
  const batch = search.get("batch");
  const episodeParam = search.get("episode");
  const requestedEpisode = episodeParam && /^\d+$/.test(episodeParam) ? Number(episodeParam) : undefined;
  const showThor = !!batch && /^(thor-tray-20261212|thor-piper_[0-9]{8}_[0-9]{6})$/.test(batch);
  const [thor, setThor] = useState<QcSnapshot>();
  const [thorError, setThorError] = useState("");
  useEffect(() => {
    if (!showThor) return;
    const request = new AbortController();
    setThorError("");
    fetch(`/_studio-lan/thor-datasets/${batch}.json`, { signal: request.signal })
      .then((response) => {
        if (!response.ok) throw new Error("batch");
        return response.json();
      })
      .then((data) => setThor(snapshotSchema.parse(data)))
      .catch(() => {
        if (!request.signal.aborted) setThorError("无法加载 Thor 批次。刚转换的批次请等入库后刷新。");
      });
    return () => request.abort();
  }, [showThor, batch]);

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
  if (showThor && thor?.dataset.id !== batch) return <main>
    <Link to="/data-review">返回数据审查工作台</Link>
    <p role="status">{thorError || "正在读取 Thor 批次…"}</p>
  </main>;
  const initialEpisode = showThor && thor?.episodes.some((episode) => episode.id === requestedEpisode)
    ? requestedEpisode : undefined;
  return <QcWorkspace snapshot={showThor && thor ? thor : snapshot} homeTo="/" initialEpisode={initialEpisode}
    initialPage={initialEpisode !== undefined ? "episodes" : search.get("tab") === "database" ? "database" : undefined}
    captureLink={<>
      {showThor && <Link className="qc-button" to="/data-review?tab=database">返回数据总库</Link>}
      <Link className="qc-button" to="/data-review/ckw">本机 ckw 回合审核</Link>
      <Link className="qc-button" to="/capture-workbench">数据采集工作台</Link>
    </>}
    headerExtra={<>
      {!showThor && <label className="qc-button qc-import-snapshot">导入快照
        <input aria-label="导入质检快照" type="file" accept="application/json,.json" onChange={(event)=>void importSnapshot(event)}/>
      </label>}
      <Link className="qc-button" to="/">设备选择</Link>
    </>}
    banner={error ? <p className="qc-alert" role="alert">{error}</p> : null}
  />;
}
