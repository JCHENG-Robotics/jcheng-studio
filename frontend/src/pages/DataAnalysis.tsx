import { useState, type ChangeEvent } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { useDeviceCatalog } from "../devices/DeviceCatalog";
import { CaptureConsole } from "../features/dataset-qc/CaptureConsole";
import { OrinCaptureSession } from "./OrinCaptureSession";
import { QcWorkspace } from "../features/dataset-qc/QcWorkspace";
import { sampleSnapshot } from "../features/dataset-qc/fixture";
import { snapshotSchema, type QcSnapshot } from "../features/dataset-qc/model";

const PIPER = "agilex.piper-x";

function CollectionLive() {
  const { catalog, consoles, loading } = useDeviceCatalog();
  const piper = catalog?.devices.find((device) => device.id === PIPER);
  const configured = consoles ? consoles.consoles.some((item) => item.active && item.device_id === PIPER && item.capture)
    : piper?.binding.status !== "not_configured";
  if (loading && !catalog) return <CaptureConsole heading="正在读取设备目录" />;
  if (!piper?.active || !configured) return <CaptureConsole heading="采集服务未接入当前控制台"
    detail="当前只有 PiPER X 采集控制台可连接 Orin。请在设备选择中切换并配置采集服务。" />;
  return <OrinCaptureSession key={consoles?.context ?? PIPER} />;
}

export function DataAnalysis() {
  const [search] = useSearchParams();
  const [snapshot, setSnapshot] = useState<QcSnapshot>(sampleSnapshot);
  const [error, setError] = useState("");
  async function importSnapshot(event: ChangeEvent<HTMLInputElement>) {
    const input = event.currentTarget;
    const file = input.files?.[0];
    input.value = "";
    if (!file) return;
    try {
      if (file.size > 8 * 1024 * 1024) throw new Error("snapshot");
      setSnapshot(snapshotSchema.parse(JSON.parse(await file.text())));
      setError("");
    } catch {
      setError("无法读取质检快照。请选择兼容的 JSON 文件。");
    }
  }
  return <QcWorkspace snapshot={snapshot} initialPage={search.get("view") === "collection" ? "collection" : "overview"}
    collectionLive={<CollectionLive />}
    headerExtra={<>
      <label className="qc-button qc-import-snapshot">导入快照
        <input aria-label="导入质检快照" type="file" accept="application/json,.json" onChange={(event)=>void importSnapshot(event)}/>
      </label>
      <Link className="qc-button qc-top-secondary" to="/data-collection">Studio 数采目录</Link>
    </>}
    banner={error ? <p className="qc-alert" role="alert">{error}</p> : null}
  />;
}
