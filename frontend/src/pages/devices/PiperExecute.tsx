import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { api, ApiError } from "../../api/client";
import type {
  PiperReplayExecuteResult,
  PiperReplayStatus,
  PiperReplayTrajectories,
  PiperReplayTrajectorySummary,
} from "../../api/types";
import { Button, Card, EmptyState, ErrorBanner, KeyValue, StatusChip } from "../../components/ui";

function errorText(error: unknown): string {
  return error instanceof ApiError ? `${error.code}: ${error.message}` : String(error);
}

function degrees(value: number): string {
  return `${((value * 180) / Math.PI).toFixed(2)}°`;
}

function outcomeTone(outcome: string): "ok" | "warning" | "fault" | "neutral" {
  if (outcome === "COMPLETED") return "ok";
  if (outcome === "UNKNOWN" || outcome === "ABORTED") return "fault";
  if (outcome === "REJECTED") return "warning";
  return "neutral";
}

export function PiperExecute({ embedded = false }: { embedded?: boolean }) {
  const [searchParams] = useSearchParams();
  const [status, setStatus] = useState<PiperReplayStatus | null>(null);
  const [trajectories, setTrajectories] = useState<PiperReplayTrajectories | null>(null);
  const [selectedId, setSelectedId] = useState(
    () => searchParams.get("trajectory") ?? "",
  );
  const [leaseId, setLeaseId] = useState("");
  const [holder, setHolder] = useState("");
  const [result, setResult] = useState<PiperReplayExecuteResult | null>(null);
  const [stopResult, setStopResult] = useState<Record<string, unknown> | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const loadStatus = useCallback(async () => {
    try {
      setStatus(await api.piperReplayStatus());
    } catch (caught) {
      setStatus(null);
      setError(errorText(caught));
    }
  }, []);

  const loadTrajectories = useCallback(async () => {
    try {
      const payload = await api.piperReplayTrajectories();
      setTrajectories(payload);
      const firstValid = payload.items.find((item) => item.valid);
      setSelectedId((current) =>
        current && payload.items.some((item) => item.id === current)
          ? current
          : firstValid?.id || "",
      );
      setError(null);
    } catch (caught) {
      setTrajectories(null);
      setError(errorText(caught));
    }
  }, []);

  useEffect(() => {
    void loadStatus();
    void loadTrajectories();
    const timer = window.setInterval(() => void loadStatus(), 2000);
    return () => window.clearInterval(timer);
  }, [loadStatus, loadTrajectories]);

  // The 到达 action navigates to this page with ?trajectory=<id>. When the
  // replay panel is already mounted (merged joints surface) the mount effect
  // has already run, so re-select the planned trajectory and refresh the list.
  const queryTrajectory = searchParams.get("trajectory") ?? "";
  const lastQueryTrajectory = useRef(queryTrajectory);
  useEffect(() => {
    if (!queryTrajectory || queryTrajectory === lastQueryTrajectory.current) return;
    lastQueryTrajectory.current = queryTrajectory;
    setSelectedId(queryTrajectory);
    setResult(null);
    void loadTrajectories();
  }, [queryTrajectory, loadTrajectories]);

  const selected = useMemo<PiperReplayTrajectorySummary | null>(() => {
    if (!trajectories) return null;
    return trajectories.items.find((item) => item.id === selectedId) ?? null;
  }, [trajectories, selectedId]);

  const run = async (action: () => Promise<unknown>, done?: string) => {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      await action();
      if (done) setNotice(done);
      await loadStatus();
    } catch (caught) {
      setError(errorText(caught));
    } finally {
      setBusy(false);
    }
  };

  const importTrajectory = async (file: File) => {
    setError(null);
    let document: Record<string, unknown>;
    try {
      document = JSON.parse(await file.text()) as Record<string, unknown>;
    } catch {
      setError("轨迹 JSON 解析失败");
      return;
    }
    void run(async () => {
      const summary = await api.piperReplayImport(document);
      setSelectedId(summary.id);
      await loadTrajectories();
    }, "轨迹已导入本地库");
  };

  const makeSmoke = () => {
    void run(async () => {
      const summary = await api.piperReplaySmoke();
      setSelectedId(summary.id);
      await loadTrajectories();
    }, "冒烟轨迹已生成（基于当前实测位姿）");
  };

  const execute = () => {
    if (!selected) {
      setError("先选择一条轨迹");
      return;
    }
    if (!leaseId.trim() || !holder.trim()) {
      setError("填写操作员租约号与 holder（由 session.py lease 打印）");
      return;
    }
    if (status?.capture_connected) {
      setError("采集服务已连接，先停止/断开采集再执行");
      return;
    }
    setResult(null);
    void run(async () => {
      const approved = await api.piperReplayValidate({
        trajectoryId: selected.id,
        leaseId: leaseId.trim(),
        holder: holder.trim(),
      });
      const payload = await api.piperReplayExecute({
        trajectoryId: approved.trajectory.id,
        leaseId: leaseId.trim(),
        holder: holder.trim(),
        previewToken: approved.preview_token,
        confirm: approved.confirm_phrase,
      });
      setResult(payload);
    }, "执行请求已返回");
  };

  const stop = () => {
    if (!window.confirm("请求系统软件停止？这会锁存系统停止，臂进入保持/阻尼。")) return;
    void run(async () => {
      setStopResult(
        (await api.systemStop({
          operatorId: holder.trim() || "operator",
          reason: "operator stop from PiPER replay",
        })) as unknown as Record<string, unknown>,
      );
    }, "停止请求已发送");
  };

  const enabled = Boolean(status?.enabled);
  const state = status?.state;
  const safety = status?.safety;
  const executeReady =
    Boolean(selected) &&
    Boolean(leaseId.trim()) &&
    Boolean(holder.trim()) &&
    Boolean(status?.ready) &&
    !busy;

  return (
    <div className={embedded ? "piper-replay" : "page"}>
      <div className="banner banner-info">
        <StatusChip
          tone={status?.ready ? "ok" : enabled ? "warning" : "neutral"}
          label={enabled ? (status?.reachable ? "回放网关已连接" : "回放网关不可达") : "回放未启用"}
          detail={status?.contract_hash ?? undefined}
        />
        <StatusChip
          tone={safety?.stop_latched ? "fault" : safety?.state === "ARMED_IDLE" ? "ok" : "neutral"}
          label={safety?.state ?? "安全状态未知"}
          detail={safety?.stop_latched ? "STOP_LATCHED" : undefined}
        />
        <StatusChip
          tone={state?.fresh ? "ok" : "warning"}
          label={state?.fresh ? "实测状态新鲜" : "实测状态不新鲜"}
          detail={state?.truth ? `${state.truth}/${state.verification ?? ""}` : undefined}
        />
      </div>

      {error && <ErrorBanner message={error} onDismiss={() => setError(null)} />}
      {notice && <div className="banner banner-info">{notice}</div>}
      {selected?.source?.kind === "registered_pose" && (
        <div className="banner banner-warning">
          <strong>到达登记位姿的轨迹。</strong>
          <span>
            这条轨迹从生成时的实测位姿移动到「{selected.name ?? selected.id}」，
            关节空间、≤3°/s。点击执行时系统会重新核对实测起点、限位与停止锁存，
            校验通过后立即下发。到位后执行器保持最终目标，
            但平台无抱闸，软件保持不是物理保证。
          </span>
        </div>
      )}
      {status?.capture_connected && (
        <div className="banner banner-warning">
          <strong>采集服务已连接。</strong>
          <span>
            采集服务和系统网关会写同一根 CAN（{status.capture_mode ?? "采集"}）；
            回放已被禁用。先到示教页停止/断开采集服务，再回放。
          </span>
        </div>
      )}

      {!enabled && (
        <Card title="回放面未启用" subtitle="Studio 只转发意图；租约、限位与停止由系统层执行。">
          <p className="muted">
            设置 <span className="mono">ARMPI_PIPER_REPLAY=1</span>、
            <span className="mono">ARMPI_GATEWAY_V1_URL</span>、
            <span className="mono">ARMPI_GATEWAY_V1_TOKEN</span> 和
            <span className="mono">ARMPI_GATEWAY_V1_CONTRACT_HASH</span> 后重启后端。
            回放只在 hardware 模式可用，且必须由操作员提供系统租约。
          </p>
        </Card>
      )}

      {enabled && (
        <div className="grid grid-2">
          <Card title="网关与实测状态" subtitle="只读 /v1；Studio 不持有租约、不碰 CAN">
            <div className="kv-list">
              <KeyValue label="绑定设备">
                <span className="mono">agilex.piper-x</span>
              </KeyValue>
              <KeyValue label="契约">
                <span className="mono break-all">{status?.contract_hash ?? "—"}</span>
              </KeyValue>
              <KeyValue label="健康">
                {status?.health_status ?? (status?.reachable ? "—" : "unreachable")}
              </KeyValue>
              <KeyValue label="轨迹库">
                <span className="mono break-all">{status?.trajectory_dir ?? "—"}</span>
              </KeyValue>
              <KeyValue label="停止锁存">
                {safety?.stop_latched ? "是（需系统 reset）" : "否"}
              </KeyValue>
              {status?.error && (
                <KeyValue label="错误">
                  <span className="mono">{status.error.code}</span> {status.error.message}
                </KeyValue>
              )}
            </div>
            {state ? (
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>关节</th>
                      <th>实测 (rad)</th>
                      <th>实测 (deg)</th>
                    </tr>
                  </thead>
                  <tbody>
                    {state.joint_names.map((name, index) => (
                      <tr key={name}>
                        <td className="mono">{name}</td>
                        <td className="mono">{state.positions[index]?.toFixed(4) ?? "—"}</td>
                        <td className="mono">{degrees(state.positions[index] ?? 0)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <p className="muted">还没有实测状态。</p>
            )}
          </Card>

          <Card
            title="轨迹库"
            subtitle="Studio 本地（git 外）；导入导出的 episode，或生成基于实测位姿的冒烟轨迹"
            actions={
              <div className="button-row">
                <Button
                  variant="secondary"
                  onClick={makeSmoke}
                  disabled={busy || !status?.reachable}
                >
                  生成冒烟轨迹
                </Button>
                <label className="link-button">
                  导入 JSON
                  <input
                    type="file"
                    accept="application/json,.json"
                    style={{ display: "none" }}
                    onChange={(event) => {
                      const file = event.target.files?.[0];
                      if (file) void importTrajectory(file);
                      event.target.value = "";
                    }}
                  />
                </label>
                <Button variant="ghost" onClick={() => void loadTrajectories()} disabled={busy}>
                  刷新
                </Button>
              </div>
            }
          >
            {!trajectories || trajectories.items.length === 0 ? (
              <EmptyState title="还没有回放轨迹">
                <p>
                  点“生成冒烟轨迹”，或在 Orin 上用
                  <span className="mono"> tools/piper/export_episode.py</span> 导出后导入 JSON。
                </p>
              </EmptyState>
            ) : (
              <div className="device-function-list">
                {trajectories.items.map((item) => (
                  <label key={item.id} className="device-capability-item">
                    <input
                      type="radio"
                      name="piper-trajectory"
                      checked={selectedId === item.id}
                      onChange={() => {
                        setSelectedId(item.id);
                        setResult(null);
                      }}
                      disabled={!item.valid || busy}
                    />
                    <div>
                      <strong>{item.name ?? item.id}</strong>
                      <p>
                        {item.valid
                          ? `${item.point_count ?? "?"} 点 · ${(item.duration_s ?? 0).toFixed(1)} 秒`
                          : item.error}
                      </p>
                      <span className="mono muted">{item.id}</span>
                      {item.source?.kind && (
                        <span className="mono muted">
                          {" "}
                          · {item.source.kind}
                          {item.source.episode != null ? ` #${item.source.episode}` : ""}
                        </span>
                      )}
                    </div>
                    <StatusChip
                      tone={item.valid ? "ok" : "fault"}
                      label={item.valid ? "可回放" : "无效"}
                    />
                  </label>
                ))}
              </div>
            )}
          </Card>
        </div>
      )}

      {enabled && (
        <Card
          title="执行"
          subtitle="一次点击：系统层 validate 通过后立即执行；租约与限位仍由系统层校验"
        >
          <div className="kv-list">
            <KeyValue label="轨迹">
              <span className="mono">{selected?.id ?? "—"}</span>
            </KeyValue>
            <KeyValue label="点 / 时长">
              {selected ? `${selected.point_count ?? "?"} 点 · ${(selected.duration_s ?? 0).toFixed(1)} 秒` : "—"}
            </KeyValue>
            <KeyValue label="来源">
              {selected?.source?.kind ?? "—"}
              {selected?.source?.episode != null ? ` #${selected.source.episode}` : ""}
            </KeyValue>
            <KeyValue label="points sha256">
              <span className="mono break-all">{selected?.points_sha256 ?? "—"}</span>
            </KeyValue>
          </div>
          <label className="device-subheading" htmlFor="piper-lease">
            操作员租约
          </label>
          <input
            id="piper-lease"
            className="input"
            value={leaseId}
            onChange={(event) => setLeaseId(event.target.value)}
            placeholder="lease_id（session.py lease 打印）"
            disabled={busy}
          />
          <input
            className="input"
            value={holder}
            onChange={(event) => setHolder(event.target.value)}
            placeholder="holder（同一 lease 的 holder）"
            disabled={busy}
          />
          <div className="button-row">
            <Button variant="primary" onClick={execute} disabled={!executeReady}>
              {busy ? "执行中…" : "执行回放"}
            </Button>
            <Button variant="danger" onClick={stop} disabled={!status?.reachable}>
              系统停止
            </Button>
          </div>
          <p className="hint">
            租约由系统层签发，Studio 不获取、不续租。取租约：
            <span className="mono"> python3 tools/piper/session.py lease --holder &lt;name&gt;</span>
            。执行前先 <span className="mono">session.py arm --operator &lt;name&gt; --confirm …</span>。
            系统校验不通过不会下发运动。
          </p>
        </Card>
      )}

      {result && (
        <Card title="回放结果" subtitle="系统终态；UNKNOWN 不得自动重试">
          <div className="banner banner-info">
            <StatusChip
              tone={outcomeTone(result.result.outcome)}
              label={result.result.outcome}
              detail={result.result.reason_code}
            />
            <span>{result.result.message}</span>
          </div>
          <div className="kv-list">
            <KeyValue label="intent">{result.result.intent_id}</KeyValue>
            <KeyValue label="总线确认">{result.result.bus_verified ? "是" : "否"}</KeyValue>
            <KeyValue label="证据">{result.result.evidence_id}</KeyValue>
            <KeyValue label="实测位置">
              <span className="mono">
                {result.result.measured_positions.map((value) => value.toFixed(3)).join(", ")}
              </span>
            </KeyValue>
          </div>
          {result.result.outcome === "UNKNOWN" && (
            <p className="hint">
              结果未知已锁存：不要重试；检查机械臂、网关证据和总线状态，必要时断电。
            </p>
          )}
        </Card>
      )}

      {stopResult && (
        <Card title="系统停止响应" subtitle="HTTP 200 不是物理停止确认">
          <pre className="mono break-all">{JSON.stringify(stopResult, null, 2)}</pre>
        </Card>
      )}

      <div className="banner banner-fault">
        <strong>PiPER X 无抱闸。</strong>
        <span>
          软件停止会让关节进入保持/阻尼，臂可能缓降；Studio 不是急停，也不替代物理断电。
          任何实机动作仍需逐次、显式的操作员授权。
        </span>
      </div>
    </div>
  );
}
