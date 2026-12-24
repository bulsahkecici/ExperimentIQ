import type { AnalysisResult } from "../types/api";

export function isRateMetric(results: AnalysisResult | null): boolean {
  return results?.analysis?.methodology?.metric_type === "binary";
}

/** The minimum practical effect as a treatment-minus-control difference. */
export function practicalThreshold(results: AnalysisResult | null): number | null {
  const effect = results?.decision?.evidence?.policy?.minimum_practical_effect;
  if (!effect) return null;
  return results?.analysis?.methodology?.higher_is_better === false ? -effect : effect;
}
