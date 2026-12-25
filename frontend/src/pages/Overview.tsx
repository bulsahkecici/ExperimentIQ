import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { fmtCount, fmtLevel, fmtLift, fmtLiftRange, fmtNum, fmtP, fmtPct } from "../components/format";
import { IntervalPlot } from "../components/IntervalPlot";
import { isRateMetric, practicalThreshold, relativeLift } from "../components/results";
import { Empty, Figures, Page, Section } from "../components/Page";
import { guardrailStatus, srmStatus, toneOf } from "../components/status";
import { StatusMark } from "../components/StatusMark";
import { Verdict } from "../components/Verdict";
import { useExperiments } from "../hooks/useExperiment";
import { useResults } from "../hooks/useResults";
import { api } from "../services/api";

export function Overview() {
  const { items, error, reload } = useExperiments();
  const { results, error: resultError, empty, selected, load } = useResults();
  const [, setParams] = useSearchParams();
  const [busy, setBusy] = useState(false);
  const [localError, setLocalError] = useState<string | null>(null);
  const freq = results?.analysis?.frequentist;
  const desc = results?.analysis?.descriptives;
  const bayes = results?.analysis?.bayesian;
  const decision = results?.decision;
  const method = results?.analysis?.methodology;
  const metric = method?.primary_metric ?? "primary metric";
  const isRate = isRateMetric(results);
  // In an A/B/n test the page describes one arm, the recommended or the strongest one.
  const arm = (results?.analysis?.arms ?? []).length > 1 ? (method?.detailed_arm ?? "Treatment") : "Treatment";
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
      if (selected) setParams({});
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
      lead={results ? `${selected ? "Experiment" : "Latest analysis:"} #${results.experiment_id}${experiment ? ` ${experiment.name}` : ""}` : undefined}
      error={error || resultError || localError}
      action={
        <button className="btn-band" onClick={seed} disabled={busy}>
          {busy ? "Running demo…" : "Load demo experiment"}
        </button>
      }
    >
      {empty && <Empty text="Nothing analysed yet. Load the demo experiment, or design your own and upload its data." />}
      {decision && (
        <Verdict
          label={decision.label}
          figure={
            freq
              ? {
                  value: fmtLift(freq.estimate, isRate),
                  caption: freq.ci ? `${fmtLevel(freq.ci.level)} interval ${fmtLiftRange(freq.ci.low, freq.ci.high, isRate)}` : metric,
                }
              : undefined
          }
        >
          <p>{decision.explanation}</p>
          <p>
            <Link className="font-semibold underline underline-offset-2" to={{ pathname: "/decision", search: selected ? `?experiment=${selected}` : "" }}>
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
              rows={[{ label: arm, estimate: freq.estimate, low: freq.ci.low, high: freq.ci.high }]}
              isRate={isRate}
              threshold={practicalThreshold(results)}
            />
          )}
          <Figures
            items={[
              ["Control", mean(desc?.metric_control)],
              [arm === "Treatment" ? arm : `Arm "${arm}"`, mean(desc?.metric_treatment)],
              ["Relative lift", fmtPct(relativeLift(results))],
              ["P-value", fmtP(freq.p_value)],
              ["Probability treatment is better", fmtNum(bayes?.probability_of_superiority ?? bayes?.overall?.probability_of_superiority, 3)],
              [arm === "Treatment" ? "Users analysed" : "Users in these two arms", fmtCount(freq.n_control + freq.n_treatment)],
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
