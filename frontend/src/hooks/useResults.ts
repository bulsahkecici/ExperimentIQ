import { useCallback, useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { api } from "../services/api";
import type { AnalysisResult } from "../types/api";

/**
 * Results of the experiment named in the URL (`?experiment=3`, set by the history page),
 * or else of the most recent completed analysis.
 */
export function useResults() {
  const [params] = useSearchParams();
  const selected = Number(params.get("experiment")) || null;
  const [experimentId, setExperimentId] = useState<number | null>(null);
  const [results, setResults] = useState<AnalysisResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  /** True once it is known that no experiment has been analysed. */
  const [empty, setEmpty] = useState(false);
  const latestRequest = useRef(0);

  const load = useCallback(async (id?: number) => {
    const request = ++latestRequest.current;
    const isCurrent = () => request === latestRequest.current;
    try {
      let target = id;
      if (target === undefined) {
        const experiments = await api.experiments();
        // The most recent analysis run across experiments, not the newest experiment.
        target = experiments
          .filter((experiment) => experiment.latest_run_id)
          .sort((a, b) => (b.latest_run_id ?? 0) - (a.latest_run_id ?? 0))[0]?.id;
      }
      const loaded = target === undefined ? null : await api.results(target);
      if (!isCurrent()) return;
      setExperimentId(target ?? null);
      setResults(loaded);
      setEmpty(loaded === null);
      setError(null);
    } catch (err) {
      if (!isCurrent()) return;
      setExperimentId(null);
      setResults(null);
      setEmpty(false);
      setError(err instanceof Error ? err.message : "No results yet");
    }
  }, []);

  useEffect(() => {
    void load(selected ?? undefined);
  }, [load, selected]);

  return { experimentId, selected, results, error, empty, load };
}
