import { lazy, Suspense, useState } from "react";
import { Navigate, Route, Routes, useLocation } from "react-router-dom";
import { integrated } from "./workbenchNavigation";
import { AppShell } from "./components/AppShell";
import { ErrorBoundary } from "./components/ErrorBoundary";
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

function RobotStream() {
  useRobotStream();
  return null;
}

function StudioRoutes() {
  const { actor } = useAuth();
  const { search } = useLocation();
  const [reviewSnapshot, setReviewSnapshot] = useState<QcSnapshot>();
  return (
    <DeviceCatalogProvider>
      {actor?.role !== "collector" && <RobotStream />}
      <ErrorBoundary title="Studio 页面渲染失败">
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
            element={<Navigate to={`/devices/${ARMPI}/task${search}`} replace />}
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
      </ErrorBoundary>
    </DeviceCatalogProvider>
  );
}

function WorkspaceRoutes() {
  const location = useLocation();
  const { actor } = useAuth();
  const query = new URLSearchParams(location.search);
  const path = location.pathname.replace(/\/+$/, "");
  // Resolve old fragments before applying role checks to the destination.
  const reviewAlias = ["/data-analysis", "/dataset-qc", "/review-workbench", "/review-workbench/shared.html",
    "/review-workbench/index.html", "/qc-preview.html", "/shared.html"].includes(path);
  if (["/data-collection", "/capture-preview.html", "/review-workbench/capture-preview.html"].includes(path) ||
      ((reviewAlias || path === "/data-review") && (query.get("view") || query.get("tab")) === "collection")) {
    query.delete("view");
    query.delete("tab");
    return <Navigate to={{ pathname: "/capture-workbench", search: query.toString() }} replace />;
  }
  if (reviewAlias) return <Navigate to={{ pathname: "/data-review", search: location.search }} replace />;
  if (actor && actor.role !== "manager" && (
    path !== "/data-review" || query.has("batch")
  )) {
    const capture = ["/capture-workbench", "/data-review/ckw", "/data-review"].includes(path) && query.get("batch") !== "task-f";
    if (actor.role !== "collector" || !capture) return <Navigate to="/data-review?view=home" replace />;
  }
  if (integrated() && path === "/data-review" && !query.has("batch")) {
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
