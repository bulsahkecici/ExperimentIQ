"""Command-line interface for the statistical engine."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from experimentiq.datasets.case_studies import online_retail_case_study, upworthy_case_study
from experimentiq.datasets.hillstrom import prepare_hillstrom
from experimentiq.datasets.online_retail import assign_arms, customer_outcomes, load_transactions
from experimentiq.datasets.upworthy import load_packages, prepare_upworthy
from experimentiq.design.sample_size import sample_size_binary
from experimentiq.simulation.decision_suite import run_decision_suite
from experimentiq.simulation.generator import generate_experiment
from experimentiq.simulation.monte_carlo import run_validation

UPWORTHY_RAW = Path("data/raw/upworthy_exploratory_packages.csv")
RETAIL_RAW = Path("data/raw/online_retail_II.zip")


def main() -> None:
    parser = argparse.ArgumentParser(prog="experimentiq")
    sub = parser.add_subparsers(dest="command", required=True)

    design = sub.add_parser("sample-size")
    design.add_argument("--baseline", type=float, required=True)
    design.add_argument("--mde", type=float, required=True)

    demo = sub.add_parser("demo-data")
    demo.add_argument("--out", type=Path, default=Path("data/synthetic/demo_experiment.csv"))
    demo.add_argument("--n", type=int, default=4000)
    demo.add_argument("--effect", type=float, default=0.025)

    hill = sub.add_parser(
        "prepare-hillstrom", help="Convert the raw Hillstrom CSV to the canonical schema"
    )
    hill.add_argument("--raw", type=Path, default=Path("data/raw/hillstrom.csv"))
    hill.add_argument("--arm", choices=["womens", "mens", "all"], default="womens")
    hill.add_argument("--out", type=Path, default=None)

    upworthy = sub.add_parser(
        "prepare-upworthy", help="Expand one Upworthy headline test to one row per viewer"
    )
    upworthy.add_argument("--raw", type=Path, default=UPWORTHY_RAW)
    upworthy.add_argument("--test-id", required=True)
    upworthy.add_argument("--out", type=Path, default=None)

    retail = sub.add_parser(
        "prepare-online-retail", help="Split Online Retail II customers into random arms"
    )
    retail.add_argument("--raw", type=Path, default=RETAIL_RAW)
    retail.add_argument("--seed", type=int, default=42)
    retail.add_argument(
        "--lift", type=float, default=0.0, help="simulated revenue lift, such as 0.2"
    )
    retail.add_argument("--out", type=Path, default=Path("data/processed/online_retail_split.csv"))

    study = sub.add_parser("case-study", help="Recompute the numbers in a dataset report")
    study.add_argument("dataset", choices=["upworthy", "online-retail"])
    study.add_argument("--raw", type=Path, default=None)
    study.add_argument("--out", type=Path, default=None)

    bench = sub.add_parser("validate")
    bench.add_argument("--mode", choices=["quick", "full"], default="quick")
    bench.add_argument("--out", type=Path, default=Path("reports/validation_quick.json"))
    bench.add_argument("--workers", type=int, default=1, help="number of processes")

    suite = sub.add_parser(
        "validate-decisions", help="Simulate whole experiments and check the error rates"
    )
    suite.add_argument("--mode", choices=["quick", "full"], default="quick")
    suite.add_argument("--out", type=Path, default=Path("reports/validation_decisions.json"))
    suite.add_argument("--workers", type=int, default=1, help="number of processes")

    args = parser.parse_args()
    if args.command == "sample-size":
        print(json.dumps(sample_size_binary(args.baseline, mde_absolute=args.mde), indent=2))
    elif args.command == "demo-data":
        args.out.parent.mkdir(parents=True, exist_ok=True)
        frame = generate_experiment(
            n_users=args.n, absolute_effect=args.effect, scenario="positive", seed=42
        )
        frame.to_csv(args.out, index=False)
        print(f"Wrote {args.out}")
    elif args.command == "prepare-hillstrom":
        name = "hillstrom_abn" if args.arm == "all" else f"hillstrom_{args.arm}_vs_none"
        out = args.out or Path(f"data/processed/{name}.csv")
        out.parent.mkdir(parents=True, exist_ok=True)
        frame = prepare_hillstrom(args.raw, treatment_arm=args.arm)
        frame.to_csv(out, index=False)
        print(f"Wrote {out} ({len(frame)} rows)")
    elif args.command == "prepare-upworthy":
        out = args.out or Path(f"data/processed/upworthy_{args.test_id}.csv")
        out.parent.mkdir(parents=True, exist_ok=True)
        frame = prepare_upworthy(load_packages(args.raw), args.test_id)
        frame.to_csv(out, index=False)
        print(f"Wrote {out} ({len(frame)} rows)")
    elif args.command == "prepare-online-retail":
        args.out.parent.mkdir(parents=True, exist_ok=True)
        customers = customer_outcomes(load_transactions(args.raw))
        frame = assign_arms(customers, seed=args.seed, lift=args.lift)
        frame.to_csv(args.out, index=False)
        print(f"Wrote {args.out} ({len(frame)} rows)")
    elif args.command == "case-study":
        if args.dataset == "upworthy":
            study_result = upworthy_case_study(args.raw or UPWORTHY_RAW)
        else:
            study_result = online_retail_case_study(args.raw or RETAIL_RAW)
        out = args.out or Path(f"reports/{args.dataset.replace('-', '_')}.json")
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(study_result, indent=2) + "\n")
        print(f"Wrote {out}")
    elif args.command == "validate":
        options = {"workers": args.workers} if args.workers > 1 else {}
        result = run_validation(mode=args.mode, **options)
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(result, indent=2, default=str))
        print(json.dumps({k: result[k] for k in ["mode", "runtime_seconds"]}, indent=2))
    elif args.command == "validate-decisions":
        result = run_decision_suite(mode=args.mode, workers=args.workers)
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(result, indent=2) + "\n")
        for name, row in result["scenarios"].items():
            print(f"{row['status']:24}{name}")
        print(f"{result['runtime_seconds']:.0f} s")


if __name__ == "__main__":
    main()
