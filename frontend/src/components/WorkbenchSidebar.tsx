import type { ReactNode } from "react";
import { Icon, type IconName } from "../features/dataset-qc/Icons";
import "./WorkbenchSidebar.css";

export type WorkbenchDestination = "home" | "capture" | "devices" | "dispatch" | "pool" | "mine"
  | "approvals" | "training" | "accounts" | "history" | "frames" | "catalog" | "exports";

export const workbenchGroups: Array<{ label: string; pages: Array<{ id: WorkbenchDestination; label: string; icon: IconName }> }> = [
  { label: "设备调试区", pages: [{ id: "devices", label: "设备选择", icon: "layers" }] },
  { label: "数据工作区", pages: [
    { id: "home", label: "总览", icon: "home" },
    { id: "capture", label: "数据采集", icon: "video" },
    { id: "catalog", label: "数据总库", icon: "database" },
  ] },
  { label: "质检", pages: [
    { id: "mine", label: "我的任务", icon: "list" },
    { id: "pool", label: "任务池", icon: "collection" },
    { id: "frames", label: "帧级诊断", icon: "video" },
    { id: "dispatch", label: "批次派发", icon: "layers" },
    { id: "approvals", label: "复审审批", icon: "check" },
  ] },
  { label: "交付与管理", pages: [
    { id: "training", label: "训练准入", icon: "shield" },
    { id: "exports", label: "导出清单", icon: "download" },
    { id: "history", label: "历史审计", icon: "clock" },
    { id: "accounts", label: "账号管理", icon: "shield" },
  ] },
];

export function workbenchHref(destination: WorkbenchDestination, query = new URLSearchParams()) {
  const workbenchIsSeparate = window.location.port === "4178";
  const studio = workbenchIsSeparate ? "http://127.0.0.1:18806" : "";
  if (destination === "devices") return studio + "/#/?view=devices";
  if (destination === "capture") return studio + "/#/capture-workbench";
  const params = new URLSearchParams(query);
  params.set("view", destination);
  return (window.location.port === "18806" ? "http://127.0.0.1:4178" : "") + `/review-workbench/shared.html?${params}`;
}

export function WorkbenchSidebar({ page, href, deviceItems }: {
  page: WorkbenchDestination;
  href: (destination: WorkbenchDestination) => string;
  deviceItems?: ReactNode;
}) {
  return <aside className="qc-lan-sidebar" aria-label="Studio 工作区">
    <a className="qc-lan-brand" href={href("home")}><Icon name="logo" size={21} /><span>JCHENG Studio</span></a>
    <nav className="qc-lan-navigation" aria-label="Studio 导航">
      {workbenchGroups.map(group => <div className="qc-lan-navgroup" role="group" aria-label={group.label} key={group.label}>
        <h2>{group.label}</h2>
        {group.pages.map(item => <a key={item.id} href={href(item.id)}
          aria-current={page === item.id ? "page" : undefined}><Icon name={item.icon} /><span>{item.label}</span></a>)}
        {group.pages[0]?.id === "devices" && deviceItems}
      </div>)}
    </nav>
  </aside>;
}
