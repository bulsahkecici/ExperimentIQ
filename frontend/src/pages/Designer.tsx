import { useState, type FormEvent, type ReactNode } from "react";
import { fmtCount } from "../components/format";
import { Field, Figures, Page, Section } from "../components/Page";
import Plot from "../components/Plot";
import { useChartColors } from "../hooks/useChartColors";
import { api } from "../services/api";
import type { SampleSizeResult } from "../types/api";

type DesignForm = {
  name: string;
  hypothesis: string;
  metric_type: "binary" | "continuous" | "revenue";
  primary_metric: string;
  baseline_rate: number;
  baseline_mean: number;
  std: number;
  mde_absolute: number;
  minimum_practical_effect: number;
  alpha: number;
  power: number;
  allocation: number;
  daily_traffic: number;
  direction: "higher" | "lower";
  sided: "two-sided" | "one-sided";
  stopping_rule: "fixed_horizon" | "obrien_fleming";
  control_label: string;
  treatment_labels: string;
  guardrail_metric: string;
  guardrail_margin: number;
  guardrail_direction: "higher" | "lower";
  monthly_users: string;
  revenue_per_conversion: string;
};

// Example values in the units of the chosen metric, applied when the type changes.
const METRIC_DEFAULTS: Record<DesignForm["metric_type"], Partial<DesignForm>> = {
  binary: { primary_metric: "converted", mde_absolute: 0.02, minimum_practical_effect: 0.005 },
  continuous: { primary_metric: "session_count", baseline_mean: 5, std: 3, mde_absolute: 0.2, minimum_practical_effect: 0.05 },
  revenue: { primary_metric: "revenue", baseline_mean: 20, std: 40, mde_absolute: 2, minimum_practical_effect: 0.5 },
};

type NumberKey = "baseline_rate" | "baseline_mean" | "std" | "mde_absolute" | "minimum_practical_effect" | "alpha" | "power" | "allocation" | "daily_traffic" | "guardrail_margin";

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
    baseline_rate: 0.1,
    baseline_mean: 20,
    std: 40,
    mde_absolute: 0.02,
    minimum_practical_effect: 0.005,
    alpha: 0.05,
    power: 0.8,
    allocation: 0.5,
    daily_traffic: 8000,
    direction: "higher",
    sided: "two-sided",
    stopping_rule: "fixed_horizon",
    control_label: "control",
    treatment_labels: "treatment",
    guardrail_metric: "",
    guardrail_margin: 0.1,
    guardrail_direction: "higher",
    monthly_users: "",
    revenue_per_conversion: "",
  });
  const [result, setResult] = useState<(SampleSizeResult & { experiment_id: number }) | null>(null);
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
    try {
      const design = await api.sampleSize({
        metric_type: form.metric_type,
        ...(isRate ? { baseline_rate: form.baseline_rate } : { baseline_mean: form.baseline_mean, std: form.std }),
        mde_absolute: form.mde_absolute,
        alpha: form.alpha,
        power: form.power,
        allocation: form.allocation,
        alternative,
        higher_is_better: higherIsBetter,
        n_variants: treatmentArms.length + 1,
        daily_traffic: form.daily_traffic,
      });
      const created = await api.createExperiment({
        name: form.name,
        hypothesis: form.hypothesis,
        primary_metric: form.primary_metric,
        metric_type: form.metric_type,
        planned_sample_size: design.n_total,
        mde: form.mde_absolute,
        alpha: form.alpha,
        power: form.power,
        minimum_practical_effect: form.minimum_practical_effect,
        higher_is_better: higherIsBetter,
        control_label: controlArm,
        treatment_labels: treatmentArms,
        // A/B/n designs split traffic equally (the backend default).
        ...(treatmentArms.length === 1
          ? { expected_allocation: { [controlArm]: 1 - form.allocation, [treatmentArms[0]]: form.allocation } }
          : {}),
        guardrails: form.guardrail_metric
          ? [{ metric: form.guardrail_metric, margin: form.guardrail_margin, higher_is_better: form.guardrail_direction === "higher" }]
          : [],
        config: {
          planned_duration_days: design.duration?.planned_days,
          stopping_rule: form.stopping_rule,
          alternative,
          // Business projections are only made from values the analyst supplies.
          ...(form.monthly_users ? { monthly_users: Number(form.monthly_users) } : {}),
          ...(isRate && form.revenue_per_conversion ? { revenue_per_conversion: Number(form.revenue_per_conversion) } : {}),
        },
      });
      await api.preregister(created.id);
      setResult({ ...design, experiment_id: created.id });
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Design failed");
    }
  };

  const number = (key: NumberKey, label: string, step: string, help?: string) => (
    <Field label={label} help={help}>
      <input className="input" type="number" step={step} value={form[key]} onChange={(e) => set(key, Number(e.target.value))} required />
    </Field>
  );

  return (
    <Page title="Experiment Designer" lead="Size the test and freeze the analysis plan before any data arrives." error={error}>
      <form onSubmit={onSubmit}>
        <Group title="Experiment">
          <Field label="Name">
            <input className="input" value={form.name} onChange={(e) => set("name", e.target.value)} required />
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
            number("baseline_rate", "Baseline conversion rate", "0.001")
          ) : (
            <>
              {number("baseline_mean", "Baseline mean per user", "any")}
              {number("std", "Standard deviation per user", "any", "Of the metric summed per user, from past data.")}
            </>
          )}
        </Group>
        <Group title="Effect and sample">
          {number("mde_absolute", "Minimum detectable effect (absolute improvement)", "any", "For a lower-is-better metric this is a reduction.")}
          {number(
            "minimum_practical_effect",
            "Minimum practical effect (absolute improvement)",
            "any",
            "SHIP requires the whole interval of the improvement to exceed this value.",
          )}
          {number("alpha", "Significance level (alpha)", "0.005")}
          {number("power", "Power", "0.05")}
          {number("allocation", "Treatment share of traffic", "0.05", "Two-arm designs only; A/B/n splits traffic equally.")}
          {number("daily_traffic", "Daily eligible users", "100")}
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
        </Group>
        <Group title="Guardrail" note="A metric that must not get worse by more than the margin.">
          <Field label="Guardrail metric column (optional)">
            <input className="input" value={form.guardrail_metric} placeholder="e.g. session_count" onChange={(e) => set("guardrail_metric", e.target.value)} />
          </Field>
          {number("guardrail_margin", "Guardrail non-inferiority margin", "any")}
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
          <button className="btn-primary" type="submit">
            Calculate sample size and pre-register
          </button>
        </div>
      </form>
      {result && (
        <div className="mt-12">
          <Section
            title={`Experiment #${result.experiment_id} is pre-registered`}
            note={
              "The analysis plan is now frozen." +
              (treatmentArms.length > 1 ? ` ${treatmentArms.length} arms, alpha per comparison ${result.alpha_per_comparison}.` : "")
            }
          >
            <Figures
              items={[
                ["Total sample size", fmtCount(result.n_total)],
                ["Control", fmtCount(result.n_control)],
                [treatmentArms.length > 1 ? "Each treatment arm" : "Treatment", fmtCount(result.n_treatment)],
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
                  { type: "line", xref: "paper", x0: 0, x1: 1, y0: form.power, y1: form.power, line: { color: colors.muted, width: 1.5, dash: "dash" } },
                ],
                annotations: [
                  {
                    xref: "paper",
                    x: 0,
                    y: form.power,
                    xanchor: "left",
                    yanchor: "bottom",
                    text: `planned power ${Math.round(form.power * 100)}%`,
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
