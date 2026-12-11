import { Link } from "react-router-dom";
import { useDeviceCatalog } from "../devices/DeviceCatalog";
import { CaptureConsole } from "../features/dataset-qc/CaptureConsole";
import { CollectionWorkspace } from "../features/dataset-qc/CollectionWorkspace";
import { OrinCaptureSession } from "./OrinCaptureSession";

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

export function DataCapture() {
  return <CollectionWorkspace live={<CollectionLive />}>
    <Link className="qc-button" to="/">设备选择</Link>
    <Link className="qc-button" to="/data-review">数据审查工作台</Link>
  </CollectionWorkspace>;
}
