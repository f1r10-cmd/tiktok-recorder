export function ResourceBar({
  label,
  percent,
  detail,
}: {
  label: string;
  percent: number;
  detail?: string;
}) {
  const clamped = Math.max(0, Math.min(100, percent));
  const level = clamped >= 90 ? "danger" : clamped >= 70 ? "warn" : "ok";
  return (
    <div className="resource">
      <div className="resource-head">
        <span className="resource-label">{label}</span>
        <span className="resource-value">{clamped.toFixed(1)}%</span>
      </div>
      <div className="resource-track">
        <div className={`resource-fill ${level}`} style={{ width: `${clamped}%` }} />
      </div>
      {detail ? <div className="resource-detail">{detail}</div> : null}
    </div>
  );
}
