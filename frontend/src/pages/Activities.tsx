import { useEffect } from "react";
import { Link, useLocation, useNavigate } from "react-router";
import { Card, State } from "../components/Card";
import { RangePicker } from "../components/RangePicker";
import { fmt, isoDaysAgo } from "../lib/format";
import { qs } from "../lib/api";
import { t } from "../lib/i18n";
import type { Activity } from "../lib/types";
import { isRange } from "../lib/ranges";
import { useApi } from "../lib/useApi";
import { useQuery } from "../lib/useQuery";
import { useTitle } from "../lib/useTitle";

const PAGE = 50;

/** Table on wide screens, stacked rows on phones (see .activities in styles.css). Explicit roles keep table semantics when CSS changes display. */
export function ActivityTable({ items }: { items: Activity[] }) {
  const nav = useNavigate();
  const { pathname, search } = useLocation();
  // Lets the activity page link back to this exact view.
  const state = { from: pathname + search };
  return (
    <div className="scroll-x">
      <table className="table activities" role="table">
        <thead role="rowgroup">
          <tr role="row">
            <th role="columnheader">{t("training.activities.date")}</th>
            <th role="columnheader">{t("training.activities.activity")}</th>
            <th role="columnheader" className="num">{t("training.activities.distance")}</th>
            <th role="columnheader" className="num">{t("training.activities.time")}</th>
            <th role="columnheader" className="num">{t("training.activities.pace")}</th>
            <th role="columnheader" className="num">{t("training.activities.avgHr")}</th>
            <th role="columnheader" className="num">{t("training.activities.ascent")}</th>
          </tr>
        </thead>
        <tbody role="rowgroup">
          {items.map((a) => (
            <tr key={a.id} role="row" onClick={() => nav(`/activities/${a.id}`, { state })} className="clickable">
              <td role="cell" className="when">{fmt.dateTime(a.start_local)}</td>
              <td role="cell" className="name">
                <Link to={`/activities/${a.id}`} state={state} onClick={(e) => e.stopPropagation()}>{a.name || fmt.type(a.activity_type)}</Link>
                {a.name && <div className="muted small">{fmt.type(a.activity_type)}</div>}
              </td>
              <td role="cell" className="num" data-label={t("training.activities.distance")}>{fmt.km(a.distance_m)}</td>
              <td role="cell" className="num" data-label={t("training.activities.time")}>{fmt.duration(a.duration_s)}</td>
              <td role="cell" className="num" data-label={t("training.activities.pace")}>{fmt.pace(a.pace_min_per_km)}</td>
              <td role="cell" className="num" data-label={t("training.activities.avgHr")}>{fmt.int(a.avg_hr)}</td>
              <td role="cell" className="num" data-label={t("training.activities.ascent")}>{a.elevation_gain_m != null ? `${fmt.int(a.elevation_gain_m)} m` : "–"}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function Activities() {
  useTitle(t("training.activities.title"));
  const { params, update, int } = useQuery();
  const days = int("days", 365, isRange());
  const type = params.get("type") ?? "";
  // One-based in the URL, zero-based here.
  const page = int("page", 1, (n) => n >= 1) - 1;
  const { data, fresh, state } = useApi<{ total: number; items: Activity[]; types: string[] }>(
    `/api/activities${qs({ type, from: isoDaysAgo(days), limit: PAGE, offset: page * PAGE })}`,
  );
  const pages = data ? Math.ceil(data.total / PAGE) : 0;

  // An unknown type or a page past the end falls back to one that exists.
  const badType = fresh && !!data && !!type && !data.types.includes(type);
  const badPage = fresh && !!data && page > 0 && page >= pages;
  useEffect(() => {
    if (badType) update({ type: null, page: null });
    else if (badPage) update({ page: pages > 1 ? pages : null });
  });

  return (
    <>
      <div className="page-head">
        <h1>{t("training.activities.title")}</h1>
        <div className="controls">
          <select value={type} onChange={(e) => update({ type: e.target.value, page: null })} aria-label={t("training.activities.type")}>
            <option value="">{t("training.activities.allTypes")}</option>
            {data?.types.map((ty) => (
              <option key={ty} value={ty}>
                {fmt.type(ty)}
              </option>
            ))}
          </select>
          <RangePicker days={days} onChange={(d) => update({ days: d, page: null })} />
        </div>
      </div>
      <Card>
        <State {...state} empty={data?.total === 0} />
        {data && data.items.length > 0 && <ActivityTable items={data.items} />}
        {pages > 1 && (
          <div className="pager">
            <button disabled={page === 0} onClick={() => update({ page: page > 1 ? page : null })}>
              {t("training.activities.previous")}
            </button>
            <span className="muted">
              {t("training.activities.page", { page: page + 1, pages, total: data?.total ?? 0 })}
            </span>
            <button disabled={page + 1 >= pages} onClick={() => update({ page: page + 2 })}>
              {t("training.activities.next")}
            </button>
          </div>
        )}
      </Card>
    </>
  );
}
