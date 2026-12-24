import { useEffect, useState } from "react";
import { api } from "../services/api";
import type { ExperimentSummary } from "../types/api";

export function useExperiments() {
  const [items, setItems] = useState<ExperimentSummary[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  const reload = async () => {
    setLoading(true);
    try {
      setItems(await api.experiments());
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load experiments");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void reload();
  }, []);

  return { items, error, loading, reload };
}
