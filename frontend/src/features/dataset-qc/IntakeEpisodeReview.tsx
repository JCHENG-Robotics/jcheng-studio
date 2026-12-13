import { useEffect, useState, type FormEvent } from "react";

type Review = { id: number; actor: string; decision: string; reason: string; at: string };
type ReviewState = { history: Review[]; approved: boolean; issueFlags: string[]; owner: string | null };
const labels: Record<string, string> = { pass: "通过", fail: "失败", pending: "待确认", approve: "准入训练", revoke: "撤销准入" };

export function IntakeEpisodeReview({ dataset, id, cameras }: { dataset: string; id: number; cameras: string[] }) {
  const [client] = useState(() => {
    const saved = sessionStorage.getItem("studio-intake-client");
    const value = saved ?? crypto.randomUUID();
    if (!saved) sessionStorage.setItem("studio-intake-client", value);
    return value;
  });
  const [actor, setActor] = useState("");
  const [camera, setCamera] = useState(cameras[0]);
  const [state, setState] = useState<ReviewState>();
  const [notice, setNotice] = useState("");
  const [saving, setSaving] = useState(false);
  const query = new URLSearchParams({dataset, episode: String(id)});
  async function refresh() {
    const result = await fetch(`./api/episode?${query}`, {cache: "no-store"});
    if (!result.ok) throw new Error("读取审核记录失败");
    setState(await result.json() as ReviewState);
  }
  useEffect(() => {
    void refresh().catch(() => setNotice("读取审核记录失败"));
  }, [dataset, id]);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setSaving(true);
    try {
      const result = await fetch("./api/review", {
        method: "POST", headers: {"Content-Type":"application/json"},
        body: JSON.stringify({dataset, episode:id, previous:state?.history[0]?.id ?? null,
          actor, client, decision:form.get("decision"), reason:form.get("reason")}),
      });
      const response = await result.json();
      if (!result.ok) throw new Error(response.error ?? "保存失败");
      await refresh();
      setNotice("审核记录已保存");
    } catch (error) {
      setNotice(error instanceof Error ? error.message : "保存失败");
      void refresh().catch(() => undefined);
    } finally {
      setSaving(false);
    }
  }
  async function claim(release: boolean) {
    try {
      const result = await fetch("./api/claim", {
        method:"POST", headers:{"Content-Type":"application/json"},
        body:JSON.stringify({dataset, episode:id, actor, client, release}),
      });
      const response = await result.json();
      if (!result.ok) throw new Error(response.error ?? "认领失败");
      await refresh();
      setNotice(release ? "已释放回合" : "已认领，保留 15 分钟");
    } catch (error) {
      setNotice(error instanceof Error ? error.message : "认领失败");
    }
  }
  query.set("camera",camera);
  return <div>
    <label>相机 <select value={camera} onChange={(event) => setCamera(event.target.value)}>
      {cameras.map((item) => <option key={item}>{item}</option>)}
    </select></label>
    {camera && <video key={camera} controls preload="none" aria-label="5090 回合短片"
      style={{ width: "100%", maxWidth: 480 }} src={`./api/preview?${query}`} onError={() => setNotice("短片加载失败，请重新选择视角或刷新重试。")} />}
    {state && <>
      <p>{state.approved ? "已准入训练" : "等待训练准入"}</p>
      {state.issueFlags.length > 0 && <ul>{state.issueFlags.map((issue) => <li key={issue}>{issue}</li>)}</ul>}
      <form className="qc-ops-fields" onSubmit={submit}>
        <label>审核人 <input name="actor" required maxLength={80} value={actor} onChange={(event) => setActor(event.target.value)} /></label>
        <p>{state.owner ? `${state.owner} 已认领` : "可认领"}</p>
        <button type="button" className="qc-button" disabled={!actor.trim()} onClick={() => { void claim(false); }}>认领回合</button>
        {state.owner && <button type="button" className="qc-button" disabled={!actor.trim()} onClick={() => { void claim(true); }}>释放认领</button>}
        <label>结论 <select name="decision" defaultValue="pass">
          {Object.entries(labels).map(([value,label]) => <option key={value} value={value}>{label}</option>)}
        </select></label>
        <label>理由 <input name="reason" required maxLength={1000} /></label>
        <button type="submit" className="qc-button" disabled={saving}>保存审核</button>
      </form>
      <details><summary>审核历史 · {state.history.length} 条</summary>
        <ol>{state.history.map((record) => <li key={record.id}>
          {labels[record.decision]} · {record.actor} · {new Date(record.at).toLocaleString("zh-CN")} · {record.reason}
        </li>)}</ol>
      </details>
    </>}
    {notice && <p role="status">{notice}</p>}
  </div>;
}
