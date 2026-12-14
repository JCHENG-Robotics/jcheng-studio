import { Link, NavLink } from "react-router-dom";
import type { DeviceEntry } from "../../api/types";
import { StatusDot } from "../../devices/ui";

export function DeviceSidebar({ device }: { device: DeviceEntry }) {
  return (
    <nav className="left-nav device-sidebar" aria-label={`${device.display_name} 功能`}>
      <Link to="/" className="device-back">
        ← 切换设备
      </Link>
      <div className="device-sidebar-title">
        <span className="device-vendor">{device.vendor}</span>
        <strong>{device.display_name}</strong>
        <span className="device-id mono">{device.id}</span>
      </div>

      <div className="device-nav-title">
        <span>功能</span>
        <span className="mono">{device.functions.length}</span>
      </div>
      {device.functions.map((item) => (
        <NavLink
          key={item.id}
          to={
            item.route
              ? `/devices/${device.id}/${item.route}`
              : `/devices/${device.id}`
          }
          end={item.route === ""}
          aria-label={item.title}
          className={({ isActive }) =>
            `nav-link device-nav-link${isActive ? " nav-link-active" : ""}`
          }
          title={`${item.capability_title} · ${item.status}`}
        >
          <StatusDot status={item.status} />
          <span className="device-nav-label">{item.title}</span>
          {item.phase && <span className="device-nav-phase">{item.phase}</span>}
        </NavLink>
      ))}

      <div className="nav-note">
        <strong>功能由能力决定</strong>
        <p>{device.capability_details.map((item) => item.title).join(" · ")}</p>
        <p className="muted">
          {device.binding.kind === "thor_monitor"
            ? "设备状态只读。加载模型不会连接或驱动机械臂。"
            : "状态来自本后端当前绑定；未接入的功能保留入口。"}
        </p>
      </div>
    </nav>
  );
}
