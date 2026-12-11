import { useEffect, useState } from "react";
import { api, type AgxReadout, type AgxReadoutData } from "../../api/client";
import { Button, Card, KeyValue } from "../../components/ui";

const sections: Record<AgxReadout, string> = {
  tasks: "本地任务",
  jobs: "本地 Job",
  weights: "权重服务",
  business: "RESS 业务服务",
  diagnostics: "只读诊断目录",
  settings: "设置版本",
};

const labels: Record<string, string> = {
  listening: "服务监听", model_loaded: "模型已载入", backend: "推理后端",
  precision: "精度", state: "运行状态", inference: "推理可达",
  commerce: "业务接口可达", generation: "设置版本", updated_at: "更新时间",
};

function display(value: string | number | boolean | null) {
  return typeof value === "boolean" ? value ? "是" : "否" : value ?? "—";
}

export function TitanAgxMonitor() {
  const [section, setSection] = useState<AgxReadout>("tasks");
  const [revision, reload] = useState(0);
  const [data, setData] = useState<AgxReadoutData>();
  const [problem, setProblem] = useState("");
  useEffect(() => {
    const controller = new AbortController();
    setData(undefined);
    setProblem("");
    api.agxReadout(section, controller.signal).then((value) => {
      if (!controller.signal.aborted) setData(value);
    }).catch((error: unknown) => {
      if (!controller.signal.aborted) setProblem(error instanceof Error ? error.message : "无法读取 NRP 状态。");
    });
    return () => controller.abort();
  }, [section, revision]);

  return <div className="page">
    <Card title="NRP 运行监控" actions={<Button onClick={() => reload((value) => value + 1)}>刷新</Button>}>
      <div className="form-grid">
        <label className="field">查看<select className="input" value={section} onChange={(event) => setSection(event.target.value as AgxReadout)}>
          {Object.entries(sections).map(([id, name]) => <option key={id} value={id}>{name}</option>)}
        </select></label>
      </div>
      {problem && <p role="status">{problem}</p>}
      {!data && !problem && <p role="status">正在读取{sections[section]}…</p>}
      {data?.records && (data.records.length ? <div className="table-wrap"><table>
        <thead><tr><th scope="col">编号</th><th scope="col">类型</th><th scope="col">状态</th><th scope="col">更新时间</th></tr></thead>
        <tbody>{data.records.map((row) => <tr key={row.task_id ?? row.job_id}>
          <th scope="row">{row.task_id ?? row.job_id}</th><td>{row.kind ?? "—"}</td>
          <td>{row.state ?? "—"}</td><td>{row.updated_at ?? "—"}</td>
        </tr>)}</tbody>
      </table></div> : <p>暂无记录。</p>)}
      {data?.fields && <div className="kv-list">{Object.entries(data.fields).map(([key, value]) =>
        <KeyValue key={key} label={labels[key] ?? key}>{display(value)}</KeyValue>)}</div>}
      {data?.diagnostics && (data.diagnostics.length ? <ul>{data.diagnostics.map((item) => <li key={item}>{item}</li>)}</ul> : <p>暂无可用诊断。</p>)}
    </Card>
  </div>;
}
