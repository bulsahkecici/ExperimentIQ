import { useState } from "react";
import { Link } from "react-router-dom";
import { fmtCount, fmtLift, fmtLiftRange, fmtNum, fmtP, fmtPct } from "../components/format";
import { IntervalPlot } from "../components/IntervalPlot";
import { isRateMetric, practicalThreshold } from "../components/results";
import { Empty, Figures, Page, Section } from "../components/Page";
import { guardrailStatus, srmStatus, toneOf } from "../components/status";
import { StatusMark } from "../components/StatusMark";
import { Verdict } from "../components/Verdict";
import { useExperiments } from "../hooks/useExperiment";
import { useLatestResults } from "../hooks/useResults";
import { api } from "../services/api";

export function Overview() {
  const { items, error, reload } = useExperiments();
  const { results, error: resultError, load } = useLatestResults();
  const [busy, setBusy] = useState(false);
  const [localError, setLocalError] = useState<string | null>(null);
  const freq = results?.analysis?.frequentist;
  const desc = results?.analysis?.descriptives;
  const bayes = results?.analysis?.bayesian;
  const decision = results?.decision;
  const method = results?.analysis?.methodology;
  const metric = method?.primary_metric ?? "primary metric";
  const isRate = isRateMetric(results);
  const mean = (value: unknown) => (isRate ? fmtPct(value) : fmtNum(value, 4));
  const experiment = items.find((x) => x.id === results?.experiment_id);
  const srm = srmStatus(results);
  const guardrails = guardrailStatus(results);

  const seed = async () => {
    setBusy(true);
    try {
      const demo = await api.seedDemo();
      await api.analyze(demo.experiment_id);
      await reload();
      await load(demo.experiment_id);
      setLocalError(null);
    } catch (err) {
      setLocalError(err instanceof Error ? err.message : "Demo failed");
    } finally {
      setBusy(false);
    }
  };

  return (
    <Page
      title="Experiment status"
      lead={results ? `Latest analysis: #${results.experiment_id}${experiment ? ` ${experiment.name}` : ""}` : undefined}
      error={error || resultError || localError}
      action={
        <button className="btn-band" onClick={seed} disabled={busy}>
          {busy ? "Running demo…" : "Load demo experiment"}
        </button>
      }
    >
      {!results && <Empty text="Nothing analysed yet. Load the demo experiment, or design your own and upload its data." />}
      {decision && (
        <Verdict
          label={decision.label}
          figure={
            freq
              ? {
                  value: fmtLift(freq.estimate, isRate),
                  caption: freq.ci ? `${Math.round(freq.ci.level * 100)}% interval ${fmtLiftRange(freq.ci.low, freq.ci.high, isRate)}` : metric,
                }
              : undefined
          }
        >
          <p>{decision.explanation}</p>
          <p>
            <Link className="font-semibold underline underline-offset-2" to="/decision">
              Read the decision report
            </Link>
          </p>
        </Verdict>
      )}
      {results?.analysis?.warnings?.map((warning) => (
        <p key={warning} className="mb-4 text-sm">
          <StatusMark tone="warn">{warning}</StatusMark>
        </p>
      ))}
      {freq && (
        <Section title={`Effect on ${metric}`}>
          {freq.ci && (
            <IntervalPlot
              rows={[{ label: "Treatment", estimate: freq.estimate, low: freq.ci.low, high: freq.ci.high }]}
              isRate={isRate}
              threshold={practicalThreshold(results)}
            />
          )}
          <Figures
            items={[
              ["Control", mean(desc?.metric_control)],
              ["Treatment", mean(desc?.metric_treatment)],
              ["Relative lift", fmtPct(freq.extras?.relative_lift)],
              ["P-value", fmtP(freq.p_value)],
              ["Probability treatment is better", fmtNum(bayes?.probability_of_superiority ?? bayes?.overall?.probability_of_superiority, 3)],
              ["Users analysed", fmtCount(freq.n_control + freq.n_treatment)],
              ["Sample ratio check", <StatusMark tone={toneOf(srm)}>{srm}</StatusMark>],
              ["Guardrails", <StatusMark tone={toneOf(guardrails)}>{guardrails}</StatusMark>],
            ]}
          />
        </Section>
      )}
      {items.length > 0 && (
        <p className="text-sm text-muted">
          {items.length} {items.length === 1 ? "experiment" : "experiments"} in total, {items.filter((x) => x.status === "RUNNING").length} running.{" "}
          <Link className="link" to="/history">
            See the history
          </Link>
        </p>
      )}
    </Page>
  );
}
