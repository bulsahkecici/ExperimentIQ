import type {
  AnalysisResult,
  ExperimentSummary,
  Job,
  QualityReport,
  SampleSizeResult,
  SequentialLook,
  SequentialResult,
  Settings,
} from "../types/api";

const API = "/api/v1";

/** "power: Input should be less than 1"; the location is ["body", field, ...]. */
function validationMessage({ loc = [], msg }: { loc?: Array<string | number>; msg?: string }): string {
  const field = loc.slice(1).join(".").replace(/_/g, " ");
  return field ? `${field}: ${msg}` : `${msg}`;
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API}${path}`, init);
  if (!response.ok) {
    let detail = `Request failed (${response.status})`;
    const text = await response.text();
    try {
      const body = JSON.parse(text);
      if (typeof body.detail === "string") detail = body.detail;
      else if (Array.isArray(body.detail)) detail = body.detail.map(validationMessage).join("; ");
    } catch {
      if (text) detail = text;
    }
    throw new Error(detail);
  }
  return (await response.json()) as T;
}

const json = (body: unknown): RequestInit => ({
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(body),
});

const sleep = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms));

export const api = {
  health: () => request<{ status: string }>("/health"),
  settings: () => request<Settings>("/settings"),
  experiments: () => request<ExperimentSummary[]>("/experiments"),
  experiment: (id: number) => request<Record<string, unknown>>(`/experiments/${id}`),
  createExperiment: (payload: unknown) => request<{ id: number }>("/experiments", json(payload)),
  sampleSize: (payload: unknown) => request<SampleSizeResult>("/design/sample-size", json(payload)),
  upload: async (id: number, file: File) => {
    const data = new FormData();
    data.append("file", file);
    return request<{ n_rows: number; columns: string[]; suggested_mapping: Record<string, string | null> }>(
      `/experiments/${id}/upload`,
      { method: "POST", body: data },
    );
  },
  map: (id: number, mapping: Record<string, string>) => request<unknown>(`/experiments/${id}/map`, json({ mapping })),
  validate: (id: number) => request<QualityReport>(`/experiments/${id}/validate`, { method: "POST" }),
  analyze: (id: number) => request<AnalysisResult>(`/experiments/${id}/analyze`, { method: "POST" }),
  results: (id: number) => request<AnalysisResult>(`/experiments/${id}/results`),
  seedDemo: () => request<{ experiment_id: number }>("/demo/seed", { method: "POST" }),
  preregister: (id: number) => request<unknown>(`/experiments/${id}/preregister`, { method: "POST" }),
  sequential: (looks: SequentialLook[], plannedTotal: number, higherIsBetter = true) =>
    request<SequentialResult>(
      "/analysis/sequential",
      json({ looks, planned_n_total: plannedTotal, higher_is_better: higherIsBetter }),
    ),
  benchmarks: () => request<Record<string, unknown>>("/benchmarks"),
  job: <T,>(id: string) => request<Job<T>>(`/jobs/${id}`),
  /** Start a quick validation run and poll until the background job finishes. */
  runSimulation: async (mode = "quick", pollMs = 1000) => {
    const { job_id } = await request<{ job_id: string }>("/simulation/run", json({ mode, seed: 42 }));
    for (;;) {
      const job = await api.job<Record<string, unknown>>(job_id);
      if (job.status === "completed") return job.result ?? {};
      if (job.status === "failed") throw new Error(job.error ?? "Simulation failed");
      await sleep(pollMs);
    }
  },
  reportUrl: (id: number, fmt: string) => `${API}/experiments/${id}/report?fmt=${fmt}`,
};
