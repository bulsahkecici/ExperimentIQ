import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { fmtCount, fmtNum, fmtPct } from "../components/format";
import { DataTable, Empty, Figures, Page, Section } from "../components/Page";
import { useExperiments } from "../hooks/useExperiment";
import { api } from "../services/api";
import type { Settings } from "../types/api";

export function HistoryPage() {
  const { items, error, loading } = useExperiments();
  return (
    <Page title="Experiment History" lead="Open an analysed experiment to see its results." error={error}>
      {!loading && !error && items.length === 0 && <Empty text="No experiments yet." />}
      {items.length > 0 && (
        <DataTable head={["ID", "Name", "Primary metric", "Status", "Planned sample"]}>
          {items.map((item) => (
            <tr key={item.id}>
              <td>{item.id}</td>
              <td className="font-semibold">
                {item.latest_run_id ? (
                  <Link className="link" to={`/decision?experiment=${item.id}`}>
                    {item.name}
                  </Link>
                ) : (
                  item.name
                )}
              </td>
              <td>{item.primary_metric ?? "—"}</td>
              <td>{item.status.toLowerCase()}</td>
              <td>{fmtCount(item.planned_sample_size)}</td>
            </tr>
          ))}
        </DataTable>
      )}
    </Page>
  );
}

const METHODS: Array<[topic: string, text: string]> = [
  ["Unit of analysis", "Event rows are aggregated to the randomization unit before inference. Cluster-randomized experiments are analysed with a cluster-level delta-method estimator."],
  ["Tests", "Binary metrics use a two-proportion z-test and a Beta-Binomial posterior. Continuous metrics use Welch's t-test and a Bayesian bootstrap. Ratio metrics use the delta method. Mann-Whitney is interpreted as a stochastic superiority test, not automatically as a median test."],
  ["Variance reduction", "CUPED uses only pre-treatment covariates and is reported next to, not instead of, the pre-registered test."],
  ["Interim looks", "Sequential decisions use exact Lan-DeMets O'Brien-Fleming boundaries; a negative crossing stops for harm. Fixed-horizon p-values at interim looks are descriptive only."],
  ["Ship rule", "SHIP requires valid data, a frozen pre-registration with an explicit minimum practical effect and planned sample size, a confidence interval above that threshold, and non-inferior guardrails. p < 0.05 is never sufficient on its own."],
  ["Direction and several arms", "The direction of improvement is frozen with the plan: for a lower-is-better metric (churn, refunds, latency) the rule is applied to the reduction. In an A/B/n test every arm is compared with control with a Holm correction and Bonferroni-simultaneous intervals."],
];

export function MethodologyPage() {
  return (
    <Page title="Methodology">
      <dl>
        {METHODS.map(([topic, text]) => (
          <div key={topic} className="grid gap-x-8 gap-y-1 border-t border-line py-5 md:grid-cols-[240px_1fr]">
            <dt className="font-bold">{topic}</dt>
            <dd className="max-w-[72ch]">{text}</dd>
          </div>
        ))}
      </dl>
    </Page>
  );
}

type Num = number | undefined;
interface BenchmarkReport {
  status?: string;
  message?: string;
  mode?: string;
  runtime_seconds?: number;
  aa?: { n_sims: number; type_i_error: number; type_i_mc_se: Num; coverage: number; coverage_mc_se: Num };
  power?: { n_sims: number; empirical_power: number; empirical_power_mc_se: Num; analytic_power: number };
  cuped?: { n_sims: number; mean_variance_reduction: number; adjusted_type_i: number; adjusted_type_i_mc_se: Num };
  peeking?: {
    n_sims: number;
    n_looks: number;
    fixed_horizon_type_i: number;
    fixed_horizon_mc_se: Num;
    repeated_peeking_type_i: number;
    repeated_peeking_mc_se: Num;
    obrien_fleming_type_i?: number;
    obrien_fleming_mc_se?: Num;
  };
  multi_arm?: {
    n_sims: number;
    n_treatment_arms: number;
    fwer_holm: number;
    fwer_holm_mc_se: Num;
    fwer_unadjusted: number;
    fwer_unadjusted_mc_se: Num;
    joint_coverage_bonferroni: number;
    joint_coverage_mc_se: Num;
  };
}

function withSe(value: Num, se: Num, digits = 3) {
  if (value === undefined) return "—";
  return se === undefined ? fmtNum(value, digits) : `${fmtNum(value, digits)} ± ${fmtNum(se, digits)}`;
}

function benchmarkRows(report: BenchmarkReport): [string, string, string, string][] {
  const rows: [string, string, string, string][] = [];
  const { aa, power, cuped, peeking, multi_arm: abn } = report;
  if (aa) {
    rows.push(["A/A Type I error", withSe(aa.type_i_error, aa.type_i_mc_se), "0.050", String(aa.n_sims)]);
    rows.push(["95% CI coverage", withSe(aa.coverage, aa.coverage_mc_se), "0.950", String(aa.n_sims)]);
  }
  if (power) rows.push(["Power at the planned MDE", withSe(power.empirical_power, power.empirical_power_mc_se), fmtNum(power.analytic_power), String(power.n_sims)]);
  if (cuped) {
    rows.push(["CUPED variance reduction", fmtPct(cuped.mean_variance_reduction, 1), "—", String(cuped.n_sims)]);
    rows.push(["CUPED Type I error", withSe(cuped.adjusted_type_i, cuped.adjusted_type_i_mc_se), "0.050", String(cuped.n_sims)]);
  }
  if (peeking) {
    rows.push([`Naive peeking (${peeking.n_looks} looks)`, withSe(peeking.repeated_peeking_type_i, peeking.repeated_peeking_mc_se), "0.050", String(peeking.n_sims)]);
    if (peeking.obrien_fleming_type_i !== undefined)
      rows.push([`O'Brien-Fleming (${peeking.n_looks} looks)`, withSe(peeking.obrien_fleming_type_i, peeking.obrien_fleming_mc_se), "0.050", String(peeking.n_sims)]);
    rows.push(["Single fixed-horizon look", withSe(peeking.fixed_horizon_type_i, peeking.fixed_horizon_mc_se), "0.050", String(peeking.n_sims)]);
  }
  if (abn) {
    const k = abn.n_treatment_arms;
    rows.push([`A/B/n false winner, unadjusted (${k} arms)`, withSe(abn.fwer_unadjusted, abn.fwer_unadjusted_mc_se), "0.050", String(abn.n_sims)]);
    rows.push([`A/B/n false winner, Holm (${k} arms)`, withSe(abn.fwer_holm, abn.fwer_holm_mc_se), "0.050", String(abn.n_sims)]);
    rows.push([`A/B/n joint CI coverage (Bonferroni)`, withSe(abn.joint_coverage_bonferroni, abn.joint_coverage_mc_se), "0.950", String(abn.n_sims)]);
  }
  return rows;
}

export function BenchmarksPage() {
  const [data, setData] = useState<BenchmarkReport | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const load = () => api.benchmarks().then((d) => setData(d as BenchmarkReport)).catch((err) => setError(err.message));
  useEffect(() => { void load(); }, []);

  const run = async () => {
    setBusy(true);
    try {
      setData((await api.runSimulation("quick")) as BenchmarkReport);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Benchmark failed");
    } finally {
      setBusy(false);
    }
  };

  const rows = data ? benchmarkRows(data) : [];
  return (
    <Page
      title="Benchmark Results"
      lead="Simulated experiments with a known answer, run through the same engine."
      error={error}
      action={
        <button className="btn-band" onClick={run} disabled={busy}>
          {busy ? "Running (background job)…" : "Run quick validation"}
        </button>
      }
    >
      {data?.status === "not_run" && <Empty text={data.message ?? "No validation report yet."} />}
      {rows.length > 0 && (
        <Section
          note={`Monte Carlo validation, ${data?.mode} mode${data?.runtime_seconds ? `, ${data.runtime_seconds.toFixed(1)} s` : ""}. Values are estimate ± Monte Carlo standard error.`}
        >
          <DataTable head={["Check", "Observed", "Target", "Simulations"]}>
            {rows.map(([check, observed, target, sims]) => (
              <tr key={check}>
                <td className="font-semibold">{check}</td>
                <td>{observed}</td>
                <td>{target}</td>
                <td>{fmtCount(Number(sims))}</td>
              </tr>
            ))}
          </DataTable>
        </Section>
      )}
    </Page>
  );
}

const DATABASES: Record<string, string> = { sqlite: "SQLite", postgresql: "PostgreSQL" };

export function SettingsPage() {
  const [health, setHealth] = useState<string>("checking");
  const [settings, setSettings] = useState<Settings | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    api.settings().then(setSettings).catch((err) => setError(err.message));
    api.health().then((h) => setHealth(h.status)).catch(() => setHealth("unreachable"));
  }, []);
  return (
    <Page title="Settings" lead="Set through environment variables; see .env.example." error={error}>
      <Figures
        items={[
          ["API health", health],
          ["Version", settings?.version ?? "—"],
          ["Random seed", settings?.random_seed ?? "—"],
          ["Database", settings ? (DATABASES[settings.database] ?? settings.database) : "—"],
          ["Largest upload", settings ? `${settings.max_upload_mb} MB` : "—"],
        ]}
      />
    </Page>
  );
}
