import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ImpactPage, SequentialPage } from "../src/pages/AnalysisPages";
import { BenchmarksPage } from "../src/pages/MiscPages";
import { Quality } from "../src/pages/Quality";

const sequential = vi.fn();
const analyze = vi.fn();

vi.mock("../src/services/api", () => ({
  api: {
    experiments: async () => [{ id: 3, name: "e", status: "COMPLETED", latest_run_id: 9 }],
    results: async () => ({
      run_id: 9,
      experiment_id: 3,
      quality: { findings: [] },
      decision: { label: "INCONCLUSIVE", reason_codes: [], explanation: "" },
      analysis: { guardrails: [], warnings: [], segments: {} },
      impact: {
        metric_type: "count",
        unit: "metric_units",
        horizon_months: 12,
        base: { absolute_lift_per_user: 0.1, incremental_units: 1200, incremental_revenue: null },
        worst: { absolute_lift_per_user: 0.0, incremental_units: 0, incremental_revenue: null },
        best: { absolute_lift_per_user: 0.2, incremental_units: 2400, incremental_revenue: null },
        uncertainty_note: "projection",
      },
    }),
    sequential: (...args: unknown[]) => sequential(...args),
    validate: async () => ({
      passed: true,
      n_users: 4000,
      n_rows: 4000,
      findings: [{ check: "sample_ratio_mismatch", severity: "info", message: "ok", blocks_decision: false }],
    }),
    analyze: (...args: unknown[]) => analyze(...args),
    benchmarks: async () => ({
      mode: "full",
      runtime_seconds: 54.6,
      aa: { n_sims: 2000, type_i_error: 0.0485, type_i_mc_se: 0.0048, coverage: 0.951, coverage_mc_se: 0.0048 },
      peeking: {
        n_sims: 2000,
        n_looks: 10,
        fixed_horizon_type_i: 0.045,
        fixed_horizon_mc_se: 0.0046,
        repeated_peeking_type_i: 0.1925,
        repeated_peeking_mc_se: 0.0088,
        obrien_fleming_type_i: 0.048,
        obrien_fleming_mc_se: 0.0048,
      },
      multi_arm: {
        n_sims: 2000,
        n_treatment_arms: 3,
        fwer_holm: 0.0445,
        fwer_holm_mc_se: 0.0046,
        fwer_unadjusted: 0.122,
        fwer_unadjusted_mc_se: 0.0073,
        joint_coverage_bonferroni: 0.953,
        joint_coverage_mc_se: 0.0047,
      },
    }),
  },
}));

vi.mock("../src/components/Plot", () => ({ default: () => null }));

beforeEach(() => sequential.mockReset());

describe("ImpactPage", () => {
  it("renders non-monetary projections without crashing", async () => {
    render(<MemoryRouter><ImpactPage /></MemoryRouter>);
    const rows = await screen.findAllByText(/no monetary value supplied/);
    expect(rows).toHaveLength(3);
    expect(screen.getByRole("row", { name: /^Base 1,200/ })).toBeTruthy();
  });
});

describe("SequentialPage", () => {
  it("sends the user's looks, not hard-coded data", async () => {
    sequential.mockResolvedValue({ decision: "STOP_HARM", stopping_reason: "harm", interim_looks: [] });
    render(<MemoryRouter><SequentialPage /></MemoryRouter>);
    fireEvent.change(screen.getByLabelText("look 1 conversions_treatment"), { target: { value: "20" } });
    fireEvent.click(screen.getByText("Evaluate looks"));
    await waitFor(() => expect(sequential).toHaveBeenCalled());
    const [looks, planned] = sequential.mock.calls[0];
    expect(planned).toBe(4000);
    expect((looks as Array<{ conversions_treatment: number }>)[0].conversions_treatment).toBe(20);
    expect(await screen.findByText("STOP_HARM")).toBeTruthy();
  });
});

describe("BenchmarksPage", () => {
  it("renders the validation report as a table with Monte Carlo errors", async () => {
    render(<MemoryRouter><BenchmarksPage /></MemoryRouter>);
    expect(await screen.findByText("A/A Type I error")).toBeTruthy();
    expect(screen.getByText("0.049 ± 0.005")).toBeTruthy();
    expect(screen.getByText("O'Brien-Fleming (10 looks)")).toBeTruthy();
    expect(screen.getByText("A/B/n false winner, Holm (3 arms)")).toBeTruthy();
    expect(screen.getByRole("row", { name: /Holm \(3 arms\) 0\.045 ± 0\.005/ })).toBeTruthy();
    expect(screen.queryByText(/Power at the planned MDE/)).toBeNull();
  });
});

describe("Quality", () => {
  it("lets the user analyse their own experiment after the checks", async () => {
    analyze.mockResolvedValue({ decision: { label: "CONTINUE_EXPERIMENT", reason_codes: ["SAMPLE_SIZE_INCOMPLETE"], explanation: "x" } });
    render(<MemoryRouter><Quality /></MemoryRouter>);
    const select = await screen.findByRole("combobox");
    await screen.findByText("#3 e");
    fireEvent.change(select, { target: { value: "3" } });
    fireEvent.click(screen.getByRole("button", { name: "Run checks" }));
    fireEvent.click(await screen.findByRole("button", { name: "Run analysis" }));
    expect(await screen.findByText("Decision: CONTINUE_EXPERIMENT")).toBeTruthy();
    expect(analyze).toHaveBeenCalledWith(3);
  });
});
