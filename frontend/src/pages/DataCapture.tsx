import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api/client";
import { useDeviceCatalog } from "../devices/DeviceCatalog";
import { CaptureConsole } from "../features/dataset-qc/CaptureConsole";
import { CollectionWorkspace } from "../features/dataset-qc/CollectionWorkspace";
import { OrinCaptureSession } from "./OrinCaptureSession";

const PIPER = "agilex.piper-x";

function CollectionLive() {
  const { catalog, consoles, loading, activate, switching, error } = useDeviceCatalog();
  const active = catalog?.devices.find((device) => device.id === PIPER)?.active;
  const [targets, setTargets] = useState<Awaited<ReturnType<typeof api.captureTargets>>["targets"]>();
  const [selected, select] = useState("orin-ckw");
  const [problem, setProblem] = useState("");
  const [refresh, setRefresh] = useState(0);

  useEffect(() => {
    let current = true;
    setTargets(undefined);
    if (active) {
      setProblem("");
      api.captureTargets().then((payload) => { if (current) setTargets(payload.targets); })
        .catch(() => { if (current) setProblem("无法读取采集主机列表。"); });
    }
    return () => { current = false; };
  }, [active, consoles?.context, refresh]);

  const target = targets?.find((item) => item.id === selected);
  if (!active) return <>
    <CaptureConsole heading={loading ? "正在读取设备目录" : "请选择 PiPER 采集控制台"} />
    {consoles?.consoles.some((console) => console.device_id === PIPER) &&
      <button className="qc-button" disabled={!!switching} onClick={() => void activate(PIPER).catch(() => {})}>
        切换到 PiPER 采集控制台
      </button>}
    {error && <p role="alert">{error}</p>}
  </>;

  return <>
    <section className="qc-panel qc-ops-panel" aria-label="采集主机">
      <div className="qc-ops-body qc-ops-form">
        <label>采集主机
          <select aria-label="采集主机" value={selected} disabled={!targets} onChange={(event) => select(event.target.value)}>
            {(targets ?? [{ id: "orin-ckw", label: "本机 · ckw", configured: false }]).map((item) =>
              <option key={item.id} value={item.id}>{item.label}{targets && !item.configured ? "（待接入）" : ""}</option>)}
          </select>
        </label>
        {problem && <div role="alert">{problem} <button className="qc-button" onClick={() => setRefresh((n) => n + 1)}>重试</button></div>}
      </div>
    </section>
    {target?.configured
      ? <OrinCaptureSession key={`${consoles?.context}:${target.id}`} target={target.id} label={target.label} />
      : <CaptureConsole ercsCapture={target?.id === "titan-agx"} handCamera={target?.id === "orin-ckw"}
          singleWrist={target?.id === "thor" || target?.id === "orin-ti5robot"}
          singleArmObservation={target?.id === "orin-ti5robot"}
          detail={target?.id === "orin-ckw" ? "本机 · ckw · PiPER 单臂 + 灵巧手" : undefined}
          heading={target ? `${target.label} · 待接入` : "正在读取采集主机"} />}
  </>;
}

export function DataCapture() {
  return <CollectionWorkspace homeTo="/" live={<CollectionLive />}>
    <Link className="qc-button qc-top-secondary" to="/">设备选择</Link>
    <Link className="qc-button" to="/data-review">数据审查工作台</Link>
  </CollectionWorkspace>;
}
