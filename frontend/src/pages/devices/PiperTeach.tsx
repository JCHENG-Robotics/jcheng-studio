import { useCallback, useEffect, useState } from "react";
import { api, ApiError } from "../../api/client";
import type { CaptureEpisode, CaptureStatus } from "../../api/types";
import {
  Button,
  Card,
  EmptyState,
  ErrorBanner,
  KeyValue,
  StatusChip,
} from "../../components/ui";

const CAMERAS = [
  { id: "top", label: "顶部相机（固定基座）" },
  { id: "left_wrist", label: "腕部相机" },
];

function errorText(error: unknown): string {
  return error instanceof ApiError ? `${error.code}: ${error.message}` : String(error);
}

// A missing or unreachable capture service is an expected state, not a fault:
// the operator side owns that process and the Studio only relays to it.
function isCaptureServiceError(error: unknown): boolean {
  return (
    error instanceof ApiError &&
    (error.code === "CAPTURE_NOT_CONFIGURED" || error.code === "CAPTURE_WEB_ERROR")
  );
}

function conversionLabel(status: CaptureStatus | null): string {
  const conversion = status?.conversion;
  if (!conversion) return "未开始";
  if (conversion.state === "running") {
    return conversion.progress != null
      ? `转换中 ${Math.round(conversion.progress * 100)}%`
      : "转换中";
  }
  if (conversion.state === "done") return "已完成";
  if (conversion.state === "failed") return "失败";
  return "未开始";
}

export function PiperTeach() {
  const [status, setStatus] = useState<CaptureStatus | null>(null);
  const [tasks, setTasks] = useState<string[]>([]);
  const [episodes, setEpisodes] = useState<CaptureEpisode[]>([]);
  const [task, setTask] = useState("矿石分拣");
  const [drafts, setDrafts] = useState<Record<number, { task: string; note: string }>>({});
  const [error, setError] = useState<string | null>(null);
  const [serviceError, setServiceError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const loadStatus = useCallback(async () => {
    try {
      const next = await api.captureStatus();
      setStatus(next);
      setServiceError(null);
    } catch (caught) {
      setStatus(null);
      if (isCaptureServiceError(caught)) {
        setServiceError(errorText(caught));
        return;
      }
      setError(errorText(caught));
    }
  }, []);

  const loadList = useCallback(async () => {
    try {
      const [taskPayload, episodePayload] = await Promise.all([
        api.captureTasks(),
        api.captureEpisodes(),
      ]);
      setTasks(taskPayload.tasks ?? []);
      setEpisodes(episodePayload.episodes ?? []);
      setDrafts(
        Object.fromEntries(
          (episodePayload.episodes ?? []).map((episode) => [
            episode.index,
            { task: episode.task, note: episode.note ?? "" },
          ]),
        ),
      );
      setError(null);
      setServiceError(null);
    } catch (caught) {
      if (isCaptureServiceError(caught)) {
        setServiceError(errorText(caught));
        return;
      }
      setError(errorText(caught));
    }
  }, []);

  useEffect(() => {
    void loadStatus();
    void loadList();
    const timer = window.setInterval(() => void loadStatus(), 2000);
    return () => window.clearInterval(timer);
  }, [loadStatus, loadList]);

  const run = async (action: () => Promise<unknown>, done?: string) => {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      await action();
      if (done) setNotice(done);
      await loadStatus();
      await loadList();
    } catch (caught) {
      setError(errorText(caught));
    } finally {
      setBusy(false);
    }
  };

  const connect = () => {
    if (
      !window.confirm(
        "连接采集设备会使能从臂（可能 parking）并打开相机。确认行程内无人无物后继续。",
      )
    ) {
      return;
    }
    void run(() => api.captureConnect(), "采集设备已连接");
  };

  const disconnect = () => {
    if (!window.confirm("断开采集设备？从臂保持力矩，相机停止。")) return;
    void run(() => api.captureDisconnect(), "采集设备已断开");
  };

  const startEpisode = () => {
    if (!task.trim()) {
      setError("任务名不能为空");
      return;
    }
    if (
      !window.confirm(
        "开始后从臂会连接、parking 并跟随主臂运动。请确认行程内无人无物、手已离开。",
      )
    ) {
      return;
    }
    void run(() => api.captureStartEpisode(task.trim()), "已开始采集");
  };

  const stopEpisode = (save: boolean) => {
    if (!save && !window.confirm("丢弃本集？已录制的这一集不会保存。")) return;
    void run(() => api.captureStopEpisode(save), save ? "已停止并保存" : "已丢弃本集");
  };

  const saveEdit = (episode: CaptureEpisode) => {
    const draft = drafts[episode.index] ?? { task: episode.task, note: "" };
    void run(
      () =>
        api.capturePatchEpisode(episode.index, {
          task: draft.task.trim() || episode.task,
          note: draft.note,
        }),
      `第 ${episode.index} 集已更新`,
    );
  };

  const setExcluded = (episode: CaptureEpisode, excluded: boolean) => {
    const verb = excluded ? "排除" : "恢复";
    if (
      excluded &&
      !window.confirm(
        `从下一次训练导出中排除第 ${episode.index} 集？（原始数据保留，不做物理删除）`,
      )
    ) {
      return;
    }
    void run(
      () => api.capturePatchEpisode(episode.index, { excluded }),
      `第 ${episode.index} 集已${verb}`,
    );
  };

  const convert = () => {
    if (!window.confirm("开始把当前素材（排除已标记集）转换为标准训练集？")) return;
    void run(() => api.captureConvert(), "转换已开始，进度见状态");
  };

  const connected = Boolean(status?.connected);
  const recording = Boolean(status?.recording);
  const serviceDown = serviceError !== null;

  return (
    <div className="page">
      <div className="banner banner-info">
        <StatusChip
          tone={connected ? "ok" : serviceDown ? "neutral" : "warning"}
          label={
            connected
              ? "采集服务已连接"
              : serviceDown
                ? "采集服务不可用"
                : "采集服务已连接 · 设备未连接"
          }
          detail={serviceError ?? status?.mode ?? undefined}
        />
        <StatusChip
          tone={recording ? "info" : "neutral"}
          label={recording ? "录制中" : "空闲"}
          detail={status?.task ?? undefined}
        />
        <StatusChip
          tone="neutral"
          label={`素材 ${status?.episode_count ?? episodes.length} 集`}
          detail={status?.dataset ?? undefined}
        />
        <StatusChip
          tone={status?.conversion?.state === "failed" ? "fault" : "neutral"}
          label={`转换：${conversionLabel(status)}`}
        />
      </div>

      {serviceDown && (
        <div className="banner banner-info">
          <strong>采集服务不可用。</strong>
          <span>
            启动 Orin 上的采集服务并把 8081 端口转发到本机（或设置
            JCHENG_CAPTURE_URL），然后刷新本页。{serviceError}
          </span>
        </div>
      )}

      {error && <ErrorBanner message={error} onDismiss={() => setError(null)} />}
      {notice && <div className="banner banner-info">{notice}</div>}

      <Card
        title="相机预览"
        subtitle="两路相机是训练素材的实际画面；预览由采集服务编码，Studio 只做 HTTP 转发。"
        actions={
          <Button variant="ghost" onClick={() => void run(() => Promise.resolve())} disabled={busy}>
            刷新
          </Button>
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
      </Card>

      <Card
        title="采集控制"
        subtitle="leader 只读；从臂跟随。启动前请确认行程内无人无物。"
      >
        <div className="button-row">
          <input
            className="input"
            list="capture-task-options"
            value={task}
            onChange={(event) => setTask(event.target.value)}
            placeholder="任务名，例如 矿石分拣"
            disabled={busy || recording}
          />
          <datalist id="capture-task-options">
            {tasks.map((item) => (
              <option key={item} value={item} />
            ))}
          </datalist>
          <Button variant="primary" onClick={startEpisode} disabled={busy || !connected || recording}>
            开始采集
          </Button>
          <Button onClick={() => stopEpisode(true)} disabled={busy || !recording}>
            停止并保存
          </Button>
          <Button variant="danger" onClick={() => stopEpisode(false)} disabled={busy || !recording}>
            丢弃本集
          </Button>
          {connected ? (
            <Button variant="ghost" onClick={disconnect} disabled={busy || recording}>
              断开设备
            </Button>
          ) : (
            <Button variant="secondary" onClick={connect} disabled={busy}>
              连接设备
            </Button>
          )}
        </div>
        <p className="hint">
          开始后录制当前任务的一集；停止并保存会写入数据集。所有录制都在采集服务的 worker
          里串行执行，Studio 不直接访问相机或 CAN。
        </p>
      </Card>

      <Card
        title="素材列表"
        subtitle="逐集查看、修改任务标签或备注；「排除」只影响下一次训练导出，原始数据保留。上游以列表序号标识 episode，编辑前请核对任务与时间。"
        actions={
          <Button variant="ghost" onClick={() => void loadList()} disabled={busy}>
            刷新列表
          </Button>
        }
      >
        {episodes.length === 0 ? (
          <EmptyState title="还没有素材">
            <p>先开始一集采集；完成后会出现在这里。</p>
          </EmptyState>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>#</th>
                  <th>任务</th>
                  <th>帧</th>
                  <th>备注</th>
                  <th>状态</th>
                  <th>操作</th>
                </tr>
              </thead>
              <tbody>
                {episodes.map((episode) => {
                  const draft = drafts[episode.index] ?? {
                    task: episode.task,
                    note: episode.note ?? "",
                  };
                  return (
                    <tr key={episode.index} className={episode.excluded ? "capture-row-deleted" : ""}>
                      <td className="mono">{episode.index}</td>
                      <td>
                        <input
                          className="input"
                          value={draft.task}
                          onChange={(event) =>
                            setDrafts((current) => ({
                              ...current,
                              [episode.index]: { ...draft, task: event.target.value },
                            }))
                          }
                          disabled={busy}
                        />
                      </td>
                      <td className="mono">
                        {episode.frames}
                        {episode.duration_s != null ? ` · ${episode.duration_s.toFixed(1)}s` : ""}
                      </td>
                      <td>
                        <input
                          className="input"
                          value={draft.note}
                          onChange={(event) =>
                            setDrafts((current) => ({
                              ...current,
                              [episode.index]: { ...draft, note: event.target.value },
                            }))
                          }
                          placeholder="可选"
                          disabled={busy}
                        />
                      </td>
                      <td>
                        <StatusChip
                          tone={episode.excluded ? "fault" : "ok"}
                          label={episode.excluded ? "已排除" : "可训练"}
                        />
                      </td>
                      <td>
                        <div className="button-row">
                          <Button
                            variant="ghost"
                            onClick={() => saveEdit(episode)}
                            disabled={busy || episode.excluded}
                          >
                            保存
                          </Button>
                          <Button
                            variant={episode.excluded ? "secondary" : "danger"}
                            onClick={() => setExcluded(episode, !episode.excluded)}
                            disabled={busy}
                          >
                            {episode.excluded ? "恢复" : "排除"}
                          </Button>
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      <Card
        title="训练集转换"
        subtitle="把保留的素材转换成标准 LeRobot 训练集：应用任务标签、排除已标记集集、重算精确统计量并写入清单。"
      >
        <div className="button-row">
          <Button variant="primary" onClick={convert} disabled={busy || episodes.length === 0}>
            开始转换
          </Button>
          <Button variant="ghost" onClick={() => void loadStatus()} disabled={busy}>
            刷新状态
          </Button>
        </div>
        <div className="grid grid-2">
          <KeyValue label="转换状态">{conversionLabel(status)}</KeyValue>
          <KeyValue label="数据集">
            <span className="mono">{status?.dataset ?? "—"}</span>
          </KeyValue>
          <KeyValue label="素材集数">{status?.episode_count ?? episodes.length}</KeyValue>
          <KeyValue label="转换输出">
            <span className="mono">{status?.conversion?.output ?? "—"}</span>
          </KeyValue>
        </div>
        {status?.conversion?.message && <p className="hint">{status.conversion.message}</p>}
      </Card>
    </div>
  );
}
