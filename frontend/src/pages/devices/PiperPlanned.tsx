import { Link } from "react-router-dom";
import type { DeviceEntry, DeviceFunction } from "../../api/types";
import { Card, StatusChip } from "../../components/ui";
import { DeviceStatusChip } from "../../devices/ui";

interface Plan {
  headline: string;
  howItWorks: string[];
  guards: string[];
}

const PLANS: Record<string, Plan> = {
  teach: {
    headline: "leader 只读捕获关节轨迹，leader 永不进入控制回路。",
    howItWorks: [
      "操作员侧的捕获进程读取 leader 关节反馈，写入 joint trajectory、provenance 与 seal。",
      "捕获进程不使能 leader、不下发运动命令；leader 没有运动权威。",
      "轨迹先落盘，再由 P3b 的离线回放做安全判定；捕获本身不执行运动。",
    ],
    guards: [
      "leader 零下发：静态扫描 + 运行时证据。",
      "捕获数据带时间戳、关节顺序、配置哈希与操作者身份。",
      "任何实机捕获需要逐次、显式的操作员授权。",
    ],
  },
  replay: {
    headline: "离线回放只做安全判定，不直接执行运动。",
    howItWorks: [
      "复用 SafetySupervisor 对每一帧做判定，输出与在线执行一致的决策。",
      "决策一致率必须 100%；任何偏差都要作为缺陷处理。",
      "回放路径不具备硬件写权限；执行仍由 P3c 的受监督执行器完成。",
    ],
    guards: [
      "回放默认不发命令；与设备连接的进程不得导入回放执行路径。",
      "关节空间限位来自运行时 robot-profile，不来自本目录。",
      "判定结果、输入轨迹与版本一起归档。",
    ],
  },
  execute: {
    headline: "只经 ExecuteMotion 的受监督执行；逐帧确认，停止中止在飞帧。",
    howItWorks: [
      "轨迹以 JOINT_TRAJECTORY 提交给系统的唯一运动入口。",
      "系统层应用租约、deadman、限位与停止锁存；Studio 只转发意图。",
      "每个轨迹点由 CAN 读数确认；停止请求中止在飞帧，不继续排队。",
      "结果未知时锁存 MOTION_OUTCOME_UNKNOWN，需人工确认后才能继续。",
    ],
    guards: [
      "Studio 不持有租约、不直接下发 CAN、不发布 ROS 话题。",
      "PiPER X 无抱闸：软件停止后臂可能缓降，物理断电仍是最终防护。",
      "执行前必须完成 P2 只读与 P3b 回放，并记录实机证据。",
    ],
  },
};

export function PiperPlanned({
  device,
  item,
}: {
  device: DeviceEntry;
  item: DeviceFunction;
}) {
  const plan = PLANS[item.id] ?? {
    headline: item.description,
    howItWorks: [item.description],
    guards: [item.detail],
  };

  return (
    <div className="page">
      <div className="banner banner-warning">
        <DeviceStatusChip status={item.status} detail={item.detail} />
        <span>{item.detail}</span>
        {item.phase && (
          <StatusChip tone="info" label={`阶段 ${item.phase}`} detail={item.phase} />
        )}
      </div>

      <Card title={item.title} subtitle={item.description}>
        <p className="device-plan-headline">{plan.headline}</p>
        <div className="grid grid-2">
          <div>
            <h3 className="device-subheading">计划中的工作方式</h3>
            <ol className="device-step-list">
              {plan.howItWorks.map((step) => (
                <li key={step}>
                  <span>{step}</span>
                </li>
              ))}
            </ol>
          </div>
          <div>
            <h3 className="device-subheading">安全前置</h3>
            <ul className="device-check-list">
              {plan.guards.map((guard) => (
                <li key={guard}>{guard}</li>
              ))}
            </ul>
          </div>
        </div>
      </Card>

      <Card title="现在可以做什么" subtitle="不依赖未实现运行面的入口">
        <div className="device-plan-links">
          <Link className="link-button" to={`/devices/${device.id}`}>
            总览与阶段前置
          </Link>
          <Link className="link-button" to={`/devices/${device.id}/profile`}>
            设备档案与来源
          </Link>
          <Link className="link-button" to={`/devices/${device.id}/joints`}>
            关节与登记限位
          </Link>
          <Link className="link-button" to={`/devices/${device.id}/diagnostics`}>
            传输与网关诊断
          </Link>
        </div>
        <p className="footnote">
          该入口保留而不是隐藏：功能是否可用由状态表达，操作员始终能看到设备能做什么、
          缺什么。
        </p>
      </Card>
    </div>
  );
}
