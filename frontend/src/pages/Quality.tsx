import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { fmtCount } from "../components/format";
import { DataTable, Field, Page, Section } from "../components/Page";
import { toneOf } from "../components/status";
import { StatusMark } from "../components/StatusMark";
import { Verdict } from "../components/Verdict";
import { api } from "../services/api";
import type { AnalysisResult, ExperimentSummary, QualityReport } from "../types/api";

export function Quality() {
  const [experiments, setExperiments] = useState<ExperimentSummary[]>([]);
  const [id, setId] = useState<number | "">("");
  const [result, setResult] = useState<QualityReport | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [analysis, setAnalysis] = useState<AnalysisResult | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    api.experiments().then(setExperiments).catch((err) => setError(err.message));
  }, []);

  const run = async () => {
    if (!id) return;
    try {
      setResult(await api.validate(Number(id)));
      setAnalysis(null);
      setError(null);
    } catch (err) {
      setResult(null);
      setAnalysis(null);
      setError(err instanceof Error ? err.message : "Validation failed");
    }
  };

  // Analysis always uses the experiment's frozen pre-registration (if any).
  const analyze = async () => {
    if (!id) return;
    setBusy(true);
    try {
      setAnalysis(await api.analyze(Number(id)));
      setError(null);
    } catch (err) {
      setAnalysis(null);
      setError(err instanceof Error ? err.message : "Analysis failed");
    } finally {
      setBusy(false);
    }
  };

  return (
    <Page title="Data Quality" lead="Checks that must pass before the result can be trusted." error={error}>
      <div className="mb-10 flex max-w-2xl flex-wrap items-end gap-3">
        <div className="min-w-[220px] flex-1">
          <Field label="Experiment">
            <select
              className="input"
              value={id}
              onChange={(e) => {
                setId(e.target.value ? Number(e.target.value) : "");
                setResult(null);
                setAnalysis(null);
                setError(null);
              }}
            >
              <option value="">Select experiment</option>
              {experiments.map((exp) => (
                <option key={exp.id} value={exp.id}>#{exp.id} {exp.name}</option>
              ))}
            </select>
          </Field>
        </div>
        <button className="btn-primary" onClick={run} disabled={!id}>Run checks</button>
      </div>
      {result && (
        <Section
          title={result.passed ? "All checks passed" : "Some checks need attention"}
          note={`${fmtCount(result.n_users)} users in ${fmtCount(result.n_rows)} rows.`}
        >
          <DataTable head={["Check", "Result", "Detail"]}>
            {result.findings.map((finding, idx) => (
              <tr key={idx}>
                <td className="font-semibold">{finding.check}</td>
                <td className="whitespace-nowrap">
                  <StatusMark tone={finding.blocks_decision ? "bad" : finding.severity === "info" ? "good" : "warn"}>
                    {finding.blocks_decision ? "blocks the decision" : finding.severity === "info" ? "ok" : finding.severity}
                  </StatusMark>
                </td>
                <td>{finding.message}</td>
              </tr>
            ))}
          </DataTable>
          <div className="mt-6 flex flex-wrap items-center gap-4">
            <button className="btn-primary" onClick={analyze} disabled={busy}>
              {busy ? "Analysing…" : "Run analysis"}
            </button>
            <span className="text-sm text-muted">Uses the frozen pre-registered plan when one exists.</span>
          </div>
        </Section>
      )}
      {analysis && (
        <Verdict label={`Decision: ${analysis.decision.label}`} tone={toneOf(analysis.decision.label)} codes={analysis.decision.reason_codes}>
          <p>{analysis.decision.explanation}</p>
          <p>
            The result pages now show this run: <Link className="underline" to="/">Overview</Link>,{" "}
            <Link className="underline" to="/decision">Decision report</Link>
          </p>
        </Verdict>
      )}
    </Page>
  );
}
