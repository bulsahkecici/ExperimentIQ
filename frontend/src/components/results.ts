import type { AnalysisResult } from "../types/api";

export function isRateMetric(results: AnalysisResult | null): boolean {
  return results?.analysis?.methodology?.metric_type === "binary";
}

/** Relative change of the mean; undefined for a baseline of zero or below. */
export function relativeLift(results: AnalysisResult | null): number | null | undefined {
  const reported = results?.analysis?.frequentist?.extras?.relative_lift;
  if (reported !== undefined) return reported;
  const { metric_control: control, metric_treatment: treatment } = results?.analysis?.descriptives ?? {};
  if (typeof control !== "number" || typeof treatment !== "number" || control <= 0) return undefined;
  return treatment / control - 1;
}

/** The minimum practical effect as a treatment-minus-control difference. */
export function practicalThreshold(results: AnalysisResult | null): number | null {
  const effect = results?.decision?.evidence?.policy?.minimum_practical_effect;
  if (!effect) return null;
  return results?.analysis?.methodology?.higher_is_better === false ? -effect : effect;
}
