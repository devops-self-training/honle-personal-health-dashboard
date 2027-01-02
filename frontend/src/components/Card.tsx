import type { ReactNode } from "react";
import { t } from "../lib/i18n";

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

type StateProps = {
  /** Nothing to show yet: draws placeholders. */
  loading?: boolean;
  /** Older data is on screen while newer data loads. */
  refreshing?: boolean;
  error?: string | null;
  empty?: boolean;
  onRetry?: () => void;
  /** Placeholder cards to draw while a whole page loads; without it, a few lines for use inside a card. */
  cards?: number;
};

export function State({ loading, refreshing, error, empty, onRetry, cards }: StateProps) {
  if (error) {
    return (
      <div className="load-error" role="alert">
        <p className="state error">{t("dashboard.state.couldNotLoad", { error })}</p>
        {onRetry && (
          <button onClick={onRetry} disabled={loading || refreshing}>
            {t("dashboard.state.retry")}
          </button>
        )}
      </div>
    );
  }
  if (loading) {
    return (
      <div className={cards ? "grid-2" : "skeleton-lines"} role="status">
        <span className="sr-only">{t("dashboard.state.loading")}</span>
        {cards
          ? Array.from({ length: cards }, (_, i) => <div key={i} className="card skeleton skeleton-card" />)
          : [90, 70, 80].map((w) => <div key={w} className="skeleton skeleton-line" style={{ width: `${w}%` }} />)}
      </div>
    );
  }
  if (refreshing) {
    return (
      <p className="refreshing" role="status">
        {t("dashboard.state.updating")}
      </p>
    );
  }
  if (empty) return <p className="state">{t("dashboard.state.empty")}</p>;
  return null;
}
