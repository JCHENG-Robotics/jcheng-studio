import { useEffect, useState } from "react";
import { reviewHref } from "../../workbenchNavigation";
import "./Intake.css";

export const stages = {
  waiting: "等待入库", registered: "已入库", queued: "待派发", review: "审核中", approval: "复审待批",
  partial: "部分已审", done: "已审完", stale: "版本待核对", offline: "等待扫描", blocked: "索引异常",
};
type Choice = { dataset: string; title: string; version: string; first: number; episodes: number[] };
type Item = {
  id: number; batchId: string; revision: string; target: string; stage: keyof typeof stages; count: number;
  created: string; requester?: string; frames: number; choices?: Choice[]; reference?: string; manager?: string;
  dataset?: string; version?: string; title?: string; episodes?: number[]; progress?: { done: number };
};
type Data = { requests: Item[]; available: boolean };
const labels: Record<string, string> = { "orin-ckw": "本机 ckw", "orin-ti5robot": "Orin", thor: "Thor", "titan-agx": "钛虎 AGX" };
const api = "/_studio-lan/intake";

export function useIntake(enabled: boolean) {
  const [data, setData] = useState<Data>();
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const [reload, setReload] = useState(0);
  useEffect(() => {
    if (!enabled) return;
    const controller = new AbortController();
    let timer: number;
    const read = async () => {
      try {
        if (document.hidden) return;
        const response = await fetch(api, { cache: "no-store", signal: controller.signal });
        if (response.status === 401) window.dispatchEvent(new Event("studio:auth-required"));
        if (!response.ok) throw new Error();
        const result: Data = await response.json();
        if (!controller.signal.aborted) { setData(result); setError(""); }
      } catch {
        if (!controller.signal.aborted) { setData(undefined); setError("无法读取入库申请，请刷新重试。"); }
      } finally { if (!controller.signal.aborted) timer = window.setTimeout(read, 15000); }
    };
    void read();
    return () => { controller.abort(); window.clearTimeout(timer); };
  }, [enabled, reload]);
  async function submit(body: Record<string, unknown>, message: string) {
    if (busy) return;
    setBusy(true); setNotice("");
    try {
      const response = await fetch(api, { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body) });
      if (response.status === 401) window.dispatchEvent(new Event("studio:auth-required"));
      const result = await response.json();
      setNotice(response.ok ? message : result.detail || "登记失败，请刷新重试。");
    } catch { setNotice("提交结果尚未确认，请刷新核对申请记录。"); }
    finally { setBusy(false); setReload(n => n + 1); }
  }
  return { data, error, notice, busy, submit, refresh: () => setReload(n => n + 1) };
}
export type Intake = ReturnType<typeof useIntake>;

export function Apply({ intake, target, batchId, revision }: {
  intake: Intake; target: string; batchId: string; revision: string;
}) {
  if (!intake.data) return null;
  const row = intake.data.requests.find(item => item.batchId === batchId && item.revision === revision);
  if (row) return <strong>#{row.id} · {stages[row.stage]}</strong>;
  return <button className="qc-button" type="button" disabled={intake.busy}
    onClick={() => void intake.submit({ action: "request", target, batchId, revision }, "申请已登记。原件保留在采集端，等待外部入库。")}>
    申请入库</button>;
}

function Confirm({ item, intake }: { item: Item; intake: Intake }) {
  const [selected, setSelected] = useState("");
  const choices = item.choices ?? [];
  // Bind to actual identities so a rescan cannot silently change a selected row.
  const key = (choice: Choice) => JSON.stringify([choice.dataset, choice.version, choice.first]);
  const chosen = choices.find(c => key(c) === selected);
  if (!intake.data?.available) return <span>共享扫描暂不可用，请检查后台服务。</span>;
  if (!choices.length) return <span>尚无帧数相符的回合。外部入库后请刷新。</span>;
  return <details>
    <summary>核对入库记录</summary>
    <form onSubmit={event => {
      event.preventDefault();
      if (!chosen) return;
      const reference = new FormData(event.currentTarget).get("reference");
      void intake.submit({ action: "confirm", id: item.id, batchId: item.batchId, target: item.target,
        revision: item.revision, dataset: chosen.dataset, version: chosen.version, first: chosen.first, reference },
      "关联已登记。可在任务池核对审核进度。");
    }}>
      <label>共享数据集与回合
        <select required value={chosen ? selected : ""} onChange={event => setSelected(event.target.value)}>
          <option value="">请按外部入库记录选择</option>
          {choices.map(c => <option key={key(c)} value={key(c)}>{c.title} · {c.episodes.length === 1 ? "回合 " + c.first : c.episodes.length + " 个回合"}</option>)}
        </select>
      </label>
      {chosen && <small>{chosen.dataset} · 版本 {chosen.version.slice(0, 12)}</small>}
      <label>入库凭据<input required minLength={3} maxLength={512} name="reference" placeholder="外部入库清单或工单编号" /></label>
      <label><input type="checkbox" required key={selected} /> 已按凭据核实来源与对应回合。帧数仅用于筛选。</label>
      <button className="qc-button" disabled={intake.busy || !chosen}>确认已入库</button>
    </form>
  </details>;
}

export function Requests({ intake, manage = false }: { intake: Intake; manage?: boolean }) {
  const rows = intake.data?.requests ?? [];
  const [waiting, setWaiting] = useState(false);
  const visible = rows.filter(r => !waiting || r.stage === "waiting");
  return <section className="qc-panel qc-ops-panel qc-intake">
    <div className="qc-ops-heading"><h2>{manage ? "入库核对" : "入库申请"}</h2>
      <div className="qc-inline-actions">{rows.length > 0 && <label>
        <input type="checkbox" checked={waiting} onChange={e => setWaiting(e.target.checked)} /> 只看等待入库</label>}
        <button type="button" className="qc-button" onClick={intake.refresh}>刷新申请</button>
      </div>
    </div>
    <div className="qc-ops-body">
      {intake.notice && <p role="status">{intake.notice}</p>}
      {intake.error ? <p role="alert">{intake.error}</p> : !intake.data ? <p>正在读取申请…</p> :
        !visible.length && <p>{waiting ? "没有等待入库的申请。" : manage
          ? "暂无申请。采集人员提交后，在这里核对已经写入共享库的回合。"
          : "展开采集端的已保存回合，选择「申请入库」。申请只登记来源和版本，原件留在采集端。"}</p>}
      {visible.map(row => <article key={row.id}>
        <div><strong>#{row.id}　{labels[row.target]}</strong>
          <span>{row.count} 个回合 · {row.frames.toLocaleString("zh-CN")} 帧</span>
          <small title={row.batchId}>批次 {row.batchId.slice(0, 12)} · 版本 {row.revision.slice(0, 10)}</small>
          <small>{row.requester} {new Date(row.created).toLocaleString("zh-CN")}</small>
        </div>
        <div><strong className={"qc-intake-" + row.stage}>{stages[row.stage]}</strong>
          {row.progress && <span>已完成 {row.progress.done} / {row.count} 个回合</span>}
          {row.title && <span>{row.title} · {row.episodes?.length === 1 ? "回合 " + row.episodes[0] : row.count + " 个回合"}</span>}
          {row.reference && <small>{row.manager} 核对 · {row.reference}</small>}
          {row.stage === "waiting" && manage && <Confirm item={row} intake={intake} />}
          {row.stage === "waiting" && !manage && row.requester && <a href={reviewHref("delivery")}>前往入库核对</a>}
          {row.dataset && row.version && <div className="qc-inline-actions">
            <a href={reviewHref("pool", {dataset:row.dataset, revision:row.version})}>共享任务池</a>
            <a href={reviewHref("frames", {dataset:row.dataset, revision:row.version})}>帧级诊断</a>
          </div>}
        </div>
        <div>{(row.stage === "waiting" || manage) && <button type="button" className="qc-button" disabled={intake.busy}
          onClick={() => {
            const open = row.stage === "waiting";
            if (window.confirm(open ? "撤回本次申请？原件不受影响。" : "解除这条关联？共享库和已有审核结果均保留。"))
              void intake.submit({ action: open ? "withdraw" : "unlink", id: row.id }, open ? "申请已撤回。" : "已解除关联。");
          }}>{row.stage === "waiting" ? "撤回申请" : "解除关联"}</button>}</div>
      </article>)}
    </div>
  </section>;
}
