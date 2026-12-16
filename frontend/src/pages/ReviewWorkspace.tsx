import { WorkbenchSidebar, accessibleGroups, workbenchHref, type WorkbenchDestination } from "../components/WorkbenchSidebar";
import { useAuth } from "../components/AuthGate";
import { DeliveryPanel } from "../features/dataset-qc/DeliveryPanel";
import { ServicePanel } from "../features/dataset-qc/ServicePanel";
import { Icon } from "../features/dataset-qc/Icons";
import { SharedReview, sharedPages, type SharedPage } from "../features/dataset-qc/SharedReview";
import { integrated, reviewView } from "../workbenchNavigation";
import { CaptureBatches } from "../features/dataset-qc/CaptureBatches";
import "../features/dataset-qc/workspace.css";

type WorkbenchPage = SharedPage | "home" | "batches" | "delivery" | "services";

export default function ReviewWorkspace({ search }: { search: string }) {
  const { actor } = useAuth();
  const workbenchGroups = accessibleGroups(actor);
  const requested = new URLSearchParams(search);
  const view = integrated() ? reviewView(requested) : requested.get("view");
  const wanted: WorkbenchPage = view === "services" || view === "delivery" ? view : integrated() && view === "batches" ? "batches" : sharedPages.find(item => item.id === view)?.id ?? "home";
  const page = workbenchGroups.some(group => group.pages.some(item => item.id === wanted)) ? wanted : "home";
  const href = (target: WorkbenchDestination) => workbenchHref(target, requested);
  const current = workbenchGroups.flatMap(group => group.pages).find(item => item.id === page);
  return <div className="qc-lan-shell">
    <a className="qc-lan-skip" href="#studio-web-main" onClick={event => {
      event.preventDefault();
      document.getElementById("studio-web-main")?.focus();
    }}>跳到工作区内容</a>
    <WorkbenchSidebar page={page} href={href} />
    <main id="studio-web-main" tabIndex={-1} className={page === "home" ? "qc-lan-main qc-overview" : "qc-lan-main"}>
      <header className="qc-lan-header"><h1>{page === "home" ? "工作区总览" : current?.label}</h1>
      </header>
      {page === "home" ? <div className="qc-area-directory">
        {workbenchGroups.map(group => <section className="qc-area" key={group.label}>
          <div className="qc-area-heading">
            <h2>{group.label}</h2>
            <p>{group.description}</p>
          </div>
          <ul>{group.pages.map(item => <li key={item.id}>
            <a href={href(item.id)}><Icon name={item.icon} /><span>{item.label}</span><Icon name="chevron" size={15} /></a>
          </li>)}</ul>
        </section>)}
      </div> : page === "batches" ? <CaptureBatches /> : page === "services" ? <ServicePanel /> :
        page === "delivery" ? <DeliveryPanel /> :
        <SharedReview key={search} page={page} standalone query={requested} />}
    </main>
  </div>;
}
