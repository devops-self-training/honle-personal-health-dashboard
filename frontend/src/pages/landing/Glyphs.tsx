/** Small drawings, one per app page, each hinting at what that page shows. Decorative: the text says it all. */

const S = { fill: "none", stroke: "currentColor", strokeWidth: 2, strokeLinecap: "round" as const, strokeLinejoin: "round" as const };

const GLYPHS: Record<string, JSX.Element> = {
  // Rings: the dashboard's daily goals.
  Dashboard: (
    <>
      <circle cx="18" cy="20" r="11" {...S} opacity="0.25" />
      <path d="M18 9a11 11 0 0 1 10.5 14.3" {...S} className="g-move" />
      <circle cx="44" cy="20" r="11" {...S} opacity="0.25" />
      <path d="M44 9a11 11 0 1 1-9.5 16.5" {...S} className="g-battery" />
    </>
  ),
  // Daily bars.
  "Daily health": (
    <>
      {[10, 18, 14, 24, 20, 28, 16].map((h, i) => (
        <rect key={i} x={6 + i * 8} y={34 - h} width="5" height={h} rx="1.5" className={i === 5 ? "g-fill-move" : "g-fill-muted"} />
      ))}
    </>
  ),
  // A month grid with a few marked days.
  Calendar: (
    <>
      {Array.from({ length: 21 }, (_, i) => (
        <rect key={i} x={6 + (i % 7) * 8} y={8 + Math.floor(i / 7) * 9} width="6" height="6" rx="1.5" className={[2, 5, 9, 10, 16, 19].includes(i) ? "g-fill-move" : "g-fill-muted"} />
      ))}
    </>
  ),
  // A note with a tag.
  Journal: (
    <>
      <rect x="10" y="6" width="30" height="30" rx="4" {...S} />
      <path d="M16 15h18M16 21h14M16 27h9" {...S} opacity="0.6" />
      <path d="M44 14l10 0 4 5-4 5H44z" {...S} className="g-heart" />
    </>
  ),
  // A route on a map.
  Activities: (
    <>
      <path d="M8 32c6-2 6-14 14-14s6 10 14 8 8-16 18-16" {...S} className="g-move" />
      <circle cx="8" cy="32" r="3" className="g-fill-move" />
      <circle cx="54" cy="10" r="3" {...S} />
    </>
  ),
  // Load against the usual week.
  Training: (
    <>
      <path d="M6 24h52" {...S} opacity="0.3" strokeDasharray="3 4" />
      <path d="M6 30l9-4 8 2 8-9 9 3 8-12 10 4" {...S} className="g-move" />
    </>
  ),
  // Sleep stages.
  Sleep: (
    <>
      <path d="M6 12h8v14h8v-7h8v14h8V12h8v7h10" {...S} className="g-sleep" />
    </>
  ),
  // A slow trend line with a point.
  "Body and HRV": (
    <>
      <path d="M6 14c10 2 14 10 24 10s14 6 28 4" {...S} className="g-battery" />
      <circle cx="58" cy="28" r="3" className="g-fill-battery" />
    </>
  ),
};

export function Glyph({ page }: Readonly<{ page: string }>) {
  return (
    <svg className="lp-glyph" width="64" height="40" viewBox="0 0 64 40" aria-hidden="true">
      {GLYPHS[page]}
    </svg>
  );
}
