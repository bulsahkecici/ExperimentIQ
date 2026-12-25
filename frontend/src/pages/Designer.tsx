import { useState, type FormEvent, type ReactNode } from "react";
import { fmtCount } from "../components/format";
import { Field, Figures, Page, Section } from "../components/Page";
import Plot from "../components/Plot";
import { useChartColors } from "../hooks/useChartColors";
import { api } from "../services/api";
import type { SampleSizeResult } from "../types/api";

// Numbers stay text while they are edited, so a field can be empty; see `numbers` in onSubmit.
type DesignForm = {
  name: string;
  hypothesis: string;
  metric_type: "binary" | "continuous" | "revenue";
  primary_metric: string;
  baseline_rate: string;
  baseline_mean: string;
  std: string;
  mde_absolute: string;
  minimum_practical_effect: string;
  alpha: string;
  power: string;
  allocation: string;
  daily_traffic: string;
  direction: "higher" | "lower";
  sided: "two-sided" | "one-sided";
  stopping_rule: "fixed_horizon" | "obrien_fleming";
  planned_looks: number;
  control_label: string;
  treatment_labels: string;
  guardrail_metric: string;
  guardrail_margin: string;
  guardrail_direction: "higher" | "lower";
  monthly_users: string;
  revenue_per_conversion: string;
};

// Example values in the units of the chosen metric, applied when the type changes.
const METRIC_DEFAULTS: Record<DesignForm["metric_type"], Partial<DesignForm>> = {
  binary: { primary_metric: "converted", mde_absolute: "0.02", minimum_practical_effect: "0.005" },
  continuous: { primary_metric: "session_count", baseline_mean: "5", std: "3", mde_absolute: "0.2", minimum_practical_effect: "0.05" },
  revenue: { primary_metric: "revenue", baseline_mean: "20", std: "40", mde_absolute: "2", minimum_practical_effect: "0.5" },
};

/** The plan as it was registered. Later edits of the form must not change what is shown. */
type Registered = SampleSizeResult & { experiment_id: number; n_arms: number; planned_power: number };

type NumberKey = "baseline_rate" | "baseline_mean" | "std" | "mde_absolute" | "minimum_practical_effect" | "alpha" | "power" | "allocation" | "daily_traffic" | "guardrail_margin";

const lookTimes = (n: number) => Array.from({ length: n }, (_, i) => (i + 1) / n);

function Group({ title, note, children }: { title: string; note?: string; children: ReactNode }) {
  return (
    <fieldset className="grid gap-x-8 gap-y-4 border-t border-line py-7 first:border-t-0 first:pt-0 lg:grid-cols-[240px_1fr]">
      <div>
        <h2>{title}</h2>
        {note && <p className="mt-1 text-sm text-muted">{note}</p>}
      </div>
      <div className="grid gap-x-6 gap-y-5 sm:grid-cols-2">{children}</div>
    </fieldset>
  );
}

export function Designer() {
  const [form, setForm] = useState<DesignForm>({
    name: "Checkout conversion",
    hypothesis: "The new checkout increases conversion.",
    metric_type: "binary",
    primary_metric: "converted",
    baseline_rate: "0.1",
    baseline_mean: "20",
    std: "40",
    mde_absolute: "0.02",
    minimum_practical_effect: "0.005",
    alpha: "0.05",
    power: "0.8",
    allocation: "0.5",
    daily_traffic: "8000",
    direction: "higher",
    sided: "two-sided",
    stopping_rule: "fixed_horizon",
    planned_looks: 5,
    control_label: "control",
    treatment_labels: "treatment",
    guardrail_metric: "",
    guardrail_margin: "0.1",
    guardrail_direction: "higher",
    monthly_users: "",
    revenue_per_conversion: "",
  });
  const [result, setResult] = useState<Registered | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const colors = useChartColors();

  const set = <K extends keyof DesignForm>(key: K, value: DesignForm[K]) => setForm((prev) => ({ ...prev, [key]: value }));

  const arms = form.treatment_labels
    .split(",")
    .map((label) => label.trim())
    .filter(Boolean);
  const treatmentArms = arms.length ? arms : ["treatment"];
  const controlArm = form.control_label.trim() || "control";
  const isRate = form.metric_type === "binary";
  const higherIsBetter = form.direction === "higher";
  const alternative = form.sided === "two-sided" ? "two-sided" : higherIsBetter ? "greater" : "less";

  const onSubmit = async (event: FormEvent) => {
    event.preventDefault();
    setBusy(true);
    setResult(null);
    setError(null);
    const numbers = {
      mde: Number(form.mde_absolute),
      alpha: Number(form.alpha),
      power: Number(form.power),
      allocation: Number(form.allocation),
    };
    try {
      const design = await api.sampleSize({
        metric_type: form.metric_type,
        ...(isRate ? { baseline_rate: Number(form.baseline_rate) } : { baseline_mean: Number(form.baseline_mean), std: Number(form.std) }),
        mde_absolute: numbers.mde,
        alpha: numbers.alpha,
        power: numbers.power,
        allocation: numbers.allocation,
        alternative,
        higher_is_better: higherIsBetter,
        n_variants: treatmentArms.length + 1,
        daily_traffic: Number(form.daily_traffic),
      });
      const created = await api.createExperiment({
        name: form.name,
        hypothesis: form.hypothesis,
        primary_metric: form.primary_metric,
        metric_type: form.metric_type,
        planned_sample_size: design.n_total,
        mde: numbers.mde,
        alpha: numbers.alpha,
        power: numbers.power,
        minimum_practical_effect: Number(form.minimum_practical_effect),
        higher_is_better: higherIsBetter,
        control_label: controlArm,
        treatment_labels: treatmentArms,
        // A/B/n designs split traffic equally (the backend default).
        ...(treatmentArms.length === 1
          ? { expected_allocation: { [controlArm]: 1 - numbers.allocation, [treatmentArms[0]]: numbers.allocation } }
          : {}),
        guardrails: form.guardrail_metric
          ? [{ metric: form.guardrail_metric, margin: Number(form.guardrail_margin), higher_is_better: form.guardrail_direction === "higher" }]
          : [],
        config: {
          planned_duration_days: design.duration?.planned_days,
          stopping_rule: form.stopping_rule,
          ...(form.stopping_rule === "obrien_fleming" ? { information_fractions: lookTimes(form.planned_looks) } : {}),
          alternative,
          // Business projections are only made from values the analyst supplies.
          ...(form.monthly_users ? { monthly_users: Number(form.monthly_users) } : {}),
          ...(isRate && form.revenue_per_conversion ? { revenue_per_conversion: Number(form.revenue_per_conversion) } : {}),
        },
      });
      await api.preregister(created.id);
      setResult({ ...design, experiment_id: created.id, n_arms: treatmentArms.length, planned_power: numbers.power });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Design failed");
    } finally {
      setBusy(false);
    }
  };

  const number = (key: NumberKey, label: string, help?: string, min?: number) => (
    <Field label={label} help={help}>
      <input className="input" type="number" step="any" min={min} value={form[key]} onChange={(e) => set(key, e.target.value)} required />
    </Field>
  );

  return (
    <Page title="Experiment Designer" lead="Size the test and freeze the analysis plan before any data arrives." error={error}>
      <form onSubmit={onSubmit}>
        <Group title="Experiment">
          <Field label="Name">
            <input className="input" value={form.name} pattern=".*\S.*" title="The name cannot be blank." onChange={(e) => set("name", e.target.value)} required />
          </Field>
          <Field label="Hypothesis">
            <input className="input" value={form.hypothesis} onChange={(e) => set("hypothesis", e.target.value)} />
          </Field>
          <Field label="Control arm label" help="As written in the variant column of the data, for example 0.">
            <input className="input" value={form.control_label} onChange={(e) => set("control_label", e.target.value)} required />
          </Field>
          <Field
            label="Treatment arm labels (comma separated)"
            help="Two or more arms make an A/B/n test: each one is compared with control with a Holm correction."
          >
            <input className="input" value={form.treatment_labels} onChange={(e) => set("treatment_labels", e.target.value)} />
          </Field>
        </Group>
        <Group title="Primary metric" note="Direction and test are frozen with the plan and used by the analysis.">
          <Field label="Metric type">
            <select
              className="input"
              value={form.metric_type}
              onChange={(e) => {
                const type = e.target.value as DesignForm["metric_type"];
                setForm((prev) => ({ ...prev, ...METRIC_DEFAULTS[type], metric_type: type }));
              }}
            >
              <option value="binary">binary (conversion, churn)</option>
              <option value="continuous">continuous (sessions, minutes)</option>
              <option value="revenue">revenue per user</option>
            </select>
          </Field>
          <Field label="Primary metric column">
            <input className="input" value={form.primary_metric} onChange={(e) => set("primary_metric", e.target.value)} required />
          </Field>
          <Field label="Better direction of the primary metric">
            <select className="input" value={form.direction} onChange={(e) => set("direction", e.target.value as DesignForm["direction"])}>
              <option value="higher">higher is better (conversion, revenue)</option>
              <option value="lower">lower is better (churn, refunds, latency)</option>
            </select>
          </Field>
          {isRate ? (
            number("baseline_rate", "Baseline conversion rate")
          ) : (
            <>
              {number("baseline_mean", "Baseline mean per user")}
              {number("std", "Standard deviation per user", "Of the metric summed per user, from past data.")}
            </>
          )}
        </Group>
        <Group title="Effect and sample">
          {number("mde_absolute", "Minimum detectable effect (absolute improvement)", "For a lower-is-better metric this is a reduction.", 0)}
          {number(
            "minimum_practical_effect",
            "Minimum practical effect (absolute improvement)",
            "SHIP requires the whole interval of the improvement to exceed this value.",
            0,
          )}
          {number("alpha", "Significance level (alpha)")}
          {number("power", "Power")}
          {number("allocation", "Treatment share of traffic", "Two-arm designs only; A/B/n splits traffic equally.")}
          {number("daily_traffic", "Daily eligible users")}
          <Field label="Test">
            <select className="input" value={form.sided} onChange={(e) => set("sided", e.target.value as DesignForm["sided"])}>
              <option value="two-sided">two-sided</option>
              <option value="one-sided">one-sided, in the direction of improvement</option>
            </select>
          </Field>
          <Field
            label="Stopping rule"
            help="Interim looks need a binary metric, one treatment arm and a two-sided test. Upload the cumulative data at each look."
          >
            <select className="input" value={form.stopping_rule} onChange={(e) => set("stopping_rule", e.target.value as DesignForm["stopping_rule"])}>
              <option value="fixed_horizon">fixed horizon (one analysis)</option>
              <option value="obrien_fleming">interim looks, O'Brien-Fleming boundaries</option>
            </select>
          </Field>
          {form.stopping_rule === "obrien_fleming" && (
            <Field label="Planned looks" help="Evenly spaced and frozen with the plan. The last one is at the full sample.">
              <select className="input" value={form.planned_looks} onChange={(e) => set("planned_looks", Number(e.target.value))}>
                {[2, 3, 4, 5].map((n) => (
                  <option key={n} value={n}>
                    {n} looks: {lookTimes(n).map((t) => `${Math.round(t * 100)}%`).join(", ")} of the sample
                  </option>
                ))}
              </select>
            </Field>
          )}
        </Group>
        <Group title="Guardrail" note="A metric that must not get worse by more than the margin.">
          <Field label="Guardrail metric column (optional)">
            <input className="input" value={form.guardrail_metric} placeholder="e.g. session_count" onChange={(e) => set("guardrail_metric", e.target.value)} />
          </Field>
          {number("guardrail_margin", "Guardrail non-inferiority margin", undefined, 0)}
          <Field label="Better direction of the guardrail">
            <select
              className="input"
              value={form.guardrail_direction}
              onChange={(e) => set("guardrail_direction", e.target.value as DesignForm["guardrail_direction"])}
            >
              <option value="higher">higher is better</option>
              <option value="lower">lower is better (latency, refunds)</option>
            </select>
          </Field>
        </Group>
        <Group title="Projection" note="Left empty, no business impact is projected.">
          <Field label="Monthly eligible users (optional)">
            <input className="input" type="number" min="0" value={form.monthly_users} onChange={(e) => set("monthly_users", e.target.value)} />
          </Field>
          {isRate && (
            <Field label="Revenue per conversion (optional)">
              <input
                className="input"
                type="number"
                min="0"
                step="0.01"
                value={form.revenue_per_conversion}
                onChange={(e) => set("revenue_per_conversion", e.target.value)}
              />
            </Field>
          )}
        </Group>
        <div className="border-t border-line pt-6">
          <button className="btn-primary" type="submit" disabled={busy}>
            {busy ? "Pre-registering…" : "Calculate sample size and pre-register"}
          </button>
        </div>
      </form>
      {result && (
        <div className="mt-12">
          <Section
            title={`Experiment #${result.experiment_id} is pre-registered`}
            note={
              "The analysis plan is now frozen." +
              (result.n_arms > 1 ? ` ${result.n_arms} arms, alpha per comparison ${result.alpha_per_comparison}.` : "")
            }
          >
            <Figures
              items={[
                ["Total sample size", fmtCount(result.n_total)],
                ["Control", fmtCount(result.n_control)],
                [result.n_arms > 1 ? "Each treatment arm" : "Treatment", fmtCount(result.n_treatment)],
                ["Planned days", result.duration?.planned_days ?? "—"],
              ]}
            />
          </Section>
          <Section title="Power at the planned sample size">
            <Plot
              data={[
                {
                  x: result.power_curve.map((r) => r.improvement ?? r.mde_absolute),
                  y: result.power_curve.map((r) => r.power),
                  type: "scatter",
                  mode: "lines",
                  line: { color: colors.treatment, width: 2 },
                  hovertemplate: "improvement %{x:.4f}<br>power %{y:.1%}<extra></extra>",
                },
              ]}
              layout={{
                height: 320,
                xaxis: { title: { text: "true improvement (absolute)" } },
                yaxis: { title: { text: "power" }, range: [0, 1.02], tickformat: ".0%" },
                shapes: [
                  { type: "line", xref: "paper", x0: 0, x1: 1, y0: result.planned_power, y1: result.planned_power, line: { color: colors.muted, width: 1.5, dash: "dash" } },
                ],
                annotations: [
                  {
                    xref: "paper",
                    x: 0,
                    y: result.planned_power,
                    xanchor: "left",
                    yanchor: "bottom",
                    text: `planned power ${+(result.planned_power * 100).toFixed(2)}%`,
                    showarrow: false,
                    font: { color: colors.muted, size: 12 },
                  },
                ],
              }}
            />
          </Section>
        </div>
      )}
    </Page>
  );
}
