import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useParams, useSearchParams } from "react-router-dom";
import { api, ApiError } from "../../api/client";
import { isAbortError } from "../../api/context";
import { useAuth } from "../../components/AuthGate";
import type {
  PiperOperation,
  PiperOperationList,
  PiperReplayExecuteResult,
  PiperReplayStatus,
  PiperReplayTrajectories,
  PiperReplayTrajectorySummary,
  PiperReplayValidation,
  SystemStopResult,
} from "../../api/types";
import {
  Button,
  Card,
  EmptyState,
  ErrorBanner,
  KeyValue,
  StatusChip,
} from "../../components/ui";
import { formatNumber } from "../../format";

function errorText(error: unknown): string {
  return error instanceof ApiError ? `${error.code}: ${error.message}` : String(error);
}

function degrees(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(value)) {
    return "—";
  }
  return `${((value * 180) / Math.PI).toFixed(2)}°`;
}

function outcomeTone(outcome: string): "ok" | "warning" | "fault" | "neutral" {
  if (outcome === "COMPLETED") return "ok";
  if (outcome === "UNKNOWN" || outcome === "ABORTED") return "fault";
  if (outcome === "REJECTED") return "warning";
  return "neutral";
}

function stateTone(state: string | undefined): "ok" | "warning" | "fault" | "neutral" {
  if (!state) return "neutral";
  if (state === "COMPLETED" || state === "RESOLVED_NO_MOTION_OBSERVED") return "ok";
  if (state === "OUTCOME_UNKNOWN" || state === "SUBMITTING" || state === "RUNNING") {
    return "fault";
  }
  if (state === "REJECTED" || state === "ABORTED" || state === "TIMEOUT") return "warning";
  return "neutral";
}

export function PiperExecute({ embedded = false }: { embedded?: boolean }) {
  const { deviceId } = useParams<{ deviceId: string }>();
  const [searchParams] = useSearchParams();
  const [status, setStatus] = useState<PiperReplayStatus | null>(null);
  const [trajectories, setTrajectories] = useState<PiperReplayTrajectories | null>(null);
  const [selectedId, setSelectedId] = useState(
    () => searchParams.get("trajectory") ?? "",
  );
  const [preview, setPreview] = useState<PiperReplayValidation | null>(null);
  const [acknowledged, setAcknowledged] = useState(false);
  const [result, setResult] = useState<PiperReplayExecuteResult | null>(null);
  const [operations, setOperations] = useState<PiperOperationList | null>(null);
  const [stopResult, setStopResult] = useState<SystemStopResult | null>(null);
  const [busy, setBusy] = useState(false);
  const { actor } = useAuth();
  const [stopping, setStopping] = useState(false);
  const [operator, setOperator] = useState("");
  const [note, setNote] = useState("");
  const [evidence, setEvidence] = useState("");
  const [resolution, setResolution] = useState<
    "NO_MOTION_OBSERVED" | "MOTION_VERIFIED" | "UNKNOWN_ACCEPTED"
  >("NO_MOTION_OBSERVED");
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const statusInFlight = useRef(false);

  const loadStatus = useCallback(async () => {
    if (statusInFlight.current) return;
    statusInFlight.current = true;
    try {
      setStatus(await api.piperReplayStatus());
    } catch (caught) {
      if (isAbortError(caught)) return;
      setStatus(null);
      setError(errorText(caught));
    } finally {
      statusInFlight.current = false;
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
      if (isAbortError(caught)) return;
      setTrajectories(null);
      setError(errorText(caught));
    }
  }, []);

  const loadOperations = useCallback(async () => {
    try {
      setOperations(await api.piperReplayOperations(50));
    } catch (caught) {
      if (!isAbortError(caught)) {
        setError(errorText(caught));
      }
    }
  }, []);

  useEffect(() => {
    void loadStatus();
    void loadTrajectories();
    void loadOperations();
    // Single-flight polling: the next probe is scheduled after the previous
    // one finishes, so a slow gateway cannot pile up requests.
    let disposed = false;
    let timer: number | undefined;
    const schedule = () => {
      if (disposed) return;
      timer = window.setTimeout(async () => {
        await loadStatus();
        schedule();
      }, 2000);
    };
    schedule();
    return () => {
      disposed = true;
      if (timer !== undefined) window.clearTimeout(timer);
    };
  }, [loadStatus, loadTrajectories, loadOperations]);

  // The 到达 action navigates to this page with ?trajectory=<id>.
  const queryTrajectory = searchParams.get("trajectory") ?? "";
  const lastQueryTrajectory = useRef(queryTrajectory);
  useEffect(() => {
    if (!queryTrajectory || queryTrajectory === lastQueryTrajectory.current) return;
    lastQueryTrajectory.current = queryTrajectory;
    setSelectedId(queryTrajectory);
    setPreview(null);
    setAcknowledged(false);
    setResult(null);
    void loadTrajectories();
  }, [queryTrajectory, loadTrajectories]);

  // A contract/profile change or a state that stops being admissible
  // invalidates a previously reviewed preflight.
  const statusContract = status?.contract_hash;
  const statusProfile = status?.profile_hash;
  const statusAdmissible = status?.motion_admissible;
  useEffect(() => {
    if (!preview) return;
    if (
      statusContract !== preview.contract_hash ||
      (statusProfile && preview.profile_hash && statusProfile !== preview.profile_hash)
    ) {
      setPreview(null);
      setAcknowledged(false);
      setNotice("网关契约或配置已变化；请重新预检");
      return;
    }
    if (statusAdmissible === false) {
      setPreview(null);
      setAcknowledged(false);
      setNotice("当前状态不再满足执行准入；预检已失效，请处理后重新预检");
    }
  }, [statusContract, statusProfile, statusAdmissible, preview]);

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
      await loadOperations();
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
      setPreview(null);
      await loadTrajectories();
    }, "轨迹已导入本地库");
  };

  const makeSmoke = () => {
    void run(async () => {
      const summary = await api.piperReplaySmoke();
      setSelectedId(summary.id);
      setPreview(null);
      await loadTrajectories();
    }, "冒烟轨迹已生成（基于当前实测位姿）");
  };

  const preflight = () => {
    if (!selected) {
      setError("先选择一条轨迹");
      return;
    }
    setPreview(null);
    setAcknowledged(false);
    setResult(null);
    void run(async () => {
      const approved = await api.piperReplayValidate({ trajectoryId: selected.id });
      setPreview(approved);
    }, "预检通过；请核对下方摘要后再执行");
  };

  const execute = () => {
    if (!preview || !acknowledged) return;
    setResult(null);
    void run(async () => {
      try {
        const payload = await api.piperReplayExecute({
          trajectoryId: preview.trajectory.id,
          previewToken: preview.preview_token,
          confirm: preview.confirm_phrase,
        });
        setResult(payload);
        setPreview(null);
        setAcknowledged(false);
      } catch (caught) {
        if (caught instanceof ApiError && caught.code === "INTENT_OUTCOME_UNKNOWN") {
          setPreview(null);
          setAcknowledged(false);
        }
        throw caught;
      }
    }, "执行请求已返回；结果见下方");
  };

  const stop = async () => {
    setStopping(true);
    setError(null);
    try {
      setStopResult(
        await api.systemStop({
          operatorId: actor?.name || "jcheng-studio",
          reason: "operator stop from the PiPER replay surface",
          deviceId: deviceId ?? "agilex.piper-x",
        }),
      );
    } catch (caught) {
      // A failed request means "not confirmed", never "stopped".
      setError(`停止请求未确认：${errorText(caught)}`);
    } finally {
      setStopping(false);
    }
  };

  const recover = async (operation: PiperOperation) => {
    if (!operator || !note || !evidence) {
      setError("恢复记录需要操作者、说明和证据引用");
      return;
    }
    await run(async () => {
      await api.piperReplayRecover(operation.operation_id, {
        operator,
        note,
        evidence,
        resolution,
      });
    }, "恢复记录已保存；系统安全态未被修改");
  };

  const releaseLease = async (operation: PiperOperation) => {
    await run(async () => {
      const released = await api.piperReplayReleaseLease(operation.operation_id);
      setNotice(
        released.released
          ? "租约已确认释放"
          : `租约未释放（${released.reason}）；记录仍保留`,
      );
    });
  };

  const enabled = Boolean(status?.enabled);
  const state = status?.state;
  const safety = status?.safety;
  const blocking = status?.blocking_reasons ?? [];
  const executeReady =
    Boolean(preview) &&
    acknowledged &&
    Boolean(status?.motion_admissible) &&
    !busy;

  return (
    <div className={embedded ? "piper-replay" : "page"}>
      <div className="banner banner-info">
        <StatusChip
          tone={
            status?.contract_compatible
              ? "ok"
              : status?.reachable
                ? "warning"
                : enabled
                  ? "warning"
                  : "neutral"
          }
          label={
            enabled
              ? status?.contract_compatible
                ? "回放网关契约匹配"
                : status?.reachable
                  ? "回放网关契约不匹配"
                  : "回放网关不可达"
              : "回放未启用"
          }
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
          detail={state?.truth ? `${state?.truth}/${state?.verification ?? ""}` : undefined}
        />
        <StatusChip
          tone={
            status?.capture_state === "CONNECTED"
              ? "fault"
              : status?.capture_state === "UNKNOWN"
                ? "warning"
                : status?.capture_state === "DISCONNECTED_VERIFIED"
                  ? "ok"
                  : "neutral"
          }
          label={`采集：${status?.capture_state ?? "UNKNOWN"}`}
          detail={status?.capture_mode ?? undefined}
        />
      </div>

      {error && <ErrorBanner message={error} onDismiss={() => setError(null)} />}
      {notice && <div className="banner banner-info">{notice}</div>}

      {blocking.length > 0 && (
        <div className="banner banner-warning">
          <strong>新回放被阻止：</strong>
          <ul>
            {blocking.map((reason) => (
              <li key={reason.code}>
                <span className="mono">{reason.code}</span> {reason.message}
              </li>
            ))}
          </ul>
        </div>
      )}

      {status?.operations_unresolved && status.operations_unresolved.length > 0 && (
        <div className="banner banner-fault">
          <strong>存在未解决的回放操作。</strong>
          <span>
            在记录恢复前，新的普通回放会被拒绝；只读诊断和目标明确的系统停止仍可用。
            恢复记录不会修改系统安全态，也不等于物理结果已确认。
          </span>
        </div>
      )}

      {enabled && (
        <div className="grid grid-2">
          <Card title="网关与实测状态" subtitle="只读 /v1；Studio 只按需申请短租约、不碰 CAN">
            <div className="kv-list">
              <KeyValue label="绑定设备">
                <span className="mono">agilex.piper-x</span>
              </KeyValue>
              <KeyValue label="契约">
                <span className="mono break-all">{status?.contract_hash ?? "—"}</span>
              </KeyValue>
              <KeyValue label="Profile">
                <span className="mono break-all">{status?.profile_hash ?? "—"}</span>
              </KeyValue>
              <KeyValue label="健康">
                {status?.health_status ?? (status?.reachable ? "—" : "unreachable")}
              </KeyValue>
              <KeyValue label="状态年龄">
                {formatNumber(status?.state_age_s, 1)} s
              </KeyValue>
              <KeyValue label="采集最后有效观测">
                {status?.capture_last_valid_at ?? "—"}
                {status?.capture_state_age_s != null
                  ? `（${formatNumber(status.capture_state_age_s, 1)} s 前）`
                  : ""}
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
                        <td className="mono">
                          {formatNumber(state.positions[index], 4)}
                        </td>
                        <td className="mono">{degrees(state.positions[index])}</td>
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
                        setPreview(null);
                        setAcknowledged(false);
                        setResult(null);
                      }}
                      disabled={!item.valid || busy}
                    />
                    <div>
                      <strong>{item.name ?? item.id}</strong>
                      <p>
                        {item.valid
                          ? `${item.point_count ?? "?"} 点 · ${formatNumber(item.duration_s, 1)} 秒`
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
                      label={item.valid ? "可预检" : "无效"}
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
          title="预检与执行"
          subtitle="选择 → 预检 → 核对摘要 → 明确执行；预检通过不代表动作已提交或完成"
        >
          <div className="kv-list">
            <KeyValue label="轨迹">
              <span className="mono">{selected?.id ?? "—"}</span>
            </KeyValue>
            <KeyValue label="点 / 时长">
              {selected
                ? `${selected.point_count ?? "?"} 点 · ${formatNumber(selected.duration_s, 1)} 秒`
                : "—"}
            </KeyValue>
            <KeyValue label="来源">
              {selected?.source?.kind ?? "—"}
              {selected?.source?.episode != null ? ` #${selected.source.episode}` : ""}
            </KeyValue>
            <KeyValue label="points sha256">
              <span className="mono break-all">{selected?.points_sha256 ?? "—"}</span>
            </KeyValue>
          </div>
          <div className="button-row">
            <Button
              variant="secondary"
              onClick={preflight}
              disabled={!selected || busy || !status?.reachable}
            >
              {busy ? "处理中…" : "预检"}
            </Button>
            <Button variant="danger" onClick={() => void stop()} disabled={stopping || !enabled}>
              {stopping ? "停止请求中…" : "系统软件停止"}
            </Button>
          </div>

          {preview && (
            <div className="preview-summary">
              <h3 className="card-title">预检结果</h3>
              <div className="kv-list">
                <KeyValue label="目标设备">
                  <span className="mono">{preview.device_id ?? deviceId ?? "agilex.piper-x"}</span>
                </KeyValue>
                <KeyValue label="轨迹 / 哈希">
                  <span className="mono break-all">
                    {preview.trajectory.id} · {preview.trajectory.points_sha256 ?? "—"}
                  </span>
                </KeyValue>
                <KeyValue label="契约 / Profile">
                  <span className="mono break-all">
                    {preview.contract_hash ?? "—"} · {preview.profile_hash ?? "—"}
                  </span>
                </KeyValue>
                <KeyValue label="点数 / 预计时长">
                  {preview.trajectory.point_count} 点 ·{" "}
                  {formatNumber(preview.trajectory.duration_s, 1)} 秒
                </KeyValue>
                <KeyValue label="确认短语">
                  <span className="mono">{preview.confirm_phrase}</span>
                </KeyValue>
                <KeyValue label="有效期">
                  {preview.expires_at}
                </KeyValue>
              </div>
              <label className="field">
                <span>
                  <input
                    type="checkbox"
                    checked={acknowledged}
                    onChange={(event) => setAcknowledged(event.target.checked)}
                  />{" "}
                  我已核对目标设备、轨迹哈希、契约/Profile 和时长；执行仍受系统准入与停止锁存约束。
                </span>
              </label>
              <Button
                variant="primary"
                onClick={execute}
                disabled={!executeReady}
                title={
                  executeReady
                    ? "提交一次受监督回放"
                    : "需要有效预检、明确勾选和当前准入状态"
                }
              >
                {busy ? "执行中…" : "执行回放"}
              </Button>
              <p className="hint">
                Studio 只在执行时申请一条短租约并在调用后释放；系统层仍是唯一租约权威。
                取消浏览器请求不等于撤销机器人动作；结果未知时不会自动重试。
                命令还必须通过与 <span className="mono">jcheng-interfaces v0.9.0</span>{" "}
                发布 schema 的校验；不兼容时 Studio 拒绝执行，不会补零或改运动语义。
              </p>
            </div>
          )}
        </Card>
      )}

      {result && (
        <Card title="回放结果" subtitle="系统终态或未知；UNKNOWN 不得自动重试">
          <div className="banner banner-info">
            <StatusChip
              tone={outcomeTone(result.result?.outcome ?? "UNKNOWN")}
              label={result.result?.outcome ?? result.state ?? "UNKNOWN"}
              detail={result.result?.reason_code ?? result.state}
            />
            <span>{result.result?.message ?? result.message ?? ""}</span>
            {result.operation_id && (
              <span className="mono muted">operation {result.operation_id}</span>
            )}
          </div>
          {result.audit_incomplete && (
            <p className="error-text">
              审计写入不完整；真实执行结果可能存在偏差。后续普通回放已被阻止，请进入恢复流程。
            </p>
          )}
          {result.result && (
            <div className="kv-list">
              <KeyValue label="intent">{result.result.intent_id}</KeyValue>
              <KeyValue label="总线确认">{result.result.bus_verified ? "是" : "否"}</KeyValue>
              <KeyValue label="证据">{result.result.evidence_id}</KeyValue>
              <KeyValue label="实测位置">
                <span className="mono">
                  {result.result.measured_positions
                    .map((value) => formatNumber(value, 3))
                    .join(", ")}
                </span>
              </KeyValue>
            </div>
          )}
          {(result.result?.outcome === "UNKNOWN" || result.state === "OUTCOME_UNKNOWN") && (
            <p className="hint">
              结果未知已持久化：不要重试；检查机械臂、网关证据和总线状态，
              然后在下方记录恢复。必要时按现场规程断电。
            </p>
          )}
        </Card>
      )}

      <Card
        title="回放操作与恢复"
        subtitle="UNKNOWN 会持久保存；恢复需要同一设备/操作/意图的人工证据"
        actions={
          <Button variant="ghost" onClick={() => void loadOperations()} disabled={busy}>
            刷新
          </Button>
        }
      >
        {!operations || operations.items.length === 0 ? (
          <p className="muted">还没有回放操作记录。</p>
        ) : (
          <div className="device-function-list">
            {operations.items.map((operation) => (
              <div key={operation.operation_id} className="device-capability-item">
                <div>
                  <strong className="mono">{operation.operation_id}</strong>
                  <p>
                    {operation.trajectory_id} · {operation.state}
                    {operation.reason_code ? ` · ${operation.reason_code}` : ""}
                  </p>
                  <span className="mono muted break-all">
                    {operation.points_sha256}
                  </span>
                  {operation.message && <p className="muted">{operation.message}</p>}
                  {operation.has_lease && (
                    <p className="muted">仍记录着一条 Studio 申请的租约（未确认释放）</p>
                  )}
                </div>
                <StatusChip tone={stateTone(operation.state)} label={operation.state} />
                {operation.unresolved && (
                  <div className="button-row">
                    <input
                      className="input"
                      placeholder="操作者"
                      value={operator}
                      onChange={(event) => setOperator(event.target.value)}
                    />
                    <input
                      className="input"
                      placeholder="现场核验说明"
                      value={note}
                      onChange={(event) => setNote(event.target.value)}
                    />
                    <input
                      className="input"
                      placeholder="证据引用"
                      value={evidence}
                      onChange={(event) => setEvidence(event.target.value)}
                    />
                    <select
                      className="input"
                      value={resolution}
                      onChange={(event) =>
                        setResolution(
                          event.target.value as
                            | "NO_MOTION_OBSERVED"
                            | "MOTION_VERIFIED"
                            | "UNKNOWN_ACCEPTED",
                        )
                      }
                    >
                      <option value="NO_MOTION_OBSERVED">确认未发生运动</option>
                      <option value="MOTION_VERIFIED">已核验运动结果</option>
                      <option value="UNKNOWN_ACCEPTED">接受未知并继续</option>
                    </select>
                    <Button
                      variant="secondary"
                      onClick={() => void recover(operation)}
                      disabled={busy}
                    >
                      记录恢复
                    </Button>
                  </div>
                )}
                {!operation.unresolved && operation.has_lease && (
                  <Button
                    variant="secondary"
                    onClick={() => void releaseLease(operation)}
                    disabled={busy}
                  >
                    显式释放租约
                  </Button>
                )}
              </div>
            ))}
          </div>
        )}
      </Card>

      {stopResult && (
        <Card title="系统停止响应" subtitle="STOP_REQUESTED 不等于物理停止确认">
          <div className="banner banner-info">
            <StatusChip
              tone={stopResult.accepted ? "warning" : "fault"}
              label={
                stopResult.accepted
                  ? "网关已接受停止请求"
                  : "网关未接受停止请求"
              }
              detail={`physical=${stopResult.physical_confirmation ?? "unverified"}`}
            />
          </div>
          <pre className="mono break-all">{JSON.stringify(stopResult, null, 2)}</pre>
        </Card>
      )}

      <div className="banner banner-fault">
        <strong>PiPER X 无抱闸。</strong>
        <span>
          系统软件停止只是向指定设备请求停止/锁存；请求已发送或 HTTP 成功不等于物理停止已确认。
          Studio 不是硬件急停，不承诺位置保持；具体物理行为以该设备已验证能力和现场操作规程为准。
        </span>
      </div>
    </div>
  );
}
