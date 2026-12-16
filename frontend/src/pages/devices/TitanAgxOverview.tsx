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

const domainNames = {
  LEFT_ARM: "左臂", RIGHT_ARM: "右臂",
  LEFT_GRIPPER: "左夹爪", RIGHT_GRIPPER: "右夹爪",
  BODY: "躯干", NECK: "颈部", CHASSIS: "底盘",
};

const healthLabels: Record<string, string> = {
  OK: "正常", DEGRADED: "降级", FAULT: "故障", DISABLED: "已禁用", OFFLINE: "离线",
};

const mirrorReasons: Record<string, string> = {
  never_connected: "尚未与 ERCS 建立连接",
  disconnected: "与 ERCS 的连接已断开",
  upstream_timeout: "读取 ERCS 超时",
  clock_skew: "时钟偏差超出允许范围",
};

function timeLabel(value?: string | null) {
  if (!value) return "—";
  const date = new Date(value);
  return Number.isFinite(date.getTime()) ? date.toLocaleString("zh-CN", { hour12: false }) : "—";
}

function feedbackAge(ns?: number | null) {
  if (!ns) return "未知";
  return ns < 1e9 ? `${(ns / 1e6).toFixed(1)} ms` : `${(ns / 1e9).toFixed(2)} s`;
}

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
  const softwareEstop = operator?.software_estop;
  const chassisDisabled = operator?.chassis_policy_disabled === true || operator?.chassis_configured === false
    || operator?.domain_status?.CHASSIS?.enabled === false || operator?.domains.CHASSIS === "DISABLED";
  const chassisDetail = [
    operator?.chassis_policy_disabled === true ? "当前控制会话策略禁用底盘" : null,
    operator?.chassis_configured === false ? "本次运行未配置底盘后端" : null,
  ].filter(Boolean).join("；") || "ERCS 报告底盘已禁用，具体原因未提供";

  return (
    <div className="page">
      <Card title="ERCS 控制服务" subtitle="来源：ERCS Operator → Native 控制服务" actions={
        <StatusChip tone={operator?.core_running && operator.native_available ? "ok" : "warning"}
          label={operatorProblem ? "状态不可用" : !operator ? "正在读取"
            : reported(operator.core_running, "Core 运行中", "Core 未运行")} />
      }>
        {operatorProblem && <p role="status">{operatorProblem}</p>}
        <div className="kv-list">
          <KeyValue label="Studio 读取时间">{timeLabel(operator?.observed_at)}</KeyValue>
          <KeyValue label="Native 状态读取">{reported(operator?.native_available, "可读", "不可用")}</KeyValue>
          <KeyValue label="手动控制就绪">{reported(operator?.reported_manual_ready, "Operator 报告就绪", "Operator 报告未就绪")}</KeyValue>
        </div>
      </Card>
      <Card title="NRP 只读镜像" subtitle="来源：NRP Observer" actions={
        <StatusChip tone={current ? "ok" : "warning"}
          label={current ? "镜像已连接" : !status ? (problem ? "镜像不可用" : "正在读取")
            : status.connected ? "镜像过期" : "镜像未连接"} />
      }>
        {problem && <p role="status">{problem}</p>}
        <div className="kv-list">
          <KeyValue label="最近成功采样">{timeLabel(status?.as_of)}</KeyValue>
          {status && !current && <KeyValue label="镜像详情">
            {(status.reason && mirrorReasons[status.reason]) || "当前没有新鲜的镜像数据"}
          </KeyValue>}
          <KeyValue label="录制回合">{current ? status.episode_state ?? "未知" : "未知"}</KeyValue>
        </div>
      </Card>
      <Card title="急停与运动门禁" subtitle="来源：ERCS Operator → Native Safety">
        <div className="kv-list">
          <KeyValue label="软件急停">{softwareEstop ? softwareEstopLabels[softwareEstop] : "未知"}</KeyValue>
          <KeyValue label="物理急停按钮反馈">{reported(operator?.physical_estop, "已触发", "未触发")}</KeyValue>
          <KeyValue label="ERCS 运动门禁">{reported(operator?.motion_blocked, "已阻止", "未报告阻止")}</KeyValue>
        </div>
      </Card>
      <Card title="设备域状态" subtitle="来源：ERCS Operator → Native Health · 反馈年龄为读取时的设备回报">
        {chassisDisabled && <p><strong>底盘禁用原因</strong> {chassisDetail}。{
          operator?.domain_status?.CHASSIS?.detail ? ` ERCS：${operator.domain_status.CHASSIS.detail}` : ""
        }</p>}
        <div className="table-wrap" role="region" aria-label="设备域状态表" tabIndex={0}>
          <table className="data-table">
            <thead><tr>
              <th scope="col">设备域</th><th scope="col">状态</th><th scope="col">连接</th>
              <th scope="col">启用</th><th scope="col">反馈年龄</th>
            </tr></thead>
            <tbody>{Object.entries(domainNames).map(([name, label]) => {
              const domain = operator?.domain_status?.[name];
              const level = operator?.domains[name];
              const disabled = domain?.enabled === false || (name === "CHASSIS" && chassisDisabled);
              return <tr key={name}>
                <th scope="row">{label}</th>
                <td>{disabled ? "已禁用" : domain?.fault ? "故障" : level ? healthLabels[level] ?? level : "未知"}</td>
                <td>{reported(domain?.connected, "已连接", "未连接")}</td>
                <td>{reported(disabled ? false : domain?.enabled, "已启用", "已禁用")}</td>
                <td>{feedbackAge(domain?.feedback_age_ns)}</td>
              </tr>;
            })}</tbody>
          </table>
        </div>
      </Card>
      <Card title="设备操控" subtitle="使用 AGX 原有 ERCS Operator">
        <p>双臂、夹爪、机身、头部和底盘操作由 ERCS 检查授权、租约与安全状态。</p>
        <Link className="button button-primary" to="/devices/rokae.ar5/control">进入机器人控制</Link>
        {status && <a className="button" href={status.workbench_url} target="_blank" rel="noreferrer">
          打开原生 NRP 工作台
        </a>}
      </Card>
    </div>
  );
}
