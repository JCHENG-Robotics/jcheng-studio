import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, ApiError } from "../../api/client";
import type { AgxNrpStatus, AgxOperatorStatus } from "../../api/types";
import { Card, KeyValue, StatusChip } from "../../components/ui";

function reported(value: boolean | null | undefined, yes: string, no: string) {
  if (value === true) return yes;
  if (value === false) return no;
  return "未知";
}

const softwareEstopLabels = {
  NORMAL: "未触发",
  LATCHED: "已锁存",
  RESET_READY: "待复位（仍闭锁）",
} as const;

export function TitanAgxOverview() {
  const [operator, setOperator] = useState<AgxOperatorStatus>();
  const [operatorProblem, setOperatorProblem] = useState<string>();
  const [status, setStatus] = useState<AgxNrpStatus>();
  const [problem, setProblem] = useState<string>();

  useEffect(() => {
    let stopped = false;
    let timer: ReturnType<typeof setTimeout>;
    async function refresh() {
      try {
        const next = await api.agxNrpStatus();
        if (!stopped) {
          setStatus(next);
          setProblem(undefined);
        }
      } catch (error) {
        if (!stopped) {
          setStatus(undefined);
          setProblem(error instanceof ApiError ? error.message : "无法读取 NRP 镜像。");
        }
      } finally {
        if (!stopped) timer = setTimeout(refresh, 1500);
      }
    }
    void refresh();
    return () => {
      stopped = true;
      clearTimeout(timer);
    };
  }, []);

  useEffect(() => {
    let stopped = false;
    let timer: ReturnType<typeof setTimeout>;
    async function refreshOperator() {
      try {
        const next = await api.agxOperatorStatus();
        if (!stopped) {
          setOperator(next);
          setOperatorProblem(undefined);
        }
      } catch (error) {
        if (!stopped) {
          setOperator(undefined);
          setOperatorProblem(error instanceof ApiError ? error.message : "无法读取 Operator 状态。");
        }
      } finally {
        if (!stopped) timer = setTimeout(refreshOperator, 2000);
      }
    }
    void refreshOperator();
    return () => {
      stopped = true;
      clearTimeout(timer);
    };
  }, []);

  const current = status?.connected && !status.stale;
  const softwareEstop = current ? status.software_estop : null;
  return (
    <div className="page">
      <Card title="ERCS 状态" subtitle="来源为 NRP 只读镜像" actions={
        <StatusChip tone={current ? "ok" : "warning"}
          label={current ? "镜像已连接" : !status ? (problem ? "镜像不可用" : "正在读取") : status.connected ? "镜像过期" : "ERCS 镜像未连接"} />
      }>
        {problem && <p role="status">{problem}</p>}
        <div className="kv-list">
          <KeyValue label="采样时间">{status?.as_of ?? "—"}</KeyValue>
          <KeyValue label="软件急停">{softwareEstop ? softwareEstopLabels[softwareEstop] : "未知"}</KeyValue>
          <KeyValue label="物理急停按钮反馈">{reported(current ? status.physical_estop : null, "已触发", "未触发")}</KeyValue>
          <KeyValue label="ERCS 运动门禁">{reported(current ? status.motion_blocked : null, "已阻止", "未报告阻止")}</KeyValue>
          <KeyValue label="录制回合">{current ? status.episode_state ?? "未知" : "未知"}</KeyValue>
        </div>
      </Card>
      <Card title="数据采集" subtitle="头部、左腕和右腕相机与 ERCS 回合">
        <Link className="button button-primary" to="/capture-workbench?target=titan-agx">打开钛虎 AGX 采集工作台</Link>
      </Card>
      <Card title="原生控制域状态" subtitle="直接读取 ERCS Operator">
        {operatorProblem && <p role="status">{operatorProblem}</p>}
        <div className="kv-list">
          <KeyValue label="手动控制就绪报告">{reported(operator?.reported_manual_ready, "Operator 报告就绪", "Operator 报告未就绪")}</KeyValue>
          <KeyValue label="物理急停按钮反馈">{reported(operator?.physical_estop, "已触发", "未触发")}</KeyValue>
          {Object.entries(operator?.domains ?? {}).map(([name, level]) =>
            <KeyValue key={name} label={name}>{level ?? "未知"}</KeyValue>
          )}
        </div>
      </Card>
      <Card title="设备操控" subtitle="使用 AGX 原有 ERCS Operator">
        <p>双臂、夹爪、机身、头部和底盘操作由 ERCS 检查授权、租约与安全状态。</p>
        {status && <a className="button" href={status.workbench_url} target="_blank" rel="noreferrer">
          打开原生 NRP 工作台
        </a>}
      </Card>
    </div>
  );
}
