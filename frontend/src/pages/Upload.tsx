import { FormEvent, useEffect, useState } from "react";
import { Field, Page, Section } from "../components/Page";
import { StatusMark } from "../components/StatusMark";
import { api } from "../services/api";
import type { ExperimentSummary } from "../types/api";

// Mirrors experimentiq.data_quality.schema. Only user_id and variant are required;
// the other columns unlock additional checks (timestamps, covariate balance) and
// analyses (CUPED, ratio metrics, cluster randomization).
const REQUIRED = ["user_id", "variant"];
const CANONICAL = [
  ...REQUIRED,
  "converted",
  "revenue",
  "session_count",
  "experiment_id",
  "assignment_timestamp",
  "event_timestamp",
  "device_type",
  "country",
  "customer_segment",
  "pre_experiment_revenue",
  "pre_experiment_sessions",
  "pre_experiment_conversions",
  "cluster_id",
  "ratio_numerator",
  "ratio_denominator",
];

export function Upload() {
  const [experiments, setExperiments] = useState<ExperimentSummary[]>([]);
  const [experimentId, setExperimentId] = useState<number | "">("");
  const [file, setFile] = useState<File | null>(null);
  const [mapping, setMapping] = useState<Record<string, string>>({});
  const [columns, setColumns] = useState<string[]>([]);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api.experiments().then(setExperiments).catch((err) => setError(err.message));
  }, []);

  // The message, the error and the mapping belong to one upload to one experiment.
  const clear = () => {
    setMessage(null);
    setError(null);
    setColumns([]);
    setMapping({});
  };

  const onUpload = async (event: FormEvent) => {
    event.preventDefault();
    clear();
    if (!experimentId || !file) {
      setError(experimentId ? "Choose a CSV or Parquet file." : "Select an experiment.");
      return;
    }
    try {
      const result = await api.upload(Number(experimentId), file);
      setColumns(result.columns);
      const next: Record<string, string> = {};
      CANONICAL.forEach((col) => {
        next[col] = result.suggested_mapping[col] || (result.columns.includes(col) ? col : "");
      });
      setMapping(next);
      setMessage(`Uploaded ${result.n_rows} rows.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Upload failed");
    }
  };

  const saveMapping = async () => {
    if (!experimentId) return;
    setMessage(null);
    setError(null);
    try {
      await api.map(Number(experimentId), mapping);
      setMessage("Mapping saved. Run the data-quality checks next.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Mapping failed");
    }
  };

  return (
    <Page title="Data Upload" lead="CSV or Parquet, one row per user or per event." error={error}>
      {message && (
        <p role="status" className="mb-6">
          <StatusMark tone="good">{message}</StatusMark>
        </p>
      )}
      <form className="mb-10 grid max-w-2xl gap-5" onSubmit={onUpload}>
        <Field label="Experiment">
          <select className="input" value={experimentId} onChange={(e) => {
              setExperimentId(e.target.value ? Number(e.target.value) : "");
              clear();
            }}>
            <option value="">Select experiment</option>
            {experiments.map((exp) => (
              <option key={exp.id} value={exp.id}>
                #{exp.id} {exp.name}
              </option>
            ))}
          </select>
        </Field>
        <Field label="File">
          <input className="input" type="file" accept=".csv,.parquet" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
        </Field>
        <div>
          <button className="btn-primary" type="submit">Upload CSV or Parquet</button>
        </div>
      </form>
      {columns.length > 0 && (
        <Section title="Column mapping" note="Only user_id and variant are required. The other columns enable more checks and analyses.">
          <div className="grid gap-x-6 gap-y-4 sm:grid-cols-2 lg:grid-cols-4">
            {CANONICAL.map((col) => (
              <Field
                key={col}
                label={
                  <>
                    {col}
                    {REQUIRED.includes(col) && <span className="font-normal text-muted"> (required)</span>}
                  </>
                }
              >
                <select className="input" value={mapping[col] || ""} onChange={(e) => setMapping({ ...mapping, [col]: e.target.value })}>
                  <option value="">Unmapped</option>
                  {columns.map((source) => (
                    <option key={source} value={source}>{source}</option>
                  ))}
                </select>
              </Field>
            ))}
          </div>
          <button className="btn-primary mt-6" onClick={saveMapping}>Save mapping</button>
        </Section>
      )}
    </Page>
  );
}
