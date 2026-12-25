import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fmtLevel } from "../src/components/format";
import { relativeLift } from "../src/components/results";
import { guardrailStatus } from "../src/components/status";
import {
  BayesianPage,
  CupedPage,
  DecisionPage,
  FrequentistPage,
  ImpactPage,
  SegmentsPage,
  SequentialPage,
} from "../src/pages/AnalysisPages";
import { HistoryPage, SettingsPage } from "../src/pages/MiscPages";
import { Overview } from "../src/pages/Overview";
import type { AnalysisResult } from "../src/types/api";

const experiments = vi.fn();
const results = vi.fn();
const sequential = vi.fn();
const settings = vi.fn();

vi.mock("../src/services/api", () => ({
  api: {
    experiments: () => experiments(),
    results: (id: number) => results(id),
    sequential: () => sequential(),
    settings: () => settings(),
    health: async () => ({ status: "ok" }),
    reportUrl: (id: number, fmt: string) => `/report/${id}/${fmt}`,
  },
}));
vi.mock("../src/components/Plot", () => ({ default: () => null }));

const result = (id: number, label = "SHIP", analysis: object = {}) => ({
  run_id: id * 10,
  experiment_id: id,
  quality: { findings: [], blocking_checks: label === "INVALID_EXPERIMENT" ? ["sample_ratio_mismatch"] : [] },
  decision: { label, reason_codes: [], explanation: `decision of ${id}` },
  impact: null,
  analysis: {
    methodology: { metric_type: "binary", primary_metric: "converted" },
    frequentist: {
      method: "z", estimand: "d", estimate: 0.03, statistic: 4, p_value: 0.001,
      ci: { low: 0.01, high: 0.05, level: 0.975, method: "score" },
      n_control: 10, n_treatment: 10, extras: {}, warnings: [],
    },
    bayesian: null, cuped: null, segments: {}, causal: null, guardrails: [], warnings: [], descriptives: null,
    ...analysis,
  },
});

const HISTORY = [
  { id: 3, name: "third", status: "PREREGISTERED", latest_run_id: null },
  { id: 2, name: "second", status: "COMPLETED", latest_run_id: 20 },
  { id: 1, name: "first", status: "COMPLETED", latest_run_id: 10 },
];

const show = (path: string) =>
  render(
    <MemoryRouter initialEntries={[path]}>
      <Routes>
        <Route path="/" element={<Overview />} />
        <Route path="/history" element={<HistoryPage />} />
        <Route path="/decision" element={<DecisionPage />} />
        <Route path="/frequentist" element={<FrequentistPage />} />
        <Route path="/bayesian" element={<BayesianPage />} />
        <Route path="/cuped" element={<CupedPage />} />
        <Route path="/segments" element={<SegmentsPage />} />
        <Route path="/impact" element={<ImpactPage />} />
        <Route path="/sequential" element={<SequentialPage />} />
        <Route path="/settings" element={<SettingsPage />} />
      </Routes>
    </MemoryRouter>,
  );

beforeEach(() => {
  experiments.mockReset().mockResolvedValue(HISTORY);
  results.mockReset().mockImplementation(async (id: number) => result(id));
  sequential.mockReset();
  settings.mockReset();
});

const RESULT_PAGES = ["/decision", "/frequentist", "/bayesian", "/cuped", "/segments", "/impact"];

describe("choosing the experiment", () => {
  it("shows the latest analysis by default", async () => {
    show("/decision");
    expect(await screen.findByText("Latest analysis: experiment #2")).toBeTruthy();
  });

  it("opens an older experiment from the history and keeps it across the tabs", async () => {
    show("/history");
    fireEvent.click(await screen.findByRole("link", { name: "first" }));
    expect(await screen.findByText("decision of 1")).toBeTruthy();
    expect(screen.getByText("Experiment #1")).toBeTruthy();
    fireEvent.click(screen.getByRole("link", { name: "Frequentist" }));
    expect(await screen.findByText("Experiment #1")).toBeTruthy();
    expect(results.mock.calls.every(([id]) => id === 1)).toBe(true);
  });

  it("offers no link for an experiment without results", async () => {
    show("/history");
    await screen.findByText("third");
    expect(screen.queryByRole("link", { name: "third" })).toBeNull();
  });
});

describe("empty and failed states", () => {
  it.each(RESULT_PAGES)("%s says what to do when nothing was analysed", async (path) => {
    experiments.mockResolvedValue([]);
    show(path);
    expect(await screen.findByText(/Nothing analysed yet/)).toBeTruthy();
    expect(screen.getByRole("link", { name: "design your own" })).toBeTruthy();
  });

  it.each(["/", "/history", "/decision"])("%s does not call a failed request empty", async (path) => {
    experiments.mockRejectedValue(new Error("Failed to fetch"));
    show(path);
    expect((await screen.findByRole("alert")).textContent).toBe("Failed to fetch");
    expect(screen.queryByText(/Nothing analysed yet|No experiments yet/)).toBeNull();
  });
});

describe("invalid experiments", () => {
  it.each(RESULT_PAGES.slice(1))("%s warns that the numbers are not evidence", async (path) => {
    results.mockResolvedValue(result(2, "INVALID_EXPERIMENT"));
    show(path);
    expect((await screen.findByRole("note")).textContent).toMatch(/invalid \(sample_ratio_mismatch\)/);
  });

  it("shows no warning for a valid experiment", async () => {
    show("/frequentist");
    await screen.findByText("Effect estimate");
    expect(screen.queryByRole("note")).toBeNull();
  });

  it("lets a long label wrap only after an underscore", async () => {
    results.mockResolvedValue(result(2, "INVALID_EXPERIMENT"));
    show("/decision");
    const label = await screen.findByText("INVALID_EXPERIMENT");
    expect(label.innerHTML).toBe("INVALID_<wbr>EXPERIMENT");
  });
});

describe("numbers and checks", () => {
  it("does not round a 97.5% interval to 98%", async () => {
    show("/");
    expect(await screen.findByText(/^97\.5% interval/)).toBeTruthy();
    expect([0.95, 0.975, 1 - 0.05 / 3].map(fmtLevel)).toEqual(["95%", "97.5%", "98.3%"]);
  });

  it("does not report a guardrail without data as harmless", async () => {
    const guardrails = [
      { metric: "latency", margin: 0.1, higher_is_better: true, error: "column 'latency' not found", non_inferior: false, harm: false },
    ];
    const missing = result(2, "INCONCLUSIVE", { guardrails });
    results.mockResolvedValue(missing);
    show("/decision");
    const row = await screen.findByRole("row", { name: /latency/ });
    expect(row.textContent).toContain("not evaluated");
    expect(row.textContent).not.toContain("✓");
    expect(guardrailStatus(missing as unknown as AnalysisResult)).toBe("Not evaluated");
  });

  it("shows the adjusted p-values of the segments", async () => {
    const mobile = {
      segment: "mobile", estimate: 0.02, ci: null, claim_type: "exploratory",
      p_value: 0.01, holm: { p_adjusted: 0.03 }, bh: { p_adjusted: 0.015 },
    };
    results.mockResolvedValue(result(2, "SHIP", { segments: { device_type: { results: [mobile] } } }));
    show("/segments");
    expect(await screen.findByRole("row", { name: "mobile +2.00 pp 0.0100 0.0300 0.0150" })).toBeTruthy();
  });
});

describe("Overview figures", () => {
  it("computes the relative lift of a mean from the two arms", () => {
    const lift = (metric_control: number, metric_treatment: number) =>
      relativeLift(result(1, "SHIP", { descriptives: { metric_control, metric_treatment } }) as unknown as AnalysisResult);
    expect(lift(2, 2.5)).toBeCloseTo(0.25);
    expect(lift(0, 1)).toBeUndefined();
  });

  it("names the arm it describes in an A/B/n test", async () => {
    const arms = [{ arm: "a" }, { arm: "b" }];
    const methodology = { metric_type: "binary", primary_metric: "converted", detailed_arm: "b" };
    results.mockResolvedValue(result(2, "SHIP", { arms, methodology }));
    show("/");
    expect(await screen.findByText('Arm "b"')).toBeTruthy();
    expect(screen.getByText("Users in these two arms")).toBeTruthy();
  });

  it("shows one money column for a revenue metric", async () => {
    const scenario = { absolute_lift_per_user: 1, incremental_units: 1200, incremental_revenue: 1200 };
    const impact = { metric_type: "revenue", unit: "currency", horizon_months: 12, base: scenario, worst: scenario, best: scenario, uncertainty_note: "" };
    results.mockResolvedValue({ ...result(2), impact });
    show("/impact");
    expect(await screen.findByRole("row", { name: "Base $1,200" })).toBeTruthy();
    expect(screen.queryByText(/currency/)).toBeNull();
  });

  it("puts the page in the browser title", async () => {
    show("/history");
    await screen.findByText("second");
    expect(document.title).toBe("Experiment History | ExperimentIQ");
  });
});

describe("SequentialPage", () => {
  it("removes the verdict when the next evaluation fails", async () => {
    sequential.mockResolvedValueOnce({ decision: "STOP_EFFICACY", stopping_reason: "crossed", interim_looks: [] });
    sequential.mockRejectedValueOnce(new Error("conversions must lie between 0 and n"));
    show("/sequential");
    const evaluate = screen.getByRole("button", { name: "Evaluate looks" });
    fireEvent.click(evaluate);
    await screen.findByText("STOP_EFFICACY");
    fireEvent.click(evaluate);
    await screen.findByRole("alert");
    await waitFor(() => expect(screen.queryByText("STOP_EFFICACY")).toBeNull());
  });
});

describe("SettingsPage", () => {
  it("shows the settings of the running API", async () => {
    settings.mockResolvedValue({ version: "9.9.9", random_seed: 7, database: "postgresql", max_upload_mb: 20 });
    show("/settings");
    expect(await screen.findByText("PostgreSQL")).toBeTruthy();
    expect(screen.getByText("7")).toBeTruthy();
    expect(screen.getByText("20 MB")).toBeTruthy();
  });
});
