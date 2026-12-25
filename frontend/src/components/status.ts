import type { AnalysisResult } from "../types/api";

export type Tone = "good" | "warn" | "bad" | "neutral";

export function srmStatus(results: AnalysisResult | null): string {
  const srm = results?.quality?.findings.find((f) => f.check === "sample_ratio_mismatch");
  if (!results) return "—";
  if (!srm) return "Not run";
  return srm.blocks_decision ? "Mismatch" : "Pass";
}

export function guardrailStatus(results: AnalysisResult | null): string {
  if (!results) return "—";
  const guardrails = results.analysis?.guardrails ?? [];
  if (guardrails.length === 0) return "Not configured";
  if (guardrails.some((g) => g.harm)) return "Harm";
  if (guardrails.some((g) => g.error)) return "Not evaluated";
  if (guardrails.some((g) => !g.non_inferior)) return "Not shown non-inferior";
  return "Non-inferior";
}

const TONES: Record<string, Tone> = {
  Pass: "good",
  "Non-inferior": "good",
  "Not shown non-inferior": "warn",
  "Not evaluated": "warn",
  Mismatch: "bad",
  Harm: "bad",
  SHIP: "good",
  STOP_EFFICACY: "good",
  DO_NOT_SHIP: "bad",
  STOP_FOR_HARM: "bad",
  STOP_HARM: "bad",
  INVALID_EXPERIMENT: "bad",
};

/** Tone of a check status or a decision label. */
export function toneOf(status: string): Tone {
  return TONES[status] ?? "neutral";
}
