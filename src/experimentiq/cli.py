"""Command-line interface for the statistical engine."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from experimentiq.datasets.hillstrom import prepare_hillstrom
from experimentiq.design.sample_size import sample_size_binary
from experimentiq.simulation.generator import generate_experiment
from experimentiq.simulation.monte_carlo import run_validation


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

    bench = sub.add_parser("validate")
    bench.add_argument("--mode", choices=["quick", "full"], default="quick")
    bench.add_argument("--out", type=Path, default=Path("reports/validation_quick.json"))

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
    elif args.command == "validate":
        result = run_validation(mode=args.mode)
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(result, indent=2, default=str))
        print(json.dumps({k: result[k] for k in ["mode", "runtime_seconds"]}, indent=2))


if __name__ == "__main__":
    main()
