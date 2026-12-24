import { describe, expect, it } from "vitest";
import { fmtP } from "../src/components/format";
import { guardrailStatus, srmStatus } from "../src/components/status";
import type { AnalysisResult } from "../src/types/api";

function result(partial: { findings?: AnalysisResult["quality"]["findings"]; guardrails?: AnalysisResult["analysis"]["guardrails"] }) {
  return {
    quality: { findings: partial.findings ?? [] },
    analysis: { guardrails: partial.guardrails ?? [] },
  } as unknown as AnalysisResult;
}

describe("status labels", () => {
  it("reports the SRM finding, not the overall quality result", () => {
    const missing = result({ findings: [{ check: "missing_values", severity: "critical", message: "", blocks_decision: true, details: {} }] });
    expect(srmStatus(missing)).toBe("Not run");
    const srm = result({ findings: [{ check: "sample_ratio_mismatch", severity: "critical", message: "", blocks_decision: true, details: {} }] });
    expect(srmStatus(srm)).toBe("Mismatch");
    expect(srmStatus(null)).toBe("—");
  });

  it("does not claim guardrails are clear when none are configured", () => {
    expect(guardrailStatus(result({}))).toBe("Not configured");
    expect(guardrailStatus(result({ guardrails: [{ metric: "m", margin: 1, higher_is_better: true, non_inferior: false, harm: true }] }))).toBe("Harm");
    expect(guardrailStatus(result({ guardrails: [{ metric: "m", margin: 1, higher_is_better: true, non_inferior: true, harm: false }] }))).toBe("Non-inferior");
  });
});

describe("fmtP", () => {
  it("never displays a tiny p-value as zero", () => {
    expect(fmtP(1.2e-8)).toBe("< 0.0001");
    expect(fmtP(0.0312)).toBe("0.0312");
    expect(fmtP(undefined)).toBe("—");
  });
});
