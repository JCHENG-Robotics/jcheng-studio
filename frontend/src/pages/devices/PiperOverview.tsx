import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, ApiError } from "../../api/client";
import type { CaptureStatus, DeviceEntry } from "../../api/types";
import { Card, KeyValue, StatusChip } from "../../components/ui";
import { useDeviceCatalog } from "../../devices/DeviceCatalog";
import { DeviceStatusChip } from "../../devices/ui";

const CAMERAS = [
  { id: "top", label: "顶部相机（固定基座）" },
  { id: "left_wrist", label: "腕部相机" },
];

export function PiperOverview({ device }: { device: DeviceEntry }) {
  const { catalog } = useDeviceCatalog();
  const [capture, setCapture] = useState<CaptureStatus | null>(null);
  const [captureError, setCaptureError] = useState<string | null>(null);

  const loadCapture = useCallback(async () => {
    try {
      const next = await api.captureStatus();
      setCapture(next);
      setCaptureError(null);
    } catch (caught) {
      setCapture(null);
      setCaptureError(caught instanceof ApiError ? caught.code : "ERROR");
    }
  }, []);

  useEffect(() => {
    void loadCapture();
    const timer = window.setInterval(() => void loadCapture(), 5000);
    return () => window.clearInterval(timer);
  }, [loadCapture]);

  const connected = Boolean(capture?.connected);
  const serviceDown = captureError !== null;
  const captureTone = connected ? "ok" : serviceDown ? "neutral" : "warning";
  const captureLabel = connected
    ? "采集设备已连接"
    : serviceDown
      ? "采集服务不可用"
      : "采集服务已连接 · 设备未连接";

  return (
    <div className="page">
      <Card title="接入状态" subtitle="Studio 只通过 HTTP/WS 读取；不打开 CAN 设备">
        <div className="kv-list">
          <KeyValue label="绑定">
            <DeviceStatusChip
              status={device.binding.status}
              detail={device.binding.detail}
            />
          </KeyValue>
          <KeyValue label="传输">只读 /v1（HTTP）；无 DDS、无 CAN、无厂商 SDK</KeyValue>
          <KeyValue label="本后端">ARMPI_DEVICE={catalog?.active_device_id ?? "—"}</KeyValue>
          <KeyValue label="本工作区">{device.active ? "已绑定" : "未绑定（档案视图）"}</KeyValue>
          <KeyValue label="运行时权威">jcheng-system 的 per-robot robot-profile v2</KeyValue>
        </div>
        <p className="footnote">{device.binding.note}</p>
      </Card>

      <Card
        title="相机实时画面"
        subtitle="顶部相机与腕部相机是采集与回放的同一路画面；Studio 只做 HTTP 转发。"
        actions={
          <>
            <StatusChip
              tone={captureTone}
              label={captureLabel}
              detail={captureError ?? undefined}
            />
            <Link className="link-button" to={`/devices/${device.id}/teach`}>
              进入示教采集 →
            </Link>
          </>
        }
      >
        <div className="capture-grid">
          {CAMERAS.map((camera) => (
            <figure className="capture-figure" key={camera.id}>
              {connected ? (
                <img
                  className="capture-camera"
                  src={api.captureStreamUrl(camera.id)}
                  alt={camera.label}
                />
              ) : (
                <div className="capture-camera capture-camera-empty">
                  {serviceDown ? "采集服务未运行或不可达" : "采集设备未连接"}
                </div>
              )}
              <figcaption>{camera.label}</figcaption>
            </figure>
          ))}
        </div>
        {!connected && (
          <p className="hint">
            {serviceDown
              ? "启动 Orin 上的采集服务并把 8081 端口转发到本机（或设置 JCHENG_CAPTURE_URL）后，这里会显示实时画面。"
              : "在示教采集页连接采集设备后，这里会显示实时画面。"}
          </p>
        )}
      </Card>

      <div className="banner banner-fault">
        <strong>PiPER X 无抱闸。</strong>
        <span>
          快速软件停止会让关节进入阻尼模式，臂可能缓降；Studio 不是急停，也不替代物理断电。
          任何实机动作仍需逐次、显式的操作员授权。
        </span>
      </div>
    </div>
  );
}
