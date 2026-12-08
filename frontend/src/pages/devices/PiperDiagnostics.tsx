import { useState } from "react";
import { api, ApiError } from "../../api/client";
import type { DeviceEntry, GatewayV1Status } from "../../api/types";
import { Button, Card, KeyValue, StatusChip } from "../../components/ui";
import { DeviceStatusChip } from "../../devices/ui";
import { KicEvidence } from "./KicEvidence";

export function PiperDiagnostics({ device }: { device: DeviceEntry }) {
  const [probe, setProbe] = useState<GatewayV1Status | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const runProbe = async () => {
    setBusy(true);
    setError(null);
    try {
      setProbe(await api.gatewayV1Status());
    } catch (caught) {
      setError(
        caught instanceof ApiError ? `${caught.code}: ${caught.message}` : String(caught),
      );
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="page">
      <KicEvidence />
      <div className="grid grid-2">
        <Card title="接入与传输" subtitle="Studio 的边界：HTTP 只读，无设备句柄">
          <div className="kv-list">
            <KeyValue label="绑定">
              <DeviceStatusChip
                status={device.binding.status}
                detail={device.binding.detail}
              />
            </KeyValue>
            <KeyValue label="传输">HTTP /v1（只读）；不加入 DDS 域 0/41/42</KeyValue>
            <KeyValue label="设备接口">CAN 2.0B，1 Mbps（由 jcheng-system 后端持有）</KeyValue>
            <KeyValue label="Studio 设备访问">none；不打开 CAN、串口、USB 或厂商 SDK</KeyValue>
            <KeyValue label="配置项">ARMPI_GATEWAY_V1_URL / ARMPI_GATEWAY_V1_TOKEN</KeyValue>
          </div>
          <p className="footnote">
            后端是唯一持有网关凭据的进程，且绑定 127.0.0.1；浏览器不直接访问网关。
          </p>
        </Card>

        <Card
          title="只读 /v1 探测"
          subtitle="GET health/contract/state/safety；无租约、无运动"
          actions={
            <Button variant="secondary" onClick={() => void runProbe()} disabled={busy}>
              {busy ? "探测中…" : "探测网关"}
            </Button>
          }
        >
          {error && <div className="global-error">{error}</div>}
          {!probe && !error && (
            <p className="muted">
              尚未探测。探测读取 PiPER 网关的 /v1 health/contract/state/safety；
              未配置时明确返回 not_configured，而不是伪造状态。
            </p>
          )}
          {probe && (
            <div className="kv-list">
              <KeyValue label="配置">
                <StatusChip
                  tone={probe.configured ? "ok" : "warning"}
                  label={probe.configured ? "已配置" : "未配置"}
                />
              </KeyValue>
              <KeyValue label="可达">
                <StatusChip
                  tone={probe.reachable ? "ok" : "fault"}
                  label={probe.reachable ? "是" : "否"}
                />
              </KeyValue>
              <KeyValue label="就绪">
                <StatusChip
                  tone={probe.ready ? "ok" : "warning"}
                  label={probe.ready ? "是" : "否"}
                />
              </KeyValue>
              <KeyValue label="契约匹配">
                {probe.contract_match === null
                  ? "—"
                  : probe.contract_match
                    ? "是"
                    : "否"}
              </KeyValue>
              <KeyValue label="状态新鲜">
                {probe.state_fresh === null ? "—" : probe.state_fresh ? "是" : "否"}
              </KeyValue>
              <KeyValue label="关节数">{probe.joint_count ?? "—"}</KeyValue>
              <KeyValue label="profile_hash">
                <span className="mono break-all">
                  {probe.profile_hash ?? "—"}
                </span>
              </KeyValue>
              <KeyValue label="延迟">
                {probe.latency_ms === null ? "—" : `${probe.latency_ms} ms`}
              </KeyValue>
              {probe.errors.length > 0 && (
                <KeyValue label="错误">
                  <ul className="device-source-list">
                    {probe.errors.map((issue) => (
                      <li key={`${issue.code}-${issue.endpoint ?? ""}`}>
                        <span className="mono">{issue.code}</span> {issue.message}
                      </li>
                    ))}
                  </ul>
                </KeyValue>
              )}
            </div>
          )}
        </Card>
      </div>

      <Card title="只读接入的验收条件" subtitle="交付单元上逐项确认">
        <ul className="device-check-list">
          <li>30 min 只读，writes=0，进程不使能、不下发。</li>
          <li>实测关节反馈与 pyAgxArm SDK 读数一致；差异有解释。</li>
          <li>两路 candleLight 的通道拓扑记录在案，不假设共享 CAN。</li>
          <li>固件版本、配置限位、J4/J5 符号与零位记录在案。</li>
          <li>证据写入该平台独立的 evidence 目录；ArmPi 的 Verified 不迁移。</li>
        </ul>
        <p className="footnote">
          任一条件缺失时，本页与总览显示未配置/降级；不会把缺失数据当作正常。
        </p>
      </Card>

      <div className="banner banner-fault">
        <strong>总线读取没有安全超时。</strong>
        <span>
          读卡住的 DDS reader 需要重启持有进程，不是重试循环；Studio 不直接持有任何
          CAN 设备，也不会尝试重连设备。
        </span>
      </div>
    </div>
  );
}
