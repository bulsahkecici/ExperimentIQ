import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { DecisionPage, FrequentistPage } from "../src/pages/AnalysisPages";
import { Designer } from "../src/pages/Designer";

const sampleSize = vi.fn();
const createExperiment = vi.fn();
const preregister = vi.fn();

const arm = (name: string, estimate: number, holm: number, decision: string) => ({
  arm: name,
  estimate,
  improvement: -estimate,
  ci: { low: estimate - 0.01, high: estimate + 0.01, level: 0.975, method: "wald" },
  p_value: holm / 2,
  p_value_holm: holm,
  rejected_holm: holm < 0.05,
  n_treatment: 3000,
  probability_of_superiority: 0.99,
  guardrails_ok: true,
  decision,
  reason_codes: [],
});

vi.mock("../src/services/api", () => ({
  api: {
    experiments: async () => [{ id: 5, name: "abn", status: "COMPLETED", latest_run_id: 2 }],
    results: async () => ({
      run_id: 2,
      experiment_id: 5,
      quality: { findings: [] },
      decision: {
        label: "SHIP",
        reason_codes: ["PRIMARY_SIGNIFICANT"],
        explanation: "Ship 'b'.",
        arm: "b",
        per_arm: { a: { label: "INCONCLUSIVE", reason_codes: ["NOT_SIGNIFICANT"] }, b: { label: "SHIP", reason_codes: [] } },
      },
      impact: null,
      analysis: {
        methodology: {
          higher_is_better: false,
          treatment_arms: ["a", "b"],
          multiplicity: "2 treatment-vs-control comparisons: Holm-adjusted p-values",
          detailed_arm: "b",
        },
        frequentist: {
          method: "two_proportion_z",
          estimand: "difference",
          estimate: -0.03,
          statistic: -5,
          p_value: 1e-6,
          ci: { low: -0.04, high: -0.02, level: 0.975, method: "wald" },
          n_control: 3000,
          n_treatment: 3000,
          extras: {},
          warnings: [],
        },
        arms: [arm("a", -0.004, 0.4, "INCONCLUSIVE"), arm("b", -0.03, 2e-6, "SHIP")],
        guardrails: [],
        sequential: {
          decision: "STOP_EFFICACY",
          stopping_reason: "Efficacy boundary crossed at look 1.",
          interim_looks: [{ look: 1, information_fraction: 0.5, z: 3.4, z_boundary: 2.963, status: "stop_efficacy" }],
        },
        warnings: [],
        segments: {},
      },
    }),
    analyze: vi.fn(),
    reportUrl: (id: number, fmt: string) => `/api/v1/experiments/${id}/report?fmt=${fmt}`,
    sampleSize: (...args: unknown[]) => sampleSize(...args),
    createExperiment: (...args: unknown[]) => createExperiment(...args),
    preregister: (...args: unknown[]) => preregister(...args),
  },
}));

vi.mock("../src/components/Plot", () => ({ default: () => null }));

beforeEach(() => {
  sampleSize.mockReset();
  createExperiment.mockReset();
  preregister.mockReset();
});

describe("A/B/n results", () => {
  it("shows every arm with Holm p-values and the direction", async () => {
    render(<MemoryRouter><FrequentistPage /></MemoryRouter>);
    expect(await screen.findByText("A/B/n: every arm vs. control")).toBeTruthy();
    expect(screen.getByText("97.5% simultaneous CI")).toBeTruthy();
    expect(screen.getByText(/Lower values are better/)).toBeTruthy();
    expect(screen.getByText(/Detailed view: arm "b"/)).toBeTruthy();
    expect(screen.getAllByRole("row")).toHaveLength(3);
  });

  it("names the recommended arm and each arm's decision", async () => {
    render(<MemoryRouter><DecisionPage /></MemoryRouter>);
    expect(await screen.findByText("b", { selector: "strong" })).toBeTruthy();
    expect(screen.getByText("NOT_SIGNIFICANT")).toBeTruthy();
  });

  it("lists the interim looks of a group-sequential plan", async () => {
    render(<MemoryRouter><DecisionPage /></MemoryRouter>);
    expect(await screen.findByText("Efficacy boundary crossed at look 1.")).toBeTruthy();
    expect(screen.getByText("± 2.963")).toBeTruthy();
    expect(screen.getByText("stop efficacy")).toBeTruthy();
  });
});

describe("Designer", () => {
  it("sends the direction, a one-sided test towards improvement, and the arms", async () => {
    sampleSize.mockResolvedValue({ n_total: 9000, n_control: 3000, n_treatment: 3000, alpha_per_comparison: 0.025, power_curve: [] });
    createExperiment.mockResolvedValue({ id: 7 });
    preregister.mockResolvedValue({});
    render(<MemoryRouter><Designer /></MemoryRouter>);
    fireEvent.change(screen.getByLabelText("Better direction of the primary metric"), { target: { value: "lower" } });
    fireEvent.change(screen.getByLabelText(/^Test/), { target: { value: "one-sided" } });
    fireEvent.change(screen.getByLabelText(/Treatment arm labels/), { target: { value: "a, b" } });
    fireEvent.click(screen.getByRole("button", { name: /Calculate sample size/ }));
    await waitFor(() => expect(preregister).toHaveBeenCalledWith(7));

    const design = sampleSize.mock.calls[0][0] as Record<string, unknown>;
    expect(design).toMatchObject({ higher_is_better: false, alternative: "less", n_variants: 3 });
    const created = createExperiment.mock.calls[0][0] as Record<string, unknown>;
    expect(created).toMatchObject({ higher_is_better: false, treatment_labels: ["a", "b"] });
    expect(created).not.toHaveProperty("expected_allocation");
    expect((created.config as Record<string, unknown>).alternative).toBe("less");
    expect(await screen.findByText(/2 arms, alpha per comparison 0.025/)).toBeTruthy();
  });

  it("designs a revenue metric from its mean and standard deviation", async () => {
    sampleSize.mockResolvedValue({ n_total: 12000, n_control: 6000, n_treatment: 6000, alpha_per_comparison: 0.05, power_curve: [] });
    createExperiment.mockResolvedValue({ id: 9 });
    preregister.mockResolvedValue({});
    render(<MemoryRouter><Designer /></MemoryRouter>);
    fireEvent.change(screen.getByLabelText("Metric type"), { target: { value: "revenue" } });
    expect(screen.queryByLabelText("Baseline conversion rate")).toBeNull();
    fireEvent.change(screen.getByLabelText(/^Standard deviation/), { target: { value: "35" } });
    fireEvent.change(screen.getByLabelText("Guardrail metric column (optional)"), { target: { value: "latency_ms" } });
    fireEvent.change(screen.getByLabelText("Better direction of the guardrail"), { target: { value: "lower" } });
    fireEvent.click(screen.getByRole("button", { name: /Calculate sample size/ }));
    await waitFor(() => expect(preregister).toHaveBeenCalledWith(9));
    const design = sampleSize.mock.calls[0][0] as Record<string, unknown>;
    expect(design).toMatchObject({ metric_type: "revenue", baseline_mean: 20, std: 35, mde_absolute: 2 });
    expect(design).not.toHaveProperty("baseline_rate");
    expect(createExperiment.mock.calls[0][0]).toMatchObject({
      metric_type: "revenue",
      primary_metric: "revenue",
      guardrails: [{ metric: "latency_ms", margin: 0.1, higher_is_better: false }],
    });
  });

  it("sends the labels used in the data, such as 0 and 1", async () => {
    sampleSize.mockResolvedValue({ n_total: 4000, n_control: 2000, n_treatment: 2000, alpha_per_comparison: 0.05, power_curve: [] });
    createExperiment.mockResolvedValue({ id: 10 });
    preregister.mockResolvedValue({});
    render(<MemoryRouter><Designer /></MemoryRouter>);
    fireEvent.change(screen.getByLabelText(/^Control arm label/), { target: { value: "0" } });
    fireEvent.change(screen.getByLabelText(/^Treatment arm labels/), { target: { value: "1" } });
    fireEvent.click(screen.getByRole("button", { name: /Calculate sample size/ }));
    await waitFor(() => expect(preregister).toHaveBeenCalledWith(10));
    expect(createExperiment.mock.calls[0][0]).toMatchObject({
      control_label: "0",
      treatment_labels: ["1"],
      expected_allocation: { "0": 0.5, "1": 0.5 },
    });
  });

  it("keeps a two-arm design with the chosen allocation", async () => {
    sampleSize.mockResolvedValue({ n_total: 4000, n_control: 2000, n_treatment: 2000, alpha_per_comparison: 0.05, power_curve: [] });
    createExperiment.mockResolvedValue({ id: 8 });
    preregister.mockResolvedValue({});
    render(<MemoryRouter><Designer /></MemoryRouter>);
    fireEvent.change(screen.getByLabelText(/^Stopping rule/), { target: { value: "obrien_fleming" } });
    fireEvent.click(screen.getByRole("button", { name: /Calculate sample size/ }));
    await waitFor(() => expect(preregister).toHaveBeenCalledWith(8));
    const created = createExperiment.mock.calls[0][0] as Record<string, unknown>;
    expect(created.expected_allocation).toEqual({ control: 0.5, treatment: 0.5 });
    expect((created.config as Record<string, unknown>).stopping_rule).toBe("obrien_fleming");
    expect(sampleSize.mock.calls[0][0]).toMatchObject({ higher_is_better: true, alternative: "two-sided", n_variants: 2 });
  });
});
