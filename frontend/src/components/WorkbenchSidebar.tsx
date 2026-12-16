import { useEffect, useState, type ReactNode } from "react";
import { Icon, type IconName } from "../features/dataset-qc/Icons";
import { capturePath, integrated, reviewHref } from "../workbenchNavigation";
import { useAuth } from "./AuthGate";
import type { StudioActor } from "../api/types";
import "./WorkbenchSidebar.css";

export type WorkbenchDestination = "home" | "delivery" | "services" | "capture" | "batches" | "devices" | "dispatch" | "pool" | "mine"
  | "approvals" | "training" | "accounts" | "history" | "frames" | "catalog" | "exports";

export const workbenchGroups: Array<{ label: string; description: string; pages: Array<{ id: WorkbenchDestination; label: string; icon: IconName }> }> = [
  { label: "设备调试区", description: "选择设备，进入对应的调试工作台。", pages: [{ id: "devices", label: "设备选择", icon: "layers" }] },
  { label: "数据工作区", description: "录制采集回合，浏览已入库的数据集。", pages: [
    { id: "capture", label: "数据采集", icon: "video" },
    ...(integrated() ? [{ id: "batches", label: "采集批次", icon: "collection" } as const] : []),
    { id: "catalog", label: "数据总库", icon: "database" },
  ] },
  { label: "质检", description: "认领或派发质检任务，核查帧级证据并复审。", pages: [
    { id: "mine", label: "我的任务", icon: "list" },
    { id: "pool", label: "任务池", icon: "collection" },
    { id: "frames", label: "帧级诊断", icon: "video" },
    { id: "dispatch", label: "批次派发", icon: "layers" },
    { id: "approvals", label: "复审审批", icon: "check" },
  ] },
  { label: "交付与管理", description: "核对训练准入条件，导出清单并管理审计与账号。", pages: [
    { id: "delivery", label: "数据来源与交付", icon: "collection" },
    { id: "training", label: "训练准入", icon: "shield" },
    { id: "exports", label: "导出清单", icon: "download" },
    { id: "history", label: "历史审计", icon: "clock" },
    { id: "accounts", label: "账号管理", icon: "shield" },
    { id: "services", label: "后台服务", icon: "layers" },
  ] },
];

export const roleLabels = { manager: "主管", collector: "采集员", reviewer: "审核员" };

export function accessibleGroups(actor?: StudioActor) {
  const visible = (id: WorkbenchDestination) => {
    if (!actor) return id !== "services" && id !== "delivery";
    if (actor.role === "manager") return true;
    if (actor.role === "collector") return ["capture", "batches"].includes(id);
    return ["catalog", "mine", "pool", "approvals"].includes(id);
  };
  return workbenchGroups.map(group => ({
    ...group, pages: group.pages.filter(item => visible(item.id)),
  })).filter(group => group.pages.length);
}

export function workbenchHref(destination: WorkbenchDestination, query = new URLSearchParams(), target?: string) {
  const workbenchIsSeparate = window.location.port === "4178";
  const studio = workbenchIsSeparate ? "http://127.0.0.1:18806" : "";
  if (destination === "devices") return studio + "/#/?view=devices";
  if (destination === "capture") return studio + "/#" + capturePath(target);
  if (integrated()) {
    const dataset = query.get("dataset");
    const revision = query.get("revision");
    const scoped = ["pool", "mine", "approvals", "dispatch", "frames", "training", "exports"].includes(destination);
    return reviewHref(destination, dataset && scoped ? { dataset, ...(revision ? {revision} : {}) } : {});
  }
  const params = new URLSearchParams(query);
  params.set("view", destination);
  return (window.location.port === "18806" ? "http://127.0.0.1:4178" : "") + `/review-workbench/shared.html?${params}`;
}

export function WorkbenchSidebar({ page, href, deviceItems }: {
  page: WorkbenchDestination;
  href: (destination: WorkbenchDestination) => string;
  deviceItems?: ReactNode;
}) {
  const { actor, logout } = useAuth();
  // Keep device functions outside the horizontal workspace scroller on narrow screens.
  const [compact, setCompact] = useState(false);
  useEffect(() => {
    const media = window.matchMedia("(max-width: 820px)");
    const update = () => setCompact(media.matches);
    update();
    media.addEventListener("change", update);
    return () => media.removeEventListener("change", update);
  }, []);
  return <aside className="qc-lan-sidebar" aria-label="Studio 工作区">
    <a className="qc-lan-brand" href={href("home")}><Icon name="logo" size={21} /><span>JCHENG Studio</span></a>
    <nav className="qc-lan-navigation" aria-label="Studio 导航">
      <a className="qc-lan-home" href={href("home")} aria-current={page === "home" ? "page" : undefined}><Icon name="home" /><span>总览</span></a>
      {accessibleGroups(actor).map(group => <div className="qc-lan-navgroup" role="group" aria-label={group.label} key={group.label}>
        <h2>{group.label}</h2>
        {group.pages.map(item => <a key={item.id} href={href(item.id)}
          aria-current={page === item.id ? "page" : undefined}><Icon name={item.icon} /><span>{item.label}</span></a>)}
        {!compact && group.pages[0]?.id === "devices" && deviceItems}
      </div>)}
    </nav>
    {compact && deviceItems}
    {actor && <div className="qc-account">
      <div><strong>{actor.name}</strong><small>{roleLabels[actor.role]}</small></div>
      <button type="button" onClick={() => void logout()}>退出账号</button>
    </div>}
  </aside>;
}
