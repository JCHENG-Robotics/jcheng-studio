import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { DeviceEntry } from "../../api/types";
import { vlaClient, type VlaAction, type VlaInventory, type VlaOutput } from "../../api/vla";
import { Button, Card, KeyValue, StatusChip } from "../../components/ui";
import "./VlaWorkspace.css";

const messages = {
  load: "正在加载权重，首次加载需要一些时间…",
  unload: "正在卸载模型…",
  infer: "正在计算动作块…",
  preflight: "正在检查实机准入…",
  execute: "正在向系统网关提交任务…",
  list: "正在读取主机状态…",
};

function describe(error: unknown) {
  return error instanceof Error ? error.message : "主机未响应，请刷新状态。";
}

export default function VlaWorkspace({ device }: { device: DeviceEntry }) {
  const client = useMemo(() => vlaClient(device.id), [device.id]);
  const [inventory, setInventory] = useState<VlaInventory>();
  const [selection, setSelection] = useState("");
  const [task, setTask] = useState("");
  const [output, setOutput] = useState<VlaOutput>();
  const [pending, setPending] = useState<VlaAction | "list" | null>("list");
  const [problem, setProblem] = useState("");
  const [notice, setNotice] = useState("");
  const [updated, setUpdated] = useState("");
  const [authorization, setAuthorization] = useState("");
  const [confirmedDevice, setConfirmedDevice] = useState("");
  useEffect(() => {
    if (!confirmedDevice) return;
    const timer = window.setTimeout(() => setConfirmedDevice(""), 15 * 60_000);
    return () => window.clearTimeout(timer);
  }, [confirmedDevice]);
  const mounted = useRef(false);
  const busy = useRef(false);

  const refresh = useCallback(async () => {
    const next = await client.list();
    if (!mounted.current) return;
    setInventory(next);
    if (next.busy || !next.capture_unknown) setConfirmedDevice("");
    setUpdated(new Date().toLocaleTimeString("zh-CN", { hour12: false }));
    setSelection(previous => next.loaded?.id ?? next.models.find(m => m.id === previous && !m.reason)?.id ??
      next.models.find(m => !m.reason)?.id ?? "");
    if (!next.loaded || next.busy || !next.capture_idle || !next.gateway_configured ||
        next.loaded.gpu_warning || !next.models.some(m => m.id === next.loaded?.id && !m.reason)) {
      setAuthorization("");
    }
    if (!next.loaded) setOutput(undefined);
  }, [client]);

  const reload = useCallback(async () => {
    if (busy.current) return;
    busy.current = true;
    setPending("list");
    setNotice("");
    setOutput(undefined);
    setProblem("");
    setAuthorization("");
    try {
      await refresh();
    } catch (error) {
      setConfirmedDevice("");
      setInventory(undefined);
      setProblem(describe(error));
    } finally {
      busy.current = false;
      setPending(null);
    }
  }, [refresh]);

  useEffect(() => {
    mounted.current = true;
    void reload();
    return () => { mounted.current = false; };
  }, [reload]);

  useEffect(() => {
    if (!authorization) return;
    const timer = window.setTimeout(() => setAuthorization(""), 15000);
    return () => window.clearTimeout(timer);
  }, [authorization]);

  useEffect(() => {
    if (!inventory?.loaded || pending) return;
    const timer = window.setTimeout(() => void reload(), 901000);
    return () => window.clearTimeout(timer);
  }, [inventory, pending, reload]);

  const models = inventory?.models ?? [];
  const selected = models.find(m => m.id === selection);
  const loaded = inventory?.loaded;
  const manual = inventory?.capture_unknown && confirmedDevice === device.id;
  const idle = !!inventory && !inventory.busy && (inventory.capture_idle || manual);
  const canInfer = !pending && idle && !!loaded && loaded.id === selected?.id && !selected.reason && !!task.trim();
  const canCheck = canInfer && inventory?.capture_idle && inventory.gateway_configured && !loaded?.gpu_warning;
  const blocked = !inventory ? "等待主机状态" :
    !inventory.gateway_configured ? "未配置该主机的 VLA 实机网关" :
    loaded?.gpu_warning ? "GPU 兼容性待核实" :
    !inventory.capture_idle || !idle ? "设备或推理主机未确认空闲" :
    !loaded ? "请先加载权重" : !task.trim() ? "请先填写任务" :
    authorization ? "准入已通过，需要现场操作员确认" : "尚未获得本次实机授权";

  async function act(action: VlaAction) {
    if (busy.current || !selection) return;
    if (action === "load" && !window.confirm("在 " + client.label + " 加载权重？\n" + selected?.name +
        "\n仅占用推理资源，不会连接设备。")) return;
    if (action === "unload" && !window.confirm("卸载 " + client.label + " 上由 Studio 加载的模型？")) return;
    if (action === "execute" && (!authorization || !window.confirm(
      "实机任务将产生运动。请再次确认现场已清空、监护人员在场且停止措施可用。\n" +
      client.label + "\n" + selected?.name + "\n任务 · " + task.trim() + "\n确认提交本次任务？"
    ))) return;
    busy.current = true;
    setPending(action);
    setProblem("");
    setNotice("");
    setAuthorization("");
    if (action === "infer" || action === "load" || action === "unload") setOutput(undefined);
    try {
      const response = await client.send(action, selection,
        action === "load" || action === "unload" ? undefined : task.trim(),
        action === "execute" ? authorization : undefined,
        manual && (action === "load" || action === "infer") ? true : undefined);
      if (!mounted.current) return;
      if (action === "preflight" && response.confirmation) setAuthorization(response.confirmation);
      if (action === "execute") setNotice("网关已接收请求 " + response.request_id + "，执行结果以系统报告为准。");
      if (action === "infer" && response.output) setOutput(response.output);
      if (action === "unload") setNotice("模型已卸载。");
    } catch (error) {
      setProblem((action === "execute" ? "请先到系统网关核对任务状态，勿重复提交。" : "") + describe(error));
    } finally {
      if (mounted.current) {
        try { await refresh(); }
        catch (error) {
          setConfirmedDevice("");
          setInventory(undefined);
          setAuthorization("");
          setProblem(previous => previous || describe(error));
        }
      }
      busy.current = false;
      setPending(null);
    }
  }

  return <div className="page vla">
    {problem && <div className="banner banner-warning" role="alert">{problem}</div>}
    {loaded && !selected && <div className="banner banner-warning" role="alert">
      驻留模型的权重文件已变化，请先卸载模型后再重新选择。
    </div>}
    {loaded?.gpu_warning && <div className="banner banner-warning" role="alert">
      PyTorch 报告 GPU 兼容性警告。可离线试推理，实机执行已禁用。
    </div>}
    {inventory?.busy && <div className="banner banner-warning" role="alert">
      {inventory.busy} 正在使用此主机。请等待作业结束，Studio 不会接管或停止它。
    </div>}
    {inventory && !inventory.capture_idle && <div className="banner banner-warning">
      {!inventory.capture_unknown ? "设备服务已连接、正在使用或状态异常，请检查采集页面。" :
        inventory.busy ? "请等待主机空闲后刷新。" : <>
          {manual ? "已手动确认空闲，仅允许加载模型和推理，15 分钟后失效。" : "无法获取设备空闲状态。请先确认无人使用设备。"}
          <Button variant="secondary" disabled={!!pending} onClick={() => {
            if (manual) setConfirmedDevice("");
            else if (window.confirm(client.label + "：确认设备已断开，且没有采集、转换或其他作业？\n仅本页加载和推理有效，有效期 15 分钟，不授权实机运动。")) {
              setConfirmedDevice(device.id);
            }
          }}>{manual ? "撤销确认" : "我已确认空闲"}</Button>
        </>}
    </div>}
    <Card title="VLA 推理" subtitle={client.label + " · π0.5"}
      actions={<><StatusChip tone={loaded ? "ok" : "neutral"}
          label={!inventory ? "状态未知" : loaded ? "模型已加载" : "未加载模型"} />
        <Button disabled={!!pending} onClick={reload}>刷新状态</Button></>}>
      <div className="vla-model">
        <label>本机权重
          <select value={selection} disabled={!!pending || !!loaded || !models.length}
            onChange={event => { setSelection(event.target.value); setProblem(""); setNotice(""); }}>
            {loaded && !selected && <option value={loaded.id}>驻留模型 · 权重已变化</option>}
            {!selection && <option value="">暂无匹配的权重</option>}
            {models.map(m => <option key={m.id} value={m.id} disabled={!!m.reason}>
              {m.name}{m.reason ? " · " + m.reason : ""}
            </option>)}
          </select>
        </label>
        <Button variant={loaded ? "secondary" : "primary"} disabled={!!pending || (!loaded && (!idle || !selected || !!selected.reason))}
          onClick={() => void act(loaded ? "unload" : "load")}>{loaded ? "卸载模型" : "加载权重"}</Button>
      </div>
      <div className="device-fact-grid">
        <div className="device-fact"><span>兼容权重</span><strong>{inventory ? models.filter(m => !m.reason).length + " / " + models.length : "—"}</strong></div>
        <div className="device-fact"><span>文件大小</span><strong>{selected ? (selected.bytes / 2 ** 30).toFixed(2) + " GiB" : "—"}</strong></div>
        <div className="device-fact"><span>计算精度</span><strong>{selected?.dtype ?? "—"}</strong></div>
        <div className="device-fact"><span>动作块</span><strong>{selected ? selected.steps + " 步 × " + selected.dimensions + " 维" : "—"}</strong></div>
      </div>
      <p className="vla-note">{updated && "状态更新于 " + updated + " · "}
        {loaded && "加载耗时 " + (loaded.elapsed_ms / 1000).toFixed(1) + " 秒 · "}
        {device.id === "agilex.piper-x-thor" ? "主臂用于示教，模型仅适配从臂。" : "当前适配单臂与夹爪。"}空闲 15 分钟后自动卸载。
      </p>
      {(pending || notice) && <p role="status" className="vla-message">{pending ? messages[pending] : notice}</p>}
    </Card>
    <div className="grid grid-2">
      <Card title="离线试推理" subtitle="使用合成俯视图、腕部图和零状态，不会读取相机或驱动机械臂。">
        <label>任务指令
          <textarea maxLength={200} rows={2} value={task} disabled={!!pending}
            onChange={event => { setTask(event.target.value.replace(/[\r\n]/g, " ")); setOutput(undefined); setAuthorization(""); }}
            placeholder="例如，整理桌面" />
        </label>
        <Button variant="primary" disabled={!canInfer} onClick={() => void act("infer")}>试推理</Button>
        {output && <div className="kv-list vla-output">
          <KeyValue label="输出形状">{output.shape.join(" × ")}</KeyValue>
          <KeyValue label="推理耗时">{output.elapsed_ms} ms</KeyValue>
          <KeyValue label="归一化范围">{output.min} 至 {output.max}</KeyValue>
          <KeyValue label="首步预测">{output.first.join(" · ")}</KeyValue>
        </div>}
      </Card>
      <Card title="实机执行" subtitle="独立的现场授权流程，试推理输出不会用于实机执行。"
        actions={<StatusChip tone={authorization ? "warning" : "neutral"} label={authorization ? "等待确认" : "未授权"} />}>
        <div className="kv-list">
          <KeyValue label="执行主机">{client.label}</KeyValue>
          <KeyValue label="任务指令">{task.trim() || "未填写"}</KeyValue>
          <KeyValue label="准入状态">{blocked}</KeyValue>
        </div>
        <div className="vla-actions">
          <Button disabled={!canCheck} onClick={() => void act("preflight")}>检查实机条件</Button>
          <Button variant="danger" disabled={!canCheck || !authorization}
            onClick={() => void act("execute")}>确认实机执行</Button>
        </div>
        <p className="vla-note">系统须核验现场授权、模型、反馈、相机、租约及停止能力。确认仅对本次任务有效。</p>
      </Card>
    </div>
  </div>;
}
