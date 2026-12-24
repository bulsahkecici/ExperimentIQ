import { useChartColors } from "../hooks/useChartColors";
import Plot from "./Plot";

export type IntervalRow = { label: string; estimate: number; low: number; high: number; baseline?: boolean };

type Props = {
  rows: IntervalRow[];
  isRate: boolean;
  /** Minimum practical effect as a treatment-minus-control difference. */
  threshold?: number | null;
};

/** Estimates with their intervals against zero and, when given, the practical threshold. */
export function IntervalPlot({ rows, isRate, threshold }: Props) {
  const colors = useChartColors();
  const scale = isRate ? 100 : 1;
  const unit = isRate ? " pp" : "";
  const names = rows.map((r) => r.label);
  const lines = [{ x: 0, text: "no effect" }];
  if (threshold) lines.push({ x: threshold * scale, text: `minimum practical effect ${+(threshold * scale).toFixed(4)}${unit}` });
  // The two labels sit on the outer sides of their lines so they cannot overlap.
  const zeroOnLeft = !threshold || threshold > 0;

  return (
    <Plot
      data={rows.map((r) => {
        const color = r.baseline ? colors.control : colors.treatment;
        return {
          type: "scatter",
          mode: "markers",
          name: r.label,
          showlegend: false,
          x: [r.estimate * scale],
          y: [r.label],
          marker: { size: 11, color, line: { width: 2, color: colors.surface } },
          error_x: {
            type: "data",
            symmetric: false,
            array: [(r.high - r.estimate) * scale],
            arrayminus: [(r.estimate - r.low) * scale],
            color,
            thickness: 2,
            width: 6,
          },
          hovertemplate: `${(r.estimate * scale).toFixed(3)}${unit} (${(r.low * scale).toFixed(3)} to ${(r.high * scale).toFixed(3)})<extra></extra>`,
        };
      })}
      layout={{
        height: 120 + 44 * rows.length,
        margin: { t: 32, r: 16, b: 64, l: 24 },
        xaxis: { title: { text: `treatment − control${isRate ? ", percentage points" : ""}` }, showgrid: false, ticks: "outside", tickcolor: colors.grid },
        yaxis: { type: "category", categoryorder: "array", categoryarray: [...names].reverse(), showgrid: false, ticks: "", tickfont: { color: colors.ink } },
        shapes: lines.map((line, i) => ({
          type: "line",
          x0: line.x,
          x1: line.x,
          yref: "paper",
          y0: 0,
          y1: 1,
          layer: "below",
          line: { color: colors.muted, width: i === 0 ? 1 : 1.5, dash: i === 0 ? "solid" : "dash" },
        })),
        annotations: lines.map((line, i) => ({
          x: line.x,
          y: 1,
          yref: "paper",
          yanchor: "bottom",
          xanchor: (i === 0) === zeroOnLeft ? "right" : "left",
          text: line.text,
          showarrow: false,
          font: { color: colors.muted, size: 12 },
        })),
      }}
    />
  );
}
