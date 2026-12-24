"""Export experiment reports as JSON, Markdown, HTML, CSV, and PDF."""

from __future__ import annotations

import csv
import hashlib
import io
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from jinja2 import Environment

from experimentiq.version import ENGINE_VERSION

# Autoescaping: experiment names and hypotheses are user input.
HTML_TEMPLATE = Environment(autoescape=True).from_string(
    """
<!doctype html>
<html lang="en">
<head><meta charset="utf-8"><title>{{ title }}</title>
<style>
body { font: 15px/1.5 Archivo, Arial, sans-serif; margin: 40px auto; max-width: 900px; padding: 0 20px; color: #15171c; }
h1 { border-bottom: 6px solid #2447d8; padding-bottom: 12px; }
.meta { color: #5b606b; font-size: 0.9rem; }
pre { background: #f1f2f4; padding: 12px; overflow: auto; }
</style></head>
<body>
<h1>{{ title }}</h1>
<p class="meta">Engine {{ engine }} · seed {{ seed }} · config {{ config_hash }} · {{ generated_at }}</p>
<h2>Executive summary</h2>
<p>{{ summary }}</p>
<h2>Decision</h2>
<pre>{{ decision }}</pre>
<h2>Data quality</h2>
<pre>{{ quality }}</pre>
<h2>Statistical results</h2>
<pre>{{ stats }}</pre>
{% if arms %}<h2>Treatment arms (A/B/n)</h2>
<pre>{{ arms }}</pre>{% endif %}
<h2>Business impact</h2>
<pre>{{ impact }}</pre>
<h2>Limitations</h2>
<ul>{% for item in limitations %}<li>{{ item }}</li>{% endfor %}</ul>
</body></html>
"""
)


def _hash_config(payload: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(payload, sort_keys=True, default=str).encode()).hexdigest()


def build_report(
    *,
    experiment: dict[str, Any],
    quality: dict[str, Any],
    analysis: dict[str, Any],
    decision: dict[str, Any],
    impact: dict[str, Any] | None,
    seed: int,
    data_version: str,
) -> dict[str, Any]:
    config_hash = _hash_config(experiment)
    return {
        "title": f"ExperimentIQ report: {experiment.get('name', experiment.get('id', 'experiment'))}",
        "executive_summary": decision.get("explanation", ""),
        "hypothesis": experiment.get("hypothesis"),
        "configuration": experiment,
        "data_quality": quality,
        "methodology": analysis.get("methodology"),
        "treatment_effect": analysis.get("frequentist"),
        "uncertainty": {
            "ci": (analysis.get("frequentist") or {}).get("ci"),
            "bayesian": analysis.get("bayesian"),
        },
        "direction": "higher_is_better"
        if (analysis.get("methodology") or {}).get("higher_is_better", True)
        else "lower_is_better",
        "arms": analysis.get("arms") or [],
        "multiple_testing": analysis.get("multiple_testing"),
        "sequential": analysis.get("sequential"),
        "guardrails": analysis.get("guardrails"),
        "business_impact": impact,
        "decision": decision,
        "limitations": [
            "Results apply to the observed population and time window.",
            "Exploratory segments are not confirmatory findings.",
            "Economic figures are projections, not realized revenue.",
            "Bayesian probabilities are not p-values.",
        ],
        "reproducibility": {
            "engine_version": ENGINE_VERSION,
            "seed": seed,
            "config_hash": config_hash,
            "data_version": data_version,
            "generated_at": datetime.now(UTC).isoformat(),
        },
    }


def export_report(report: dict[str, Any], fmt: str, path: str | Path | None = None) -> str | bytes:
    fmt = fmt.lower()
    if fmt == "json":
        content: str | bytes = json.dumps(report, indent=2, default=str)
    elif fmt == "markdown":
        content = _to_markdown(report)
    elif fmt == "html":
        repro = report["reproducibility"]
        content = HTML_TEMPLATE.render(
            title=report["title"],
            engine=repro["engine_version"],
            seed=repro["seed"],
            config_hash=repro["config_hash"],
            generated_at=repro["generated_at"],
            summary=report["executive_summary"],
            decision=json.dumps(report["decision"], indent=2, default=str),
            quality=json.dumps(report["data_quality"], indent=2, default=str),
            stats=json.dumps(report["treatment_effect"], indent=2, default=str),
            impact=json.dumps(report["business_impact"], indent=2, default=str),
            arms=json.dumps(report["arms"], indent=2, default=str) if report.get("arms") else "",
            limitations=report["limitations"],
        )
    elif fmt == "csv":
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(["field", "value"])
        writer.writerow(["decision", report["decision"].get("label")])
        writer.writerow(["summary", report["executive_summary"]])
        effect = report.get("treatment_effect") or {}
        writer.writerow(["estimate", effect.get("estimate")])
        writer.writerow(["p_value", effect.get("p_value")])
        writer.writerow(["direction", report.get("direction", "higher_is_better")])
        for row in report.get("arms") or []:
            for key in ("estimate", "p_value", "p_value_holm", "decision"):
                writer.writerow([f"arm:{row['arm']}:{key}", row.get(key)])
        content = buf.getvalue()
    elif fmt == "pdf":
        content = _to_pdf(report)
    else:
        raise ValueError(f"Unsupported format: {fmt}")
    if path is not None:
        mode = "wb" if isinstance(content, bytes) else "w"
        with open(path, mode, encoding=None if isinstance(content, bytes) else "utf-8") as handle:
            handle.write(content)
    return content


def _to_markdown(report: dict[str, Any]) -> str:
    repro = report["reproducibility"]
    lines = [
        f"# {report['title']}",
        "",
        f"- Engine: {repro['engine_version']}",
        f"- Seed: {repro['seed']}",
        f"- Config hash: `{repro['config_hash']}`",
        f"- Data version: {repro['data_version']}",
        "",
        "## Executive summary",
        report["executive_summary"],
        "",
        "## Decision",
        f"**{report['decision'].get('label')}** — {report['decision'].get('explanation')}",
        "",
        f"Direction: {report.get('direction', 'higher_is_better').replace('_', ' ')}.",
        "",
        *_arms_markdown(report.get("arms") or []),
        *_looks_markdown(report.get("sequential")),
        "## Limitations",
        *[f"- {item}" for item in report["limitations"]],
    ]
    return "\n".join(lines)


def _arms_markdown(arms: list[dict[str, Any]]) -> list[str]:
    if not arms:
        return []
    lines = [
        "## Treatment arms",
        "",
        "| Arm | Estimate | Simultaneous CI | p | Holm p | Decision |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for row in arms:
        ci = row.get("ci") or {}
        interval = (
            f"[{ci.get('low', float('nan')):.5f}, {ci.get('high', float('nan')):.5f}]"
            if ci
            else "—"
        )
        p_value = "—" if row.get("p_value") is None else f"{row['p_value']:.3g}"
        lines.append(
            f"| {row['arm']} | {row['estimate']:.5f} | {interval} | {p_value} | "
            f"{row['p_value_holm']:.3g} | {row['decision']} |"
        )
    return [*lines, ""]


def _looks_markdown(sequential: dict[str, Any] | None) -> list[str]:
    if not sequential:
        return []
    lines = [
        "## Interim looks",
        "",
        sequential["stopping_reason"],
        "",
        "| Look | Information | z | Boundary | Status |",
        "| --- | --- | --- | --- | --- |",
    ]
    for row in sequential["interim_looks"]:
        z = "n/a" if row["z"] is None else f"{row['z']:.3f}"
        lines.append(
            f"| {row['look']} | {row['information_fraction']:.2f} | {z} | "
            f"±{row['z_boundary']:.3f} | {row['status']} |"
        )
    return [*lines, ""]


def _to_pdf(report: dict[str, Any]) -> bytes:
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    buf = io.BytesIO()
    pdf = canvas.Canvas(buf, pagesize=A4)
    width, height = A4
    y = height - 50
    pdf.setFont("Times-Bold", 16)
    pdf.drawString(40, y, report["title"][:90])
    y -= 24
    pdf.setFont("Times-Roman", 10)
    repro = report["reproducibility"]
    for line in [
        f"Engine {repro['engine_version']} | seed {repro['seed']}",
        f"Config hash: {repro['config_hash']}",
        f"Data version: {repro['data_version']}",
        "",
        "Executive summary:",
        report["executive_summary"][:300],
        "",
        f"Decision: {report['decision'].get('label')}",
        str(report["decision"].get("explanation"))[:300],
        *[
            f"Arm {row['arm']}: estimate {row['estimate']:.5f}, Holm p {row['p_value_holm']:.3g}, {row['decision']}"
            for row in report.get("arms") or []
        ],
    ]:
        pdf.drawString(40, y, line[:110])
        y -= 16
    pdf.showPage()
    pdf.save()
    return buf.getvalue()
