import { lazy, Suspense, useState } from "react";
import { Navigate, Route, Routes, useLocation, useSearchParams } from "react-router-dom";
import { integrated } from "./workbenchNavigation";
import { AppShell } from "./components/AppShell";
import { AuthGate, useAuth } from "./components/AuthGate";
import { DeviceCatalogProvider } from "./devices/DeviceCatalog";
import { useRobotStream } from "./hooks/useRobotStream";
import { DevicePicker } from "./pages/devices/DevicePicker";
import { DeviceSurface } from "./pages/devices/DeviceSurface";
import { DeviceWorkspace } from "./pages/devices/DeviceWorkspace";

import type { QcSnapshot } from "./features/dataset-qc/model";

const ReviewWorkspace = lazy(() => import("./pages/ReviewWorkspace"));
const DataReview = lazy(() => import("./pages/DataReview").then(({ DataReview }) => ({ default: DataReview })));
const CkwReview = lazy(() => import("./pages/CkwReview").then(({ CkwReview }) => ({ default: CkwReview })));
const DataCapture = lazy(() => import("./pages/DataCapture").then(({ DataCapture }) => ({ default: DataCapture })));

const ARMPI = "hiwonder.armpi-ultra";

function LegacyDataAnalysis() {
  const [search] = useSearchParams();
  return <Navigate to={search.get("view") === "collection" ? "/capture-workbench" : "/data-review"} replace />;
}

function RobotStream() {
  useRobotStream();
  return null;
}

function StudioRoutes() {
  const { actor } = useAuth();
  const [reviewSnapshot, setReviewSnapshot] = useState<QcSnapshot>();
  return (
    <DeviceCatalogProvider>
      {actor?.role !== "collector" && <RobotStream />}
      <Routes>
        <Route path="data-review" element={
          <Suspense fallback={<p className="page-loading" role="status">正在加载数据审查工作台…</p>}>
            <DataReview snapshot={reviewSnapshot} onSnapshotChange={setReviewSnapshot} />
          </Suspense>
        } />
        <Route path="data-review/ckw" element={
          <Suspense fallback={<p className="page-loading" role="status">正在加载本机回合…</p>}>
            <CkwReview />
          </Suspense>
        } />
        <Route path="capture-workbench" element={
          <Suspense fallback={<p className="page-loading" role="status">正在加载数据采集工作台…</p>}>
            <DataCapture />
          </Suspense>
        } />
        <Route path="data-analysis" element={<LegacyDataAnalysis />} />
        <Route path="data-collection" element={<Navigate to="/data-review" replace />} />
        <Route element={<AppShell />}>
          <Route index element={<DevicePicker />} />
          <Route path="devices/:deviceId" element={<DeviceWorkspace />}>
            <Route index element={<DeviceSurface />} />
            <Route path=":surface" element={<DeviceSurface />} />
          </Route>

          {/* Legacy console links keep working; the device-first route is canonical. */}
          <Route
            path="capabilities"
            element={<Navigate to={`/devices/${ARMPI}/capabilities`} replace />}
          />
          <Route
            path="joints"
            element={<Navigate to={`/devices/${ARMPI}/joints`} replace />}
          />
          <Route
            path="teleop"
            element={<Navigate to={`/devices/${ARMPI}/teleop`} replace />}
          />
          <Route
            path="task"
            element={<Navigate to={`/devices/${ARMPI}/task`} replace />}
          />
          <Route
            path="diagnostics"
            element={<Navigate to={`/devices/${ARMPI}/diagnostics`} replace />}
          />
          <Route
            path="trajectory"
            element={<Navigate to={`/devices/${ARMPI}/trajectory`} replace />}
          />
          <Route
            path="experiments"
            element={<Navigate to={`/devices/${ARMPI}/experiments`} replace />}
          />
          <Route
            path="visual"
            element={<Navigate to={`/devices/${ARMPI}/visual`} replace />}
          />
          <Route
            path="events"
            element={<Navigate to={`/devices/${ARMPI}/events`} replace />}
          />
          <Route
            path="settings"
            element={<Navigate to={`/devices/${ARMPI}/settings`} replace />}
          />

          <Route path="*" element={<Navigate to="/" replace />} />
        </Route>
      </Routes>
    </DeviceCatalogProvider>
  );
}

function WorkspaceRoutes() {
  const location = useLocation();
  const { actor } = useAuth();
  if (actor && actor.role !== "manager" && (
    location.pathname !== "/data-review" || new URLSearchParams(location.search).has("batch")
  )) {
    const capture = ["/capture-workbench", "/data-review/ckw", "/data-review"].includes(location.pathname);
    if (actor.role !== "collector" || !capture) return <Navigate to="/data-review?view=home" replace />;
  }
  if (integrated() && location.pathname === "/data-review" && !new URLSearchParams(location.search).has("batch")) {
    return <Suspense fallback={<p role="status">正在加载工作区…</p>}>
      <ReviewWorkspace search={location.search} />
    </Suspense>;
  }
  return <StudioRoutes />;
}

export default function App() {
  return (
    <AuthGate>
      <WorkspaceRoutes />
    </AuthGate>
  );
}
