import { useEffect, useMemo, useState } from "react";
import { api, ApiError } from "../api/client";
import { Link } from "react-router-dom";
import type { DataCollectionPayload } from "../api/types";
import { Card, StatusChip } from "../components/ui";

function formatNumber(value: number): string {
  return value.toLocaleString("zh-CN");
}

function qualityTone(quality: string): "ok" | "warning" | "fault" | "neutral" {
  if (quality === "pass") return "ok";
  if (quality === "empty") return "fault";
  if (quality === "not_validated") return "warning";
  return "neutral";
}

/**
 * Read-only view of the teleoperation corpora the ecosystem holds.
 *
 * Source: backend `/api/data-collection`, a projection of
 * `configs/data-collection/inventory.v1.json`. This page never opens a
 * dataset and never changes a device binding.
 */
export function DataCollection() {
  const [inventory, setInventory] = useState<DataCollectionPayload | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [sceneFilter, setSceneFilter] = useState<string>("all");
  const [platformFilter, setPlatformFilter] = useState<string>("all");

  useEffect(() => {
    let cancelled = false;
    api
      .dataCollection()
      .then((payload) => {
        if (!cancelled) setInventory(payload);
      })
      .catch((caught) => {
        if (!cancelled) {
          setError(caught instanceof ApiError ? `${caught.code}: ${caught.message}` : String(caught));
        }
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const datasets = inventory?.datasets ?? [];
  const scenes = inventory?.scenes ?? [];
  const sceneTitle = useMemo(() => {
    const map = new Map<string, string>();
    for (const scene of scenes) map.set(scene.scene_id, scene.title);
    return map;
  }, [scenes]);

  const visible = datasets.filter((item) => {
    if (sceneFilter !== "all" && item.scene_id !== sceneFilter) return false;
    if (platformFilter !== "all" && item.platform_id !== platformFilter) return false;
    return true;
  });

  return (
    <div className="page">
      <header className="page-header">
        <div>
          <h1>数采数据集</h1>
          <p className="muted">
            本生态已采集的遥操作示教语料。只读视图，数据事实以 jcheng-learning 的记录为准。
          </p>
        </div>
        <div className="page-actions">
          {inventory && <span className="muted">清单生成于 {inventory.generated_at}</span>}
          <Link className="link-button" to="/capture-workbench">数据采集工作台</Link>
          <Link className="link-button" to="/data-review">数据审查工作台</Link>
        </div>
      </header>

      {error && (
        <Card title="无法读取数采清单">
          <p className="muted">{error}</p>
        </Card>
      )}

      {inventory && (
        <>
          <div className="stat-grid">
            <Card title="设备">
              <strong className="stat-value">{inventory.summary.devices}</strong>
              <span className="muted">个平台持有示教数据</span>
            </Card>
            <Card title="数据集">
              <strong className="stat-value">{inventory.summary.datasets}</strong>
              <span className="muted">
                {inventory.summary.formats.join(" · ")}
                {inventory.summary.datasets_available !== undefined &&
                  ` · 本地可用 ${inventory.summary.datasets_available}`}
              </span>
            </Card>
            <Card title="Episodes">
              <strong className="stat-value">{formatNumber(inventory.summary.episodes)}</strong>
              <span className="muted">条示教轨迹</span>
            </Card>
            <Card title="Frames">
              <strong className="stat-value">{formatNumber(inventory.summary.frames)}</strong>
              <span className="muted">帧</span>
            </Card>
          </div>

          <Card title="设备与场景">
            <ul className="plain-list">
              {inventory.devices.map((device) => (
                <li key={device.platform_id}>
                  <strong>{device.display_name}</strong>
                  <span className="muted">（{device.platform_id}）</span>
                  <div className="muted">
                    {scenes
                      .filter((scene) => scene.platform_id === device.platform_id)
                      .map((scene) => scene.title)
                      .join(" · ") || device.note || "无数采语料"}
                  </div>
                </li>
              ))}
            </ul>
          </Card>

          <Card title="数据集明细">
            <div className="filter-row">
              <label>
                场景
                <select value={sceneFilter} onChange={(event) => setSceneFilter(event.target.value)}>
                  <option value="all">全部</option>
                  {scenes.map((scene) => (
                    <option key={scene.scene_id} value={scene.scene_id}>
                      {scene.title}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                平台
                <select value={platformFilter} onChange={(event) => setPlatformFilter(event.target.value)}>
                  <option value="all">全部</option>
                  {inventory.devices.map((device) => (
                    <option key={device.platform_id} value={device.platform_id}>
                      {device.display_name}
                    </option>
                  ))}
                </select>
              </label>
              <span className="muted">{visible.length} 个数据集</span>
            </div>

            <div className="table-scroll">
              <table>
                <thead>
                  <tr>
                    <th>数据集</th>
                    <th>平台</th>
                    <th>场景</th>
                    <th>任务</th>
                    <th>Episodes</th>
                    <th>Frames</th>
                    <th>格式</th>
                    <th>质量</th>
                    <th>本地</th>
                  </tr>
                </thead>
                <tbody>
                  {visible.map((item) => (
                    <tr key={`${item.platform_id}-${item.id}`}>
                      <td>
                        <code>{item.id}</code>
                        {item.note && <div className="muted">{item.note}</div>}
                      </td>
                      <td>{item.platform_id}</td>
                      <td>{sceneTitle.get(item.scene_id) ?? item.scene_id}</td>
                      <td>{item.tasks.join(" / ")}</td>
                      <td>{formatNumber(item.episodes)}</td>
                      <td>{formatNumber(item.frames)}</td>
                      <td>{item.format}</td>
                      <td>
                        <StatusChip tone={qualityTone(item.quality)} label={item.quality} />
                      </td>
                      <td>
                        <StatusChip
                          tone={item.available ? "ok" : "fault"}
                          label={item.available ? "可用" : "不在本机"}
                        />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Card>

          {inventory.notes && inventory.notes.length > 0 && (
            <Card title="说明">
              <ul className="plain-list">
                {inventory.notes.map((note) => (
                  <li key={note} className="muted">
                    {note}
                  </li>
                ))}
              </ul>
            </Card>
          )}
        </>
      )}
    </div>
  );
}
