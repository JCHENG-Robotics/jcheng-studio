import { useAuth } from "../components/AuthGate";
import { useEffect, useState, type ChangeEvent } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { integrated } from "../workbenchNavigation";
import { BatchDestination } from "../features/dataset-qc/CaptureBatches";
import { QcWorkspace } from "../features/dataset-qc/QcWorkspace";
import { snapshotSchema, type QcSnapshot } from "../features/dataset-qc/model";

export function DataReview({ snapshot, onSnapshotChange }: {
  snapshot?: QcSnapshot;
  onSnapshotChange: (snapshot: QcSnapshot) => void;
}) {
  const [error, setError] = useState("");
  const collector = useAuth().actor?.role === "collector";
  const back = collector ? "/data-review?view=batches" : "/data-review?view=catalog";
  const label = collector ? "返回采集批次" : "返回数据总库";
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
      .then((data) => {
        const parsed = snapshotSchema.parse(data);
        if (parsed.dataset.id !== batch) throw new Error("batch");
        if (!request.signal.aborted) setThor(parsed);
      })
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
  const localImport = batch === "task-f" && !collector;
  if (localImport && !snapshot) return <main className="qc-main">
    <h1>Task F · 导入质检快照</h1>
    <p>选择本地 JSON 文件进行只读回放。快照不会写入共享总库或创建审核任务。</p>
    <input aria-label="导入质检快照" type="file" accept="application/json,.json" onChange={event => void importSnapshot(event)} />
    {error && <p className="qc-alert" role="alert">{error}</p>}
    <Link to={back}>{label}</Link>
  </main>;
  if (search.has("batch") && !showThor && !localImport) return <main className="qc-main">
    <p role="alert">无法识别此采集批次。请核对批次编号。</p>
    <Link to={back}>{label}</Link>
  </main>;
  if (showThor && thor?.dataset.id !== batch) return <main>
    <Link to={back}>{label}</Link>
    <p role="status">{thorError || "正在读取 Thor 批次…"}</p>
  </main>;
  const source = showThor ? thor : snapshot;
  const initialEpisode = (showThor || localImport) && source?.episodes.some((episode) => episode.id === requestedEpisode)
    ? requestedEpisode : undefined;
  if ((showThor || localImport) && episodeParam !== null && initialEpisode === undefined) return <main className="qc-main">
    <p role="alert">该批次没有指定的回合。</p>
    <Link to={`/data-review?batch=${batch}`}>返回该批次</Link>
  </main>;
  const archive = integrated() && (showThor || localImport);
  if (!source) return <main className="qc-main">
    <h1>数据质检</h1>
    <p role="status">尚未选择质检快照或批次。请从数据总库进入，或导入本地质检快照。</p>
    {error && <p className="qc-alert" role="alert">{error}</p>}
    <label className="qc-button qc-import-snapshot">导入快照
      <input aria-label="导入质检快照" type="file" accept="application/json,.json" onChange={(event) => void importSnapshot(event)} />
    </label>
    <Link to={back}>{label}</Link>
  </main>;
  return <QcWorkspace archive={archive} snapshot={source} homeTo="/" initialEpisode={initialEpisode}
    initialPage={archive || initialEpisode !== undefined ? "episodes" : (search.get("tab") === "database" || search.get("view") === "catalog") ? "database" : undefined}
    captureLink={<>
      {(showThor || localImport) && <Link className="qc-button" to={back}>{label}</Link>}
      <Link className="qc-button" to="/data-review/ckw">本机 ckw 回合审核</Link>
      <Link className="qc-button" to={showThor ? "/capture-workbench?target=thor" : "/capture-workbench"}>数据采集工作台</Link>
    </>}
    headerExtra={<>
      {!showThor && <label className="qc-button qc-import-snapshot">导入快照
        <input aria-label="导入质检快照" type="file" accept="application/json,.json" onChange={(event)=>void importSnapshot(event)}/>
      </label>}
      {!collector && <Link className="qc-button" to="/">设备选择</Link>}
    </>}
    banner={archive && showThor && thor ? <BatchDestination batch={thor.dataset.id} revision={thor.dataset.revision} /> : error ? <p className="qc-alert" role="alert">{error}</p> : null}
  />;
}
