import { useMemo } from "react";

type FlowStage = { key: string; label: string; count: number; color: string };

type Props = {
  start: FlowStage[];
  middle: FlowStage[];
  end: FlowStage[];
};

const MIN_BAND = 52; // minimum px height per band so text is always readable
const PADDING = 10; // gap between bands in same column
const COL_W = 176;
const GAP_X = 120;
const W = COL_W * 3 + GAP_X * 2;

function colHeight(n: number) {
  return n * MIN_BAND + Math.max(0, n - 1) * PADDING;
}

/**
 * Lightweight Sankey-style customer journey diagram (pure SVG).
 * Uses a fixed minimum band height so zero-count items are still readable.
 */
export function JourneyFlow({ start, middle, end }: Props) {
  const xs = [0, COL_W + GAP_X, (COL_W + GAP_X) * 2];

  // Lay out bands — each gets at least MIN_BAND; remainder distributed by count
  const bands = useMemo(() => {
    return [start, middle, end].map((col) => {
      const total = col.reduce((s, b) => s + b.count, 0) || 1;
      const colH = colHeight(col.length);
      const usable = colH - Math.max(0, col.length - 1) * PADDING;
      let y = 0;
      return col.map((b) => {
        const natural = (b.count / total) * usable;
        const h = Math.max(MIN_BAND, natural);
        const band = { ...b, y, h };
        y += h + PADDING;
        return band;
      });
    });
  }, [start, middle, end]);

  // Derive actual rendered height from the tallest column (not colHeight formula,
  // which underestimates when MIN_BAND clamp pushes total above colHeight)
  const H = Math.max(
    ...bands.map((col) => {
      const last = col[col.length - 1];
      return last ? last.y + last.h : 0;
    }),
  );

  // Build Bezier flow ribbons between adjacent columns
  function buildFlows(from: (typeof bands)[0], to: (typeof bands)[0]) {
    type Flow = {
      x1: number;
      y1: number;
      h1: number;
      x2: number;
      y2: number;
      h2: number;
      color: string;
    };
    const result: Flow[] = [];
    const totalFrom = from.reduce((s, b) => s + b.h, 0) || 1;
    const totalTo = to.reduce((s, b) => s + b.h, 0) || 1;
    const toCursor = to.map((b) => b.y);

    from.forEach((fb) => {
      let fromOffset = fb.y;
      to.forEach((tb, j) => {
        const portion = (tb.h / totalTo) * fb.h;
        const tPortion = (fb.h / totalFrom) * tb.h;
        result.push({
          x1: 0,
          y1: fromOffset,
          h1: portion,
          x2: 0,
          y2: toCursor[j],
          h2: tPortion,
          color: fb.color,
        });
        fromOffset += portion;
        toCursor[j] += tPortion;
      });
    });
    return result;
  }

  const f1 = buildFlows(bands[0], bands[1]);
  const f2 = buildFlows(bands[1], bands[2]);

  function flowPath(x1: number, y1: number, h1: number, x2: number, y2: number, h2: number) {
    const mx = (x2 - x1) * 0.55;
    return [
      `M ${x1} ${y1}`,
      `C ${x1 + mx} ${y1}, ${x2 - mx} ${y2}, ${x2} ${y2}`,
      `L ${x2} ${y2 + h2}`,
      `C ${x2 - mx} ${y2 + h2}, ${x1 + mx} ${y1 + h1}, ${x1} ${y1 + h1}`,
      "Z",
    ].join(" ");
  }

  const LABEL_Y = H + 20;
  const SVG_H = H + 36;

  return (
    <div className="overflow-x-auto">
      <svg viewBox={`0 0 ${W} ${SVG_H}`} className="min-w-[700px] w-full" style={{ height: SVG_H }}>
        {/* Ribbons start → middle */}
        <g transform={`translate(${xs[0] + COL_W}, 0)`}>
          {f1.map((f, i) => (
            <path
              key={`f1-${i}`}
              d={flowPath(0, f.y1, f.h1, GAP_X, f.y2, f.h2)}
              fill={f.color}
              opacity={0.28}
            />
          ))}
        </g>
        {/* Ribbons middle → end */}
        <g transform={`translate(${xs[1] + COL_W}, 0)`}>
          {f2.map((f, i) => (
            <path
              key={`f2-${i}`}
              d={flowPath(0, f.y1, f.h1, GAP_X, f.y2, f.h2)}
              fill={f.color}
              opacity={0.28}
            />
          ))}
        </g>

        {/* Bands */}
        {bands.map((col, ci) => (
          <g key={ci} transform={`translate(${xs[ci]}, 0)`}>
            {col.map((b) => {
              const midY = b.y + b.h / 2;
              return (
                <g key={b.key}>
                  <rect
                    x={0}
                    y={b.y}
                    width={COL_W}
                    height={b.h}
                    rx={8}
                    fill={b.color}
                    opacity={0.92}
                  />
                  {/* label line 1: name */}
                  <text
                    x={COL_W / 2}
                    y={midY - (b.h > 44 ? 8 : 0)}
                    textAnchor="middle"
                    dominantBaseline="middle"
                    fill="white"
                    style={{ fontSize: 12, fontWeight: 600 }}
                  >
                    {b.label}
                  </text>
                  {/* label line 2: count badge — only if band is tall enough */}
                  {b.h > 36 && (
                    <text
                      x={COL_W / 2}
                      y={midY + 10}
                      textAnchor="middle"
                      dominantBaseline="middle"
                      fill="rgba(255,255,255,0.82)"
                      style={{ fontSize: 11 }}
                    >
                      {b.count}
                    </text>
                  )}
                </g>
              );
            })}
          </g>
        ))}

        {/* Column footers */}
        {(["Start", "Conversion Path", "End"] as const).map((label, i) => (
          <text
            key={label}
            x={xs[i] + COL_W / 2}
            y={LABEL_Y}
            textAnchor="middle"
            fill="oklch(0.55 0.03 240)"
            style={{ fontSize: 11 }}
          >
            {label}
          </text>
        ))}
      </svg>
    </div>
  );
}
