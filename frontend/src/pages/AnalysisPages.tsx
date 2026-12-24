import { useState } from "react";
import { ErrorBanner } from "../components/ErrorBanner";
import { fmtCount, fmtLift, fmtLiftRange, fmtMoney, fmtNum, fmtP, fmtPct } from "../components/format";
import { IntervalPlot } from "../components/IntervalPlot";
import { DataTable, Empty, Field, Figures, Page, Section } from "../components/Page";
import Plot from "../components/Plot";
import { isRateMetric, practicalThreshold } from "../components/results";
import { toneOf } from "../components/status";
import { StatusMark } from "../components/StatusMark";
import { Verdict } from "../components/Verdict";
import { useChartColors } from "../hooks/useChartColors";
import { useLatestResults } from "../hooks/useResults";
import { api } from "../services/api";
import type { AnalysisResult, ImpactScenario, SequentialLook, SequentialResult, TestResult } from "../types/api";

const source = (results: AnalysisResult | null) => (results ? `Latest analysis: experiment #${results.experiment_id}` : undefined);

export function FrequentistPage() {
  const { results, error, load, experimentId } = useLatestResults();
  const [localError, setLocalError] = useState<string | null>(null);
  const freq = results?.analysis?.frequentist;
  const isRate = isRateMetric(results);
  const arm = results?.analysis.methodology.detailed_arm;
  const armRows = (results?.analysis.arms ?? []).flatMap((row) =>
    row.ci ? [{ label: row.arm, estimate: row.estimate, low: row.ci.low, high: row.ci.high }] : [],
  );
  const run = async () => {
    if (!experimentId) return;
    try {
      await api.analyze(experimentId);
      await load(experimentId);
      setLocalError(null);
    } catch (err) {
      setLocalError(err instanceof Error ? err.message : "Analysis failed");
    }
  };
  return (
    <Page
      title="Frequentist Analysis"
      lead={source(results)}
      error={error || localError}
      action={<button className="btn-band" onClick={run} disabled={!experimentId}>Re-run analysis</button>}
    >
      {results && !freq && <Empty text="Inference was skipped because the data failed validity checks." />}
      {freq && (
        <>
          <ArmsTable results={results} />
          <Section
            title="Effect estimate"
            note={
              <>
                {arm && <span>Detailed view: arm "{arm}" vs. control. </span>}
                <span>{directionText(results)}</span>
              </>
            }
          >
            {freq.ci && (
              <IntervalPlot
                rows={
                  armRows.length > 1
                    ? armRows
                    : [{ label: arm ?? "Treatment", estimate: freq.estimate, low: freq.ci.low, high: freq.ci.high }]
                }
                isRate={isRate}
                threshold={practicalThreshold(results)}
              />
            )}
            <Figures
              items={[
                ["Treatment − control", fmtLift(freq.estimate, isRate, isRate ? 3 : 5)],
                [
                  freq.ci ? `${Math.round(freq.ci.level * 1000) / 10}% confidence interval` : "Confidence interval",
                  fmtLiftRange(freq.ci?.low, freq.ci?.high, isRate, isRate ? 3 : 5),
                ],
                ["P-value", fmtP(freq.p_value)],
                ["Test statistic", fmtNum(freq.statistic)],
                ["Control units", fmtCount(freq.n_control)],
                ["Treatment units", fmtCount(freq.n_treatment)],
              ]}
            />
            <p className="border-t border-line pt-3 text-sm text-muted">
              Method: {freq.method} ({freq.estimand})
            </p>
            {freq.warnings.map((w) => (
              <p key={w} className="mt-2 text-sm">
                <StatusMark tone="warn">{w}</StatusMark>
              </p>
            ))}
          </Section>
        </>
      )}
    </Page>
  );
}

function directionText(results: AnalysisResult | null): string {
  return results?.analysis.methodology.higher_is_better === false
    ? "Lower values are better: a negative estimate is an improvement."
    : "Higher values are better.";
}

function ArmsTable({ results }: { results: AnalysisResult | null }) {
  const arms = results?.analysis.arms ?? [];
  if (arms.length < 2) return null;
  const level = arms[0].ci?.level;
  const isRate = isRateMetric(results);
  return (
    <Section title="A/B/n: every arm vs. control" note={String(results?.analysis.methodology.multiplicity ?? "")}>
      <DataTable
        head={["Arm", "Estimate", level ? `${Math.round(level * 1000) / 10}% simultaneous CI` : "CI", "p", "Holm p", "Guardrails", "Decision"]}
      >
        {arms.map((row) => (
          <tr key={row.arm}>
            <td className="font-semibold">{row.arm}</td>
            <td>{fmtLift(row.estimate, isRate)}</td>
            <td className="whitespace-nowrap">{fmtLiftRange(row.ci?.low, row.ci?.high, isRate)}</td>
            <td>{fmtP(row.p_value)}</td>
            <td>{fmtP(row.p_value_holm)}</td>
            <td>
              <StatusMark tone={row.guardrails_ok ? "good" : "bad"}>{row.guardrails_ok ? "ok" : "failed"}</StatusMark>
            </td>
            <td>
              <StatusMark tone={toneOf(row.decision)}>{row.decision}</StatusMark>
            </td>
          </tr>
        ))}
      </DataTable>
    </Section>
  );
}

export function BayesianPage() {
  const { results, error } = useLatestResults();
  const colors = useChartColors();
  const raw = results?.analysis?.bayesian;
  const bayes = raw?.overall ?? raw;
  const grid = raw?.posterior_grid;
  const isRate = isRateMetric(results);
  const lift = bayes?.credible_interval_lift;
  return (
    <Page title="Bayesian Analysis" lead={source(results)} error={error}>
      {results && !bayes && <Empty text="No Bayesian summary for this analysis (invalid data, clustered, or ratio metric)." />}
      {bayes && (
        <>
          {grid && (
            <Section title="Posterior conversion rates">
              <Plot
                data={[
                  {
                    x: grid.x,
                    y: grid.control,
                    name: "Control",
                    type: "scatter",
                    mode: "lines",
                    fill: "tozeroy",
                    fillcolor: colors.controlFill,
                    line: { color: colors.control, width: 2 },
                    hovertemplate: "%{x:.2%}<extra>Control</extra>",
                  },
                  {
                    x: grid.x,
                    y: grid.treatment,
                    name: "Treatment",
                    type: "scatter",
                    mode: "lines",
                    fill: "tozeroy",
                    fillcolor: colors.treatmentFill,
                    line: { color: colors.treatment, width: 2 },
                    hovertemplate: "%{x:.2%}<extra>Treatment</extra>",
                  },
                ]}
                layout={{
                  height: 340,
                  xaxis: { title: { text: "conversion rate" }, tickformat: ".1%", showgrid: false },
                  yaxis: { title: { text: "density" }, showticklabels: false, rangemode: "tozero" },
                }}
              />
            </Section>
          )}
          <Section>
            <Figures
              items={[
                ["Probability treatment is better", fmtNum(bayes.probability_of_superiority, 4)],
                ["Expected loss if shipped", isRate ? `${fmtNum((bayes.expected_loss_ship ?? NaN) * 100, 3)} pp` : fmtNum(bayes.expected_loss_ship, 5)],
                ...(lift ? [["95% credible interval for the lift", fmtLiftRange(lift[0], lift[1], isRate)] as [string, string]] : []),
              ]}
            />
            <p className="border-t border-line pt-3 text-sm text-muted">
              Model: {raw?.model}. {bayes.interpretation_note}
            </p>
          </Section>
        </>
      )}
    </Page>
  );
}

export function CupedPage() {
  const { results, error } = useLatestResults();
  const cuped = results?.analysis?.cuped;
  const isRate = isRateMetric(results);
  const row = (label: string, test: TestResult | undefined, baseline = false) =>
    test?.ci ? [{ label, estimate: test.estimate, low: test.ci.low, high: test.ci.high, baseline }] : [];
  return (
    <Page title="Variance Reduction" lead={source(results)} error={error}>
      {results && !cuped && <Empty text="CUPED needs a pre-experiment covariate column (pre_experiment_revenue by default)." />}
      {cuped?.error && <ErrorBanner message={String(cuped.error)} />}
      {cuped && !cuped.error && (
        <Section
          title="Effect with and without CUPED"
          note="CUPED is reported alongside the pre-registered primary test; it does not replace it."
        >
          <IntervalPlot rows={[...row("Raw", cuped.raw, true), ...row("CUPED", cuped.adjusted)]} isRate={isRate} />
          <Figures
            items={[
              ["Variance reduction", fmtPct(cuped.variance_reduction)],
              ["Theta", fmtNum(cuped.theta, 4)],
              ["Raw effect", fmtLift(cuped.raw?.estimate, isRate, isRate ? 3 : 5)],
              ["CUPED effect", fmtLift(cuped.adjusted?.estimate, isRate, isRate ? 3 : 5)],
            ]}
          />
        </Section>
      )}
    </Page>
  );
}

const EXAMPLE_LOOKS: SequentialLook[] = [
  { n_control: 500, n_treatment: 500, conversions_control: 50, conversions_treatment: 58 },
  { n_control: 1000, n_treatment: 1000, conversions_control: 102, conversions_treatment: 128 },
];

const LOOK_FIELDS: Array<[field: keyof SequentialLook, label: string]> = [
  ["n_control", "Control users"],
  ["conversions_control", "Control conversions"],
  ["n_treatment", "Treatment users"],
  ["conversions_treatment", "Treatment conversions"],
];

export function SequentialPage() {
  const colors = useChartColors();
  const [planned, setPlanned] = useState(4000);
  const [higherIsBetter, setHigherIsBetter] = useState(true);
  const [looks, setLooks] = useState<SequentialLook[]>(EXAMPLE_LOOKS);
  const [result, setResult] = useState<SequentialResult | null>(null);
  const [error, setError] = useState<string | null>(null);

  const update = (index: number, field: keyof SequentialLook, value: number) =>
    setLooks((prev) => prev.map((look, i) => (i === index ? { ...look, [field]: value } : look)));

  const run = async () => {
    try {
      setResult(await api.sequential(looks, planned, higherIsBetter));
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Sequential analysis failed");
    }
  };

  const fractions = result?.interim_looks.map((l) => l.information_fraction) ?? [];
  const boundary = (name: string, sign: 1 | -1) => ({
    x: fractions,
    y: result?.interim_looks.map((l) => sign * l.z_boundary) ?? [],
    name,
    type: "scatter" as const,
    mode: "lines+markers" as const,
    showlegend: sign === 1,
    line: { color: colors.muted, width: 1.5, dash: "dash" as const },
    marker: { size: 5, color: colors.muted },
    hovertemplate: "%{y:.3f}<extra>Boundary</extra>",
  });

  return (
    <Page
      title="Sequential Monitoring"
      lead="Check planned interim looks against O'Brien-Fleming boundaries."
      error={error}
      action={<button className="btn-band" onClick={run}>Evaluate looks</button>}
    >
      {result && (
        <>
          <Verdict label={result.decision}>
            <p>{result.stopping_reason}</p>
          </Verdict>
          <Section title="z-statistic and boundaries">
            <Plot
              data={[
                boundary("Stopping boundary", 1),
                boundary("Lower boundary", -1),
                {
                  x: fractions,
                  y: result.interim_looks.map((l) => l.z),
                  name: "z (treatment − control)",
                  type: "scatter",
                  mode: "lines+markers",
                  line: { color: colors.treatment, width: 2 },
                  marker: { size: 10, color: colors.treatment, line: { width: 2, color: colors.surface } },
                  hovertemplate: "%{y:.3f}<extra>z</extra>",
                },
              ]}
              layout={{
                height: 340,
                xaxis: { title: { text: "share of the planned sample" }, tickformat: ".0%" },
                yaxis: { title: { text: "z" }, zeroline: true, zerolinecolor: colors.muted, zerolinewidth: 1 },
              }}
            />
          </Section>
        </>
      )}
      <Section
        title="Interim looks"
        note="Enter the cumulative counts at each pre-planned look. Boundaries use Lan-DeMets O'Brien-Fleming alpha spending; crossing in the negative direction stops for harm. The values below are an example."
      >
        <DataTable head={["Look", ...LOOK_FIELDS.map(([, label]) => label)]}>
          {looks.map((look, i) => (
            <tr key={i}>
              <td className="font-semibold">{i + 1}</td>
              {LOOK_FIELDS.map(([f]) => (
                <td key={f}>
                  <input
                    aria-label={`look ${i + 1} ${f}`}
                    className="input min-w-24"
                    type="number"
                    min={0}
                    value={look[f]}
                    onChange={(e) => update(i, f, Number(e.target.value))}
                  />
                </td>
              ))}
            </tr>
          ))}
        </DataTable>
        <div className="mt-4 flex gap-2">
          <button className="btn-secondary" onClick={() => setLooks((prev) => [...prev, { ...prev[prev.length - 1] }])}>Add look</button>
          <button className="btn-secondary" onClick={() => setLooks((prev) => prev.slice(0, Math.max(1, prev.length - 1)))}>Remove last</button>
        </div>
      </Section>
      <Section title="Plan">
        <div className="grid gap-x-6 gap-y-5 sm:grid-cols-2">
          <Field label="Planned maximum sample size (both arms)">
            <input className="input" type="number" min={2} value={planned} onChange={(e) => setPlanned(Number(e.target.value))} />
          </Field>
          <Field
            label="Better direction of the conversion rate"
            help="z is always treatment minus control; for a lower-is-better rate the efficacy boundary is the lower one."
          >
            <select className="input" value={higherIsBetter ? "higher" : "lower"} onChange={(e) => setHigherIsBetter(e.target.value === "higher")}>
              <option value="higher">higher is better</option>
              <option value="lower">lower is better (for example churn)</option>
            </select>
          </Field>
        </div>
      </Section>
    </Page>
  );
}

export function SegmentsPage() {
  const { results, error } = useLatestResults();
  const colors = useChartColors();
  const segmentGroups = Object.entries(results?.analysis?.segments ?? {});
  const causal = results?.analysis?.causal;
  const isRate = isRateMetric(results);
  return (
    <Page title="Segment Analysis" lead={source(results)} error={error}>
      <p className="mb-8 max-w-[75ch] text-muted">
        All evaluated segments are shown with Holm and Benjamini-Hochberg adjustments computed by the API. Segments that
        were not pre-registered are exploratory.
      </p>
      {segmentGroups.map(([column, group]) => (
        <Section key={column} title={column}>
          <IntervalPlot
            rows={group.results.map((s) => ({
              label: `${s.segment} (${s.claim_type})`,
              estimate: s.estimate,
              low: s.ci?.low ?? s.estimate,
              high: s.ci?.high ?? s.estimate,
            }))}
            isRate={isRate}
          />
        </Section>
      ))}
      {causal?.qini_curve && (
        <Section title="Qini curve" note="Exploratory, on an honest holdout. Users are ranked by predicted uplift.">
          <Plot
            data={[
              {
                x: causal.qini_curve.map((r) => r.fraction),
                y: causal.qini_curve.map((r) => r.qini),
                type: "scatter",
                mode: "lines",
                line: { color: colors.treatment, width: 2 },
                hovertemplate: "top %{x:.0%} of users<br>%{y:.1f}<extra></extra>",
              },
            ]}
            layout={{
              height: 320,
              xaxis: { title: { text: "share of users treated" }, tickformat: ".0%" },
              yaxis: { title: { text: "cumulative gain" } },
            }}
          />
        </Section>
      )}
    </Page>
  );
}

export function ImpactPage() {
  const { results, error } = useLatestResults();
  const impact = results?.impact;
  const scenarios: Array<[string, ImpactScenario]> = impact
    ? [
        ["Worst (CI low)", impact.worst],
        ["Base", impact.base],
        ["Best (CI high)", impact.best],
      ]
    : [];
  return (
    <Page title="Business Impact" lead={source(results)} error={error}>
      {results && !impact && (
        <Empty text="No business projection. Set monthly_users (and a value per conversion for money) in the experiment config; nothing is assumed." />
      )}
      {impact && (
        <Section
          title={`Projection over ${impact.horizon_months} months`}
          note={`Metric type: ${impact.metric_type}.${impact.higher_is_better === false ? " Lower is better: units are avoided, money is savings." : ""}`}
        >
          <DataTable head={["Scenario", `Incremental ${impact.unit}`, "Incremental revenue"]}>
            {scenarios.map(([label, scenario]) => (
              <tr key={label} className={label === "Base" ? "text-lg font-bold" : ""}>
                <td>{label}</td>
                <td>{fmtMoney(scenario.incremental_units)}</td>
                <td>{scenario.incremental_revenue === null ? "no monetary value supplied" : `$${fmtMoney(scenario.incremental_revenue)}`}</td>
              </tr>
            ))}
          </DataTable>
          <p className="mt-4 max-w-[75ch] text-sm text-muted">{impact.uncertainty_note}</p>
        </Section>
      )}
    </Page>
  );
}

export function DecisionPage() {
  const { results, error, experimentId } = useLatestResults();
  const decision = results?.decision;
  const guardrails = results?.analysis?.guardrails ?? [];
  const sequential = results?.analysis?.sequential;
  return (
    <Page title="Decision Report" lead={source(results)} error={error}>
      {decision && (
        <>
          <Verdict label={decision.label} codes={decision.reason_codes}>
            <p>{decision.explanation}</p>
            {decision.arm && <p>Recommended arm: <strong>{decision.arm}</strong></p>}
          </Verdict>
          {decision.per_arm && (
            <Section title="Treatment arms">
              <DataTable head={["Arm", "Decision", "Reasons"]}>
                {Object.entries(decision.per_arm).map(([arm, d]) => (
                  <tr key={arm}>
                    <td className="font-semibold">{arm}</td>
                    <td><StatusMark tone={toneOf(d.label)}>{d.label}</StatusMark></td>
                    <td className="break-words">{d.reason_codes.join(", ")}</td>
                  </tr>
                ))}
              </DataTable>
            </Section>
          )}
          {sequential && (
            <Section title="Interim looks" note={sequential.stopping_reason}>
              <DataTable head={["Look", "Information", "z", "Boundary", "Status"]}>
                {sequential.interim_looks.map((l) => (
                  <tr key={l.look}>
                    <td className="font-semibold">{l.look}</td>
                    <td>{fmtPct(l.information_fraction, 0)}</td>
                    <td>{fmtNum(l.z)}</td>
                    <td>± {fmtNum(l.z_boundary)}</td>
                    <td>{l.status.replace("_", " ")}</td>
                  </tr>
                ))}
              </DataTable>
            </Section>
          )}
          <Section title="Guardrails" note={guardrails.length === 0 ? "No guardrails were pre-registered." : undefined}>
            {guardrails.length > 0 && (
              <DataTable head={["Metric", "Margin", "Estimate", "Interval", "Non-inferior", "Harm"]}>
                {guardrails.map((g) => (
                  <tr key={g.metric}>
                    <td className="font-semibold">{g.metric}{g.higher_is_better ? "" : " (lower is better)"}</td>
                    <td>{g.margin}</td>
                    <td>{g.error ?? fmtNum(g.estimate, 4)}</td>
                    <td className="whitespace-nowrap">{g.ci ? `${fmtNum(g.ci.low, 4)} to ${fmtNum(g.ci.high, 4)}` : "—"}</td>
                    <td><StatusMark tone={g.non_inferior ? "good" : "warn"}>{g.non_inferior ? "yes" : "no"}</StatusMark></td>
                    <td><StatusMark tone={g.harm ? "bad" : "good"}>{g.harm ? "yes" : "no"}</StatusMark></td>
                  </tr>
                ))}
              </DataTable>
            )}
          </Section>
          {experimentId && (
            <Section title="Download the report">
              <div className="flex flex-wrap gap-2">
                {[["pdf", "PDF"], ["html", "HTML"], ["markdown", "Markdown"], ["csv", "CSV"], ["json", "JSON"]].map(([fmt, label]) => (
                  <a key={fmt} className="btn-secondary" href={api.reportUrl(experimentId, fmt)}>
                    {label}
                  </a>
                ))}
              </div>
            </Section>
          )}
        </>
      )}
    </Page>
  );
}
