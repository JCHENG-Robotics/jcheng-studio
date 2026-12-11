import { useState, type FormEvent, type ReactNode } from "react";
import { z } from "zod";
import { CaptureConsole } from "./CaptureConsole";
import { Icon } from "./Icons";
import type { QcSnapshot } from "./model";
import { downloadJson } from "./operations";

const planSchema = z.object({
  task: z.string().trim().min(1).max(100),
  targetEpisodes: z.number().int().min(1).max(1000),
  fps: z.number().int().min(1).max(60),
  episodeLimitSeconds: z.number().int().min(1).max(900),
  cameras: z.array(z.enum(["top", "left_wrist"])).min(1).max(2),
});
const defaults: z.infer<typeof planSchema> = {
  task: "托盘插入示教",
  targetEpisodes: 20,
  fps: 30,
  episodeLimitSeconds: 60,
  cameras: ["top", "left_wrist"],
};

function loadPlan(key: string) {
  try {
    const raw = localStorage.getItem(key);
    return raw ? planSchema.parse(JSON.parse(raw)) : defaults;
  } catch {
    return defaults;
  }
}

export function CollectionWorkspace({ snapshot, live, onInventory }: {
  snapshot: QcSnapshot;
  live?: ReactNode;
  onInventory: () => void;
}) {
  const { dataset, batches, episodes } = snapshot;
  const key = `studio.collection.plan:${JSON.stringify([dataset.id, dataset.revision])}`;
  const [plan, setPlan] = useState(() => loadPlan(key));
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");

  function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const values = new FormData(event.currentTarget);
    const result = planSchema.safeParse({
      task: values.get("task"),
      targetEpisodes: Number(values.get("target")),
      fps: Number(values.get("fps")),
      episodeLimitSeconds: Number(values.get("limit")),
      cameras: values.getAll("camera"),
    });
    setMessage("");
    if (!result.success) {
      setError("请填写任务参数，并至少选择一路相机。");
      return;
    }
    try {
      localStorage.setItem(key, JSON.stringify(result.data));
    } catch {
      setError("浏览器无法保存采集计划。");
      return;
    }
    setPlan(result.data);
    setError("");
    setMessage("采集计划已保存在本机。");
  }

  return (
    <div className="qc-collection">
      <section className="qc-collection-head">
        <div className="qc-collection-head-copy">
          <span className="qc-eyebrow"><Icon name="video" size={16}/> PiPER X · Jetson AGX Orin</span>
          <h2>示教采集</h2>
          <p>准备采集批次，查看采集状态与回合记录。</p>
        </div>
        <div className="qc-collection-source">
          <Icon name="database" size={20} />
          <div><strong>{episodes.length} 条</strong><span>{batches.length} 个批次 · {dataset.sample ? "示例快照" : "已载入快照"}</span></div>
          <button type="button" className="qc-button" onClick={onInventory}>查看数据总库</button>
        </div>
      </section>
      {live ?? <CaptureConsole detail="独立预览。进入 Studio 数据分析工作台后可连接已配置的 Orin 采集服务。" />}
      <div className="qc-collection-grid">
        <section className="qc-panel qc-ops-panel qc-collection-plan">
          <div className="qc-ops-heading"><h2>批次采集计划</h2></div>
          <form key={key} className="qc-ops-body qc-ops-form" onSubmit={save}>
            <label>任务名称<input name="task" required maxLength={100} defaultValue={plan.task}/></label>
            <div className="qc-collection-fields">
              <label>目标回合数<input name="target" type="number" required min={1} max={1000} defaultValue={plan.targetEpisodes}/></label>
              <label>帧率（Hz）<input name="fps" type="number" required min={1} max={60} defaultValue={plan.fps}/></label>
              <label>单回合上限（秒）<input name="limit" type="number" required min={1} max={900} defaultValue={plan.episodeLimitSeconds}/></label>
            </div>
            <fieldset className="qc-collection-cameras">
              <legend>采集视角</legend>
              <label><input name="camera" type="checkbox" value="top" defaultChecked={plan.cameras.includes("top")}/> 俯视相机</label>
              <label><input name="camera" type="checkbox" value="left_wrist" defaultChecked={plan.cameras.includes("left_wrist")}/> 左腕部相机</label>
            </fieldset>
            <p className="qc-form-note">这是采集计划。录制时在上方选择本回合任务。</p>
            {error && <p className="qc-alert" role="alert">{error}</p>}
            {message && <p className="qc-collection-success" role="status">{message}</p>}
            <div className="qc-collection-actions">
              <button type="submit" className="qc-button qc-primary">保存采集计划</button>
              <button type="button" className="qc-button" onClick={() => downloadJson("piper-collection-plan.json", {
                schema: "studio.collection-plan.v1", platform: "piper-x", plan,
              })}><Icon name="download" size={16}/>导出已保存计划</button>
            </div>
          </form>
        </section>
        <section className="qc-panel qc-ops-panel" aria-label="Orin 采集会话">
          <div className="qc-ops-heading"><h2>采集流程</h2></div>
          <div className="qc-ops-body qc-ops-integration">
            <dl className="qc-capture-care">
              <div><dt>采集预览</dt><dd>俯视和腕部画面由采集服务提供。</dd></div>
              <div><dt>示教与录制</dt><dd>选择任务、开始回合，结束后保存。</dd></div>
              <div><dt>采后整理</dt><dd>添加回合备注、标记排除并转换数据集，然后交给质检流程。</dd></div>
            </dl>
          </div>
        </section>
      </div>
    </div>
  );
}
