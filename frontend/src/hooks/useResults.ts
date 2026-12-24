import { useEffect, useState } from "react";
import { api } from "../services/api";
import type { AnalysisResult } from "../types/api";

/** Results of the most recent completed analysis (or of a given experiment). */
export function useLatestResults() {
  const [experimentId, setExperimentId] = useState<number | null>(null);
  const [results, setResults] = useState<AnalysisResult | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = async (id?: number) => {
    try {
      let target = id;
      if (target === undefined) {
        const experiments = await api.experiments();
        // The most recent analysis run across experiments, not the newest experiment.
        const latest = experiments
          .filter((experiment) => experiment.latest_run_id)
          .sort((a, b) => (b.latest_run_id ?? 0) - (a.latest_run_id ?? 0))[0];
        target = latest?.id;
        if (target === undefined) {
          setResults(null);
          setError(experiments.length ? "No completed analysis yet. Run one from the Overview page." : null);
          return;
        }
      }
      setExperimentId(target);
      setResults(await api.results(target));
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "No results yet");
    }
  };

  useEffect(() => {
    void load();
  }, []);

  return { experimentId, results, error, load };
}
