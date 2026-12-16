import { lazy, Suspense, type ComponentType } from "react";
import { Link, Navigate, useLocation, useParams } from "react-router-dom";
import { useDevice } from "../../devices/DeviceCatalog";
import { TitanAgxMonitor } from "./TitanAgxMonitor";
import { TitanAgxControl } from "./TitanAgxControl";
import { TitanAgxOverview } from "./TitanAgxOverview";
import { TitanAgxProfile } from "./TitanAgxProfile";
import { PiperDiagnostics } from "./PiperDiagnostics";
import { PiperExecute } from "./PiperExecute";
import { PiperDexHandWorkstation } from "./PiperDexHandWorkstation";
import { PiperJoints } from "./PiperJoints";
import { PiperOverview } from "./PiperOverview";
import { PiperPlanned } from "./PiperPlanned";
import { PiperProfile } from "./PiperProfile";

const VlaWorkspace = lazy(() => import("./VlaWorkspace"));
const ThorWorkspace = lazy(() => import("./ThorWorkspace"));
// Device surfaces are route-split: the picker no longer ships every console
// page (and the retired motion pages) in its initial bundle.
const lazyNamed = <T extends string>(loader: () => Promise<Record<T, ComponentType>>, name: T) =>
  lazy(() => loader().then((module) => ({ default: module[name] })));
const CapabilitiesPage = lazyNamed(() => import("../Capabilities"), "CapabilitiesPage");
const Dashboard = lazyNamed(() => import("../Dashboard"), "Dashboard");
const DiagnosticsPage = lazyNamed(() => import("../Diagnostics"), "DiagnosticsPage");
const EventTimeline = lazyNamed(() => import("../EventTimeline"), "EventTimeline");
const ExperimentLab = lazyNamed(() => import("../ExperimentLab"), "ExperimentLab");
const JointControl = lazyNamed(() => import("../JointControl"), "JointControl");
const SettingsPage = lazyNamed(() => import("../Settings"), "SettingsPage");
const TaskTakeover = lazyNamed(() => import("../TaskTakeover"), "TaskTakeover");
const TeleopPanel = lazyNamed(() => import("../Teleop"), "TeleopPanel");
const TrajectoryInspector = lazyNamed(() => import("../TrajectoryInspector"), "TrajectoryInspector");
const VisualWorkbench = lazyNamed(() => import("../VisualWorkbench"), "VisualWorkbench");

const ARMPI_SURFACES: Record<string, ComponentType> = {
  overview: Dashboard,
  capabilities: CapabilitiesPage,
  joints: JointControl,
  teleop: TeleopPanel,
  task: TaskTakeover,
  diagnostics: DiagnosticsPage,
  trajectory: TrajectoryInspector,
  experiments: ExperimentLab,
  visual: VisualWorkbench,
  events: EventTimeline,
  settings: SettingsPage,
};

export function DeviceSurface() {
  const { deviceId, surface } = useParams<{
    deviceId: string;
    surface?: string;
  }>();
  const device = useDevice(deviceId);
  const location = useLocation();

  if (!device) {
    return null;
  }

  const route = surface ?? "";
  if (device.id === "rokae.ar5" && route === "capture") {
    return <Navigate to="/capture-workbench?target=titan-agx" replace />;
  }
  if (device.id === "agilex.piper-x" && route === "teach") {
    return <Navigate to={`/devices/${device.id}`} replace />;
  }
  // The replay surface merged into the joints page on 2026-11-30. Keep old
  // bookmarks working and carry ?trajectory= over to the merged page.
  if (device.id === "agilex.piper-x" && route === "execute") {
    return (
      <Navigate
        to={{ pathname: `/devices/${device.id}/joints`, search: location.search }}
        replace
      />
    );
  }
  const item = device.functions.find((entry) => entry.route === route);
  if (!item) {
    return (
      <div className="page">
        <div className="empty-state">
          <strong>该功能不属于 {device.display_name}</strong>
          <p>
            工作区入口由设备能力决定；路径{" "}
            <span className="mono">/{route}</span> 没有在这个设备上注册。
          </p>
          <Link className="link-button" to={`/devices/${device.id}`}>
            返回 {device.display_name} 总览
          </Link>
        </div>
      </div>
    );
  }

  if (item.id === "vla" && ["agilex.piper-x", "agilex.piper-x-thor"].includes(device.id)) {
    return <Suspense fallback={<p className="page-loading">正在加载 VLA 功能…</p>}>
      <VlaWorkspace key={device.id} device={device} />
    </Suspense>;
  }

  if (device.binding.kind === "thor_monitor") {
    return <Suspense fallback={<p className="page-loading">正在加载 Thor 工作区…</p>}>
      <ThorWorkspace device={device} view={item.id} />
    </Suspense>;
  }

  if (device.id === "agilex.piper-x-dexhand021s"
      && (item.id === "overview" || item.id === "operate" || item.id === "workstation")) {
    // "workstation" is the pre-split function id; keep old links on the overview.
    return <PiperDexHandWorkstation view={item.id === "operate" ? "operate" : "overview"} />;
  }

  if (device.id === "hiwonder.armpi-ultra") {
    const Surface = ARMPI_SURFACES[item.id];
    return Surface ? (
      <Suspense fallback={<p className="page-loading">正在加载 {item.title}…</p>}>
        <Surface />
      </Suspense>
    ) : <UnavailableSurface device={device.display_name} title={item.title} />;
  }

  if (device.id === "agilex.piper-x") {
    switch (item.id) {
      case "overview":
        return <PiperOverview device={device} />;
      case "joints":
        return <PiperJoints device={device} />;
      case "profile":
        return <PiperProfile device={device} />;
      case "diagnostics":
        return <PiperDiagnostics device={device} />;
      case "replay":
        return <PiperPlanned device={device} item={item} />;
      case "execute":
        return <PiperExecute />;
      default:
        return <UnavailableSurface device={device.display_name} title={item.title} />;
    }
  }

  if (device.id === "rokae.ar5") {
    switch (item.id) {
      case "overview":
        return <TitanAgxOverview />;
      case "control":
        return <TitanAgxControl active={device.active} />;
      case "monitor":
        return <TitanAgxMonitor />;
      case "profile":
        return <TitanAgxProfile device={device} />;
      default:
        return <UnavailableSurface device={device.display_name} title={item.title} />;
    }
  }

  return <UnavailableSurface device={device.display_name} title={item.title} />;
}

function UnavailableSurface({
  device,
  title,
}: {
  device: string;
  title: string;
}) {
  return (
    <div className="page">
      <div className="empty-state">
        <strong>{title} 尚未实现</strong>
        <p>{device} 的该功能已在目录中登记，但 Studio 还没有对应页面。</p>
      </div>
    </div>
  );
}
