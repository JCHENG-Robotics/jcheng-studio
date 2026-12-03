import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, ApiError } from "../../api/client";
import type { DeviceEntry, PreviewStatus } from "../../api/types";
import { Card, KeyValue, StatusChip } from "../../components/ui";
import { useDeviceCatalog } from "../../devices/DeviceCatalog";
import { DeviceStatusChip } from "../../devices/ui";

const CAMERAS = [
  { id: "top", label: "顶部相机（固定基座）" },
  { id: "left_wrist", label: "腕部相机" },
];

export function PiperOverview({ device }: { device: DeviceEntry }) {
  const { catalog } = useDeviceCatalog();
  const [preview, setPreview] = useState<PreviewStatus | null>(null);
  const [previewError, setPreviewError] = useState<string | null>(null);

  const loadPreview = useCallback(async () => {
    try {
      const next = await api.previewStatus();
      setPreview(next);
      setPreviewError(null);
    } catch (caught) {
      setPreview(null);
      setPreviewError(caught instanceof ApiError ? caught.code : "ERROR");
    }
  }, []);

  useEffect(() => {
    void loadPreview();
    const timer = window.setInterval(() => void loadPreview(), 5000);
    return () => window.clearInterval(timer);
  }, [loadPreview]);

  const serviceDown = previewError !== null;
  const availableCount = CAMERAS.filter(
    (camera) => preview?.cameras?.[camera.id]?.available,
  ).length;
  const previewTone =
    availableCount > 0 ? "ok" : serviceDown ? "neutral" : "warning";
  const previewLabel =
    availableCount > 0
      ? `实时画面 ${availableCount}/${CAMERAS.length} 路`
      : serviceDown
        ? "预览服务不可用"
        : "没有可用画面";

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
        subtitle="独立预览服务直接出图，不依赖示教采集；Studio 只做 HTTP 转发。"
        actions={
          <>
            <StatusChip
              tone={previewTone}
              label={previewLabel}
              detail={previewError ?? undefined}
            />
            <Link className="link-button" to={`/devices/${device.id}/teach`}>
              进入示教采集 →
            </Link>
          </>
        }
      >
        <div className="capture-grid">
          {CAMERAS.map((camera) => {
            const status = preview?.cameras?.[camera.id];
            const available = Boolean(status?.available);
            return (
              <figure className="capture-figure" key={camera.id}>
                {available ? (
                  <img
                    className="capture-camera"
                    src={api.previewStreamUrl(camera.id)}
                    alt={camera.label}
                  />
                ) : (
                  <div className="capture-camera capture-camera-empty">
                    {serviceDown
                      ? "预览服务未运行或不可达"
                      : status?.error
                        ? status.error
                        : "该相机未接入"}
                  </div>
                )}
                <figcaption>{camera.label}</figcaption>
              </figure>
            );
          })}
        </div>
        {availableCount === 0 && (
          <p className="hint">
            {serviceDown
              ? "启动 Orin 上的独立预览服务并把 8082 端口转发到本机（或设置 JCHENG_CAMERA_PREVIEW_URL）后，这里会显示实时画面。"
              : "预览服务已连接，但相机节点未打开；相机被采集/感知进程独占时会这样。"}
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
