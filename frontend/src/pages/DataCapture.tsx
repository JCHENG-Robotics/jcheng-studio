import { useAuth } from "../components/AuthGate";
import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api } from "../api/client";
import { CaptureConsole } from "../features/dataset-qc/CaptureConsole";
import { captureKey, integrated } from "../workbenchNavigation";
import { CollectionWorkspace } from "../features/dataset-qc/CollectionWorkspace";
import { OrinCaptureSession } from "./OrinCaptureSession";

const DEFAULT_TARGET = "orin-ckw";

function CollectionLive() {
  const [search, setSearch] = useSearchParams();
  const [targets, setTargets] = useState<Awaited<ReturnType<typeof api.captureTargets>>["targets"]>();
  const [problem, setProblem] = useState("");
  const [refresh, setRefresh] = useState(0);

  useEffect(() => {
    let current = true;
    setTargets(undefined);
    setProblem("");
    api.captureTargets()
      .then((payload) => { if (current) setTargets(payload.targets); })
      .catch(() => { if (current) setProblem("无法读取采集主机列表。"); });
    return () => { current = false; };
  }, [refresh]);

  const requested = search.get("target") ?? sessionStorage.getItem(captureKey) ?? DEFAULT_TARGET;
  const target = targets?.find((item) => item.id === requested);
  const unavailable = targets && !target;
  const selected = target?.id ?? requested;
  useEffect(() => {
    if (target) sessionStorage.setItem(captureKey, target.id);
  }, [target]);
  const select = (value: string) => setSearch((previous) => {
    const next = new URLSearchParams(previous);
    next.set("target", value);
    return next;
  });

  return <>
    <section className="qc-panel qc-ops-panel" aria-label="采集主机">
      <div className="qc-ops-body qc-capture-target-bar">
        <label>采集主机
          <select aria-label="采集主机" value={selected} disabled={!targets} onChange={(event) => select(event.target.value)}>
            {unavailable && <option value={requested} disabled>请选择采集主机</option>}
            {(targets ?? [{ id: selected, label: "正在读取采集主机", configured: false }]).map((item) =>
              <option key={item.id} value={item.id}>{item.label}{targets && !item.configured ? "（待接入）" : ""}</option>)}
          </select>
        </label>
        {problem && <div role="alert">{problem} <button className="qc-button" onClick={() => setRefresh((n) => n + 1)}>重试</button></div>}
        {unavailable && <span role="alert">原采集主机不可用，请手动选择。</span>}
        {integrated() && <Link className="qc-button" to="/data-review?view=batches">查看采集批次</Link>}
      </div>
    </section>
    {unavailable ? null : target?.configured
      ? <OrinCaptureSession key={target.id} target={target.id} label={target.label} />
      : <CaptureConsole ercsCapture={target?.id === "titan-agx"} handCamera={target?.id === "orin-ckw"}
          singleWrist={target?.id === "thor" || target?.id === "orin-ti5robot"}
          singleArmObservation={target?.id === "orin-ti5robot"}
          detail={target?.id === "orin-ckw" ? "本机 · ckw · PiPER 单臂 + 灵巧手" : undefined}
          heading={target ? `${target.label} · 待接入` : "正在读取采集主机"} />}
  </>;
}

export function DataCapture() {
  const collector = useAuth().actor?.role === "collector";
  return <CollectionWorkspace homeTo="/" live={<CollectionLive />}>
    {!collector && <>
      <Link className="qc-button qc-top-secondary" to="/">设备选择</Link>
      {integrated() ? <Link className="qc-button" to="/data-review?view=catalog">数据总库</Link> :
        <Link className="qc-button" to="/data-review">数据审查工作台</Link>}
    </>}
  </CollectionWorkspace>;
}
