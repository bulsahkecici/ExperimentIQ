import { lazy, Suspense } from "react";
import type { LayoutAxis } from "plotly.js";
import type { PlotParams } from "react-plotly.js";
import { useChartColors } from "../hooks/useChartColors";

// Plotly is ~1 MB minified even in the basic bundle (scatter and bar traces), so
// it is loaded on demand in its own chunk.
// Both packages are CommonJS. Depending on the bundler's interop the default
// import is either the export itself or a namespace whose `default` holds it.
function unwrapDefault<T>(module: unknown): T {
  let value = (module as { default?: unknown }).default ?? module;
  if (value && typeof value === "object" && "default" in value) value = (value as { default: unknown }).default;
  return value as T;
}

const LazyPlot = lazy(async () => {
  const [factoryModule, plotlyModule] = await Promise.all([
    import("react-plotly.js/factory"),
    import("plotly.js-basic-dist-min"),
  ]);
  const createPlotlyComponent = unwrapDefault<typeof import("react-plotly.js/factory").default>(factoryModule);
  return { default: createPlotlyComponent(unwrapDefault<object>(plotlyModule)) };
});

export default function Plot(props: PlotParams) {
  const colors = useChartColors();
  const titled = (own: Partial<LayoutAxis> | undefined) => {
    const title = own?.title;
    return typeof title === "object" ? { ...own, title: { ...title, font: { size: 13, color: colors.muted } } } : own;
  };
  const axis = { gridcolor: colors.grid, linecolor: colors.grid, zeroline: false, automargin: true };
  const layout: PlotParams["layout"] = {
    paper_bgcolor: "transparent",
    plot_bgcolor: "transparent",
    margin: { t: 28, r: 16, b: 48, l: 56 },
    font: { family: '"Archivo Variable", Arial, sans-serif', size: 13, color: colors.muted },
    legend: { orientation: "h", x: 0, y: 1.02, yanchor: "bottom", font: { color: colors.ink } },
    hoverlabel: { bgcolor: colors.surface, bordercolor: colors.muted, font: { color: colors.ink } },
    ...props.layout,
    xaxis: { ...axis, ...titled(props.layout?.xaxis) },
    yaxis: { ...axis, ...titled(props.layout?.yaxis) },
  };
  return (
    <Suspense fallback={<div className="h-40 bg-panel" />}>
      <LazyPlot
        useResizeHandler
        style={{ width: "100%" }}
        {...props}
        layout={layout}
        config={{ displayModeBar: false, ...props.config }}
      />
    </Suspense>
  );
}
