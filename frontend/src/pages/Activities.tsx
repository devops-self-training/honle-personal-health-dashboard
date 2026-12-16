import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { Card, State } from "../components/Card";
import { RangePicker } from "../components/RangePicker";
import { fmt, isoDaysAgo } from "../lib/format";
import { qs } from "../lib/api";
import type { Activity } from "../lib/types";
import { useApi } from "../lib/useApi";

const PAGE = 50;

export function ActivityTable({ items }: { items: Activity[] }) {
  const nav = useNavigate();
  return (
    <div className="scroll-x">
      <table className="table">
        <thead>
          <tr>
            <th>Date</th>
            <th>Activity</th>
            <th className="num">Distance</th>
            <th className="num">Time</th>
            <th className="num">Pace</th>
            <th className="num">Avg HR</th>
            <th className="num">Ascent</th>
          </tr>
        </thead>
        <tbody>
          {items.map((a) => (
            <tr key={a.id} onClick={() => nav(`/activities/${a.id}`)} className="clickable">
              <td>{fmt.dateTime(a.start_local)}</td>
              <td>
                <Link to={`/activities/${a.id}`}>{a.name || fmt.type(a.activity_type)}</Link>
                {a.name && <div className="muted small">{fmt.type(a.activity_type)}</div>}
              </td>
              <td className="num">{fmt.km(a.distance_m)}</td>
              <td className="num">{fmt.duration(a.duration_s)}</td>
              <td className="num">{fmt.pace(a.pace_min_per_km)}</td>
              <td className="num">{fmt.int(a.avg_hr)}</td>
              <td className="num">{a.elevation_gain_m != null ? `${fmt.int(a.elevation_gain_m)} m` : "–"}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function Activities() {
  const [days, setDays] = useState(365);
  const [type, setType] = useState("");
  const [page, setPage] = useState(0);
  const { data, error, loading } = useApi<{ total: number; items: Activity[]; types: string[] }>(
    `/api/activities${qs({ type, from: isoDaysAgo(days), limit: PAGE, offset: page * PAGE })}`,
  );
  const pages = data ? Math.ceil(data.total / PAGE) : 0;

  return (
    <>
      <div className="page-head">
        <h1>Activities</h1>
        <div className="controls">
          <select value={type} onChange={(e) => (setType(e.target.value), setPage(0))} aria-label="Activity type">
            <option value="">All types</option>
            {data?.types.map((t) => (
              <option key={t} value={t}>
                {fmt.type(t)}
              </option>
            ))}
          </select>
          <RangePicker days={days} onChange={(d) => (setDays(d), setPage(0))} />
        </div>
      </div>
      <Card>
        <State loading={loading && !data} error={error} empty={data?.total === 0} />
        {data && data.items.length > 0 && <ActivityTable items={data.items} />}
        {pages > 1 && (
          <div className="pager">
            <button disabled={page === 0} onClick={() => setPage(page - 1)}>
              Previous
            </button>
            <span className="muted">
              Page {page + 1} of {pages} · {data?.total} activities
            </span>
            <button disabled={page + 1 >= pages} onClick={() => setPage(page + 1)}>
              Next
            </button>
          </div>
        )}
      </Card>
    </>
  );
}
