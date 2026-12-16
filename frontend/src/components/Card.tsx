import type { ReactNode } from "react";

export function Card({ title, actions, children }: { title?: string; actions?: ReactNode; children: ReactNode }) {
  return (
    <section className="card">
      {(title || actions) && (
        <header className="card-head">
          {title && <h2>{title}</h2>}
          {actions && <div className="card-actions">{actions}</div>}
        </header>
      )}
      {children}
    </section>
  );
}

export function State({ loading, error, empty }: { loading?: boolean; error?: string | null; empty?: boolean }) {
  if (error) return <p className="state error">{error}</p>;
  if (loading) return <p className="state">Loading…</p>;
  if (empty) return <p className="state">No data yet. Import a file or connect Garmin in Settings.</p>;
  return null;
}
