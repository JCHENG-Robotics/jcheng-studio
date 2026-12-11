import { lazy, Suspense, useState } from "react";
import { Navigate, Route, Routes, useSearchParams } from "react-router-dom";
import { AppShell } from "./components/AppShell";
import { AuthGate } from "./components/AuthGate";
import { DeviceCatalogProvider } from "./devices/DeviceCatalog";
import { useRobotStream } from "./hooks/useRobotStream";
import { DevicePicker } from "./pages/devices/DevicePicker";
import { DeviceSurface } from "./pages/devices/DeviceSurface";
import { DeviceWorkspace } from "./pages/devices/DeviceWorkspace";
import { DataCollection } from "./pages/DataCollection";

import type { QcSnapshot } from "./features/dataset-qc/model";

const DataReview = lazy(() => import("./pages/DataReview").then(({ DataReview }) => ({ default: DataReview })));
const DataCapture = lazy(() => import("./pages/DataCapture").then(({ DataCapture }) => ({ default: DataCapture })));

const ARMPI = "hiwonder.armpi-ultra";

function LegacyDataAnalysis() {
  const [search] = useSearchParams();
  return <Navigate to={search.get("view") === "collection" ? "/capture-workbench" : "/data-review"} replace />;
}

function StudioRoutes() {
  useRobotStream();
  const [reviewSnapshot, setReviewSnapshot] = useState<QcSnapshot>();
  return (
    <DeviceCatalogProvider>
      <Routes>
        <Route path="data-review" element={
          <Suspense fallback={<p className="page-loading" role="status">正在加载数据审查工作台…</p>}>
            <DataReview snapshot={reviewSnapshot} onSnapshotChange={setReviewSnapshot} />
          </Suspense>
        } />
        <Route path="capture-workbench" element={
          <Suspense fallback={<p className="page-loading" role="status">正在加载数据采集工作台…</p>}>
            <DataCapture />
          </Suspense>
        } />
        <Route path="data-analysis" element={<LegacyDataAnalysis />} />
        <Route element={<AppShell />}>
          <Route index element={<DevicePicker />} />
          <Route path="data-collection" element={<DataCollection />} />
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

export default function App() {
  return (
    <AuthGate>
      <StudioRoutes />
    </AuthGate>
  );
}
