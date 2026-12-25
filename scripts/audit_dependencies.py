"""Audit the locked Python dependencies and fail on advisories that matter.

Two sets from ``uv.lock`` are checked:

- ``shipped``: what the Docker image installs. HIGH, CRITICAL and unrated advisories
  always fail. LOW and MODERATE ones fail unless ``audit_exceptions.json`` explains why
  they do not apply here.
- ``optional``: every other extra, including development tools. Any advisory there needs
  an exception.

Every exception names one package and one advisory and has an expiry date, after which
the audit fails again. Severities come from the OSV database (https://osv.dev).

Usage: python scripts/audit_dependencies.py [--json report.json]
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
import urllib.request
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

EXCEPTIONS = Path(__file__).with_name("audit_exceptions.json")
EXPORTS = {
    "shipped": ["--no-dev", "--extra", "postgres"],
    "optional": ["--all-extras"],
}
EXCUSABLE_IN_SHIPPED = {"LOW", "MODERATE"}


def locked_requirements(options: list[str], path: Path) -> None:
    command = ["uv", "export", "--frozen", "--no-emit-project", "--quiet", *options]
    path.write_text(subprocess.run(command, check=True, capture_output=True, text=True).stdout)


def advisories(requirements: Path) -> list[dict[str, Any]]:
    """Known advisories for a hashed requirements file."""
    command = [sys.executable, "-m", "pip_audit", "-r", str(requirements)]
    command += ["--disable-pip", "--require-hashes", "--format", "json", "--progress-spinner=off"]
    run = subprocess.run(command, capture_output=True, text=True)
    try:
        report = json.loads(run.stdout)
    except json.JSONDecodeError:
        # An audit that did not run must not look like a clean one.
        raise SystemExit(f"pip-audit failed:\n{run.stderr}") from None
    return [
        {
            "package": package["name"],
            "version": package["version"],
            "ids": sorted({vulnerability["id"], *vulnerability["aliases"]}),
            "fixed_in": vulnerability["fix_versions"],
        }
        for package in report["dependencies"]
        for vulnerability in package.get("vulns", [])
    ]


def severity(ids: list[str]) -> str:
    """OSV severity of an advisory, or UNKNOWN."""
    for name in sorted(ids, key=lambda i: not i.startswith("GHSA")):
        try:
            with urllib.request.urlopen(f"https://api.osv.dev/v1/vulns/{name}", timeout=20) as r:
                rating = (json.load(r).get("database_specific") or {}).get("severity")
        except (OSError, ValueError):
            continue
        if rating:
            return str(rating).upper()
    return "UNKNOWN"


def judge(
    found: list[dict[str, Any]], exceptions: list[dict[str, Any]], scope: str, today: date
) -> list[dict[str, Any]]:
    """Add ``blocks`` and ``reason`` to every advisory."""
    judged = []
    for advisory in found:
        match = next(
            (
                e
                for e in exceptions
                if e["package"] == advisory["package"]
                and e["id"] in advisory["ids"]
                and scope in e["scopes"]
            ),
            None,
        )
        blocks = True
        if advisory["fixed_in"]:
            reason = f"fixed in {', '.join(advisory['fixed_in'])}: update uv.lock"
        elif scope == "shipped" and advisory["severity"] not in EXCUSABLE_IN_SHIPPED:
            reason = "this severity is not accepted in the shipped image"
        elif match is None:
            reason = "no exception is recorded"
        elif date.fromisoformat(match["expires"]) < today:
            reason = f"the exception expired on {match['expires']}"
        else:
            blocks, reason = False, f"until {match['expires']}: {match['reason']}"
        judged.append({**advisory, "scope": scope, "blocks": blocks, "reason": reason})
    return judged


def main() -> int:
    parser = argparse.ArgumentParser(description="Audit the locked Python dependencies")
    parser.add_argument("--json", type=Path, default=None, help="also write the result here")
    args = parser.parse_args()
    exceptions = json.loads(EXCEPTIONS.read_text())
    results: list[dict[str, Any]] = []
    with tempfile.TemporaryDirectory() as folder:
        for scope, options in EXPORTS.items():
            requirements = Path(folder) / f"{scope}.txt"
            locked_requirements(options, requirements)
            found = [{**a, "severity": severity(a["ids"])} for a in advisories(requirements)]
            results += judge(found, exceptions, scope, datetime.now(UTC).date())
    for row in results:
        state = "BLOCKED " if row["blocks"] else "accepted"
        name = f"{row['package']} {row['version']}"
        print(f"{state} [{row['scope']}] {name} {row['severity']} {row['ids'][0]}: {row['reason']}")
    if args.json:
        args.json.write_text(json.dumps(results, indent=2) + "\n")
    blocked = sum(row["blocks"] for row in results)
    print(f"{len(results)} advisories, {blocked} blocking")
    return 1 if blocked else 0


if __name__ == "__main__":
    raise SystemExit(main())
