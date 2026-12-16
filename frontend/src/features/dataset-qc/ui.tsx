import type { ReactNode } from "react";

/** Shared QC workbench primitives (used by SharedReview and OperationsPanel). */
export function Panel({ title, action, children }: { title: string; action?: ReactNode; children: ReactNode }) {
  return <section className="qc-panel qc-ops-panel">
    <div className="qc-ops-heading"><h2>{title}</h2>{action}</div>{children}
  </section>;
}

export function Submit({ children, disabled }: { children: string; disabled?: boolean }) {
  return <button type="submit" className="qc-button qc-primary" disabled={disabled}>{children}</button>;
}
