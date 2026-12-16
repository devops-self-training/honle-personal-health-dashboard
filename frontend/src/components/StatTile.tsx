type Props = { label: string; value: string; sub?: string };

export function StatTile({ label, value, sub }: Props) {
  return (
    <div className="tile">
      <div className="tile-label">{label}</div>
      <div className="tile-value">{value}</div>
      {sub && <div className="tile-sub">{sub}</div>}
    </div>
  );
}
