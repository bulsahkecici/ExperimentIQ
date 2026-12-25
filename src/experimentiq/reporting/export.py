"""Export experiment reports as JSON, Markdown, HTML, CSV, and PDF."""

from __future__ import annotations

import csv
import hashlib
import io
import json
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

from jinja2 import Environment

from experimentiq.version import ENGINE_VERSION

# Autoescaping: experiment names and hypotheses are user input.
HTML_TEMPLATE = Environment(autoescape=True, trim_blocks=True, lstrip_blocks=True).from_string(
    """<!doctype html>
<html lang="en">
<head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{{ report.title }}</title>
<style>
body { font: 15px/1.5 Archivo, Arial, sans-serif; margin: 40px auto; max-width: 900px; padding: 0 20px; color: #15171c; }
h1 { border-bottom: 6px solid #2447d8; padding-bottom: 12px; overflow-wrap: anywhere; }
h2 { margin-top: 32px; }
.meta { color: #5b606b; font-size: 0.9rem; overflow-wrap: anywhere; }
.decision { font-size: 1.6rem; font-weight: 700; margin: 0; }
.table { overflow-x: auto; }
table { border-collapse: collapse; width: 100%; text-align: left; }
th { border-bottom: 2px solid #15171c; padding: 6px 16px 6px 0; }
td { border-bottom: 1px solid #d6d9df; padding: 6px 16px 6px 0; vertical-align: top; }
pre { background: #f1f2f4; padding: 12px; overflow: auto; }
</style></head>
<body>
<h1>{{ report.title }}</h1>
<p class="meta">{% for line in meta %}{{ line }}{% if not loop.last %} · {% endif %}{% endfor %}</p>
<h2>Decision</h2>
<p class="decision">{{ report.decision.label }}</p>
<p>{{ report.executive_summary }}</p>
{% for section in sections %}
<h2>{{ section.title }}</h2>
{% if section.text %}<p>{{ section.text }}</p>{% endif %}
{% if section.rows %}
<div class="table"><table>
<thead><tr>{% for cell in section.head %}<th>{{ cell }}</th>{% endfor %}</tr></thead>
<tbody>
{% for row in section.rows %}
<tr>{% for cell in row %}<td>{{ cell }}</td>{% endfor %}</tr>
{% endfor %}
</tbody></table></div>
{% endif %}
{% endfor %}
<h2>Limitations</h2>
<ul>{% for item in report.limitations %}<li>{{ item }}</li>{% endfor %}</ul>
<details><summary>All results as JSON</summary><pre>{{ data }}</pre></details>
</body></html>
"""
)


@dataclass(frozen=True, slots=True)
class Section:
    """One part of a report; Markdown, HTML and PDF all render the same sections."""

    title: str
    text: str = ""
    head: tuple[str, ...] = ()
    rows: Sequence[tuple[str, ...]] = ()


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
        content = HTML_TEMPLATE.render(
            report=report,
            meta=_meta(report),
            sections=_sections(report),
            data=json.dumps(report, indent=2, default=str),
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


def _meta(report: dict[str, Any]) -> list[str]:
    repro = report["reproducibility"]
    return [
        f"Engine: {repro['engine_version']}",
        f"Seed: {repro['seed']}",
        f"Config hash: {repro['config_hash']}",
        f"Data version: {repro['data_version']}",
        f"Generated: {repro['generated_at']}",
    ]


def _number(value: Any, spec: str) -> str:
    return "—" if value is None else format(value, spec)


def _p_value(value: float | None) -> str:
    return "< 0.0001" if value is not None and value < 1e-4 else _number(value, ".4f")


def _interval(ci: dict[str, Any] | None, spec: str) -> str:
    ci = ci or {}
    if ci.get("low") is None or ci.get("high") is None:
        return "—"
    return f"{format(ci['low'], spec)} to {format(ci['high'], spec)}"


def _sections(report: dict[str, Any]) -> list[Section]:
    sections = [
        _effect_section(report),
        _arms_section(report.get("arms") or []),
        _looks_section(report.get("sequential")),
        _guardrails_section(report.get("guardrails") or []),
        _quality_section(report.get("data_quality") or {}),
        _impact_section(report.get("business_impact")),
    ]
    return [section for section in sections if section is not None]


def _effect_section(report: dict[str, Any]) -> Section:
    effect = report.get("treatment_effect") or {}
    method = report.get("methodology") or {}
    direction = report.get("direction", "higher_is_better").replace("_", " ")
    if effect.get("estimate") is None:
        return Section("Effect on the primary metric", "No effect was estimated for these data.")
    level = (effect.get("ci") or {}).get("level")
    rows = [
        ("Primary metric", f"{method.get('primary_metric') or '—'} ({direction})"),
        ("Treatment − control", _number(effect["estimate"], "+.5f")),
        (
            "Confidence interval" if level is None else f"{level * 100:.4g}% confidence interval",
            _interval(effect.get("ci"), "+.5f"),
        ),
        ("p-value", _p_value(effect.get("p_value"))),
        ("Units in control", _number(effect.get("n_control"), ",")),
        ("Units in treatment", _number(effect.get("n_treatment"), ",")),
        ("Method", str(effect.get("method") or "—")),
    ]
    arm = method.get("detailed_arm")
    text = f"Arm {arm} against control." if arm and report.get("arms") else ""
    return Section("Effect on the primary metric", text, ("Measure", "Value"), rows)


def _arms_section(arms: list[dict[str, Any]]) -> Section | None:
    if not arms:
        return None
    rows = [
        (
            str(row["arm"]),
            _number(row["estimate"], "+.5f"),
            _interval(row.get("ci"), "+.5f"),
            _p_value(row.get("p_value")),
            _p_value(row.get("p_value_holm")),
            str(row["decision"]),
        )
        for row in arms
    ]
    head = ("Arm", "Estimate", "Simultaneous CI", "p", "Holm p", "Decision")
    return Section("Treatment arms (A/B/n)", "", head, rows)


def _looks_section(sequential: dict[str, Any] | None) -> Section | None:
    if not sequential:
        return None
    rows = [
        (
            str(row["look"]),
            f"{row['information_fraction']:.2f}",
            _number(row["z"], ".3f"),
            f"±{row['z_boundary']:.3f}",
            row["status"].replace("_", " "),
        )
        for row in sequential["interim_looks"]
    ]
    head = ("Look", "Information", "z", "Boundary", "Status")
    return Section("Interim looks", sequential["stopping_reason"], head, rows)


def _guardrail_result(row: dict[str, Any]) -> str:
    if row.get("error"):
        return f"not evaluated: {row['error']}"
    if row.get("harm"):
        return "harm"
    return "non-inferior" if row.get("non_inferior") else "not shown non-inferior"


def _guardrails_section(guardrails: list[dict[str, Any]]) -> Section:
    if not guardrails:
        return Section("Guardrails", "No guardrails were planned.")
    rows = [
        (
            str(row["metric"]),
            _number(row.get("margin"), "g"),
            _number(row.get("estimate"), "+.5f"),
            _interval(row.get("ci"), "+.5f"),
            _guardrail_result(row),
        )
        for row in guardrails
    ]
    head = ("Metric", "Margin", "Estimate", "Interval", "Result")
    return Section("Guardrails", "", head, rows)


def _quality_section(quality: dict[str, Any]) -> Section:
    rows = [
        (
            finding["check"].replace("_", " "),
            "blocks the decision"
            if finding["blocks_decision"]
            else {"info": "ok"}.get(finding["severity"], finding["severity"]),
            finding["message"],
        )
        for finding in quality.get("findings") or []
    ]
    text = ""
    if quality.get("n_users") is not None and quality.get("n_rows") is not None:
        text = f"{quality['n_users']:,} users in {quality['n_rows']:,} rows."
    return Section("Data quality", text, ("Check", "Result", "Detail"), rows)


def _impact_section(impact: dict[str, Any] | None) -> Section:
    if not impact:
        return Section(
            "Business impact", "No projection: no traffic was given for this experiment."
        )
    labels = (("Worst (CI low)", "worst"), ("Base", "base"), ("Best (CI high)", "best"))
    rows = [
        (
            label,
            _number(impact[key]["incremental_units"], ",.0f"),
            _number(impact[key]["incremental_revenue"], ",.0f"),
        )
        for label, key in labels
    ]
    unit = str(impact["unit"]).replace("_", " ")
    head = ("Scenario", f"Incremental {unit}", "Incremental revenue")
    text = f"Projection over {impact['horizon_months']} months. {impact['uncertainty_note']}"
    return Section("Business impact", text, head, rows)


def _markdown_row(cells: Iterable[str]) -> str:
    return "| " + " | ".join(c.replace("|", "\\|").replace("\n", " ") for c in cells) + " |"


def _to_markdown(report: dict[str, Any]) -> str:
    lines = [
        f"# {report['title']}",
        "",
        *[f"- {line}" for line in _meta(report)],
        "",
        "## Decision",
        "",
        f"**{report['decision'].get('label')}**",
        "",
        report["executive_summary"],
        "",
    ]
    for section in _sections(report):
        lines += [f"## {section.title}", ""]
        if section.text:
            lines += [section.text, ""]
        if section.rows:
            lines += [_markdown_row(section.head), _markdown_row(["---"] * len(section.head))]
            lines += [*(_markdown_row(row) for row in section.rows), ""]
    lines += ["## Limitations", "", *[f"- {item}" for item in report["limitations"]], ""]
    return "\n".join(lines)


def _to_pdf(report: dict[str, Any]) -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.pdfbase.pdfmetrics import registerFont
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.platypus import Flowable, Paragraph, SimpleDocTemplate, Table

    # The built-in PDF fonts lack letters such as "ş" and "ğ"; Vera comes with ReportLab.
    registerFont(TTFont("Vera", "Vera.ttf"))
    registerFont(TTFont("VeraBd", "VeraBd.ttf"))
    body = ParagraphStyle("body", fontName="Vera", fontSize=9, leading=13, splitLongWords=1)
    small = ParagraphStyle(
        "small", body, fontSize=7, leading=10, textColor=colors.HexColor("#5b606b")
    )
    strong = ParagraphStyle("strong", body, fontName="VeraBd")
    heading = ParagraphStyle(
        "heading", strong, fontSize=11, leading=15, spaceBefore=12, spaceAfter=4, keepWithNext=1
    )
    title = ParagraphStyle("title", strong, fontSize=15, leading=20, spaceAfter=6)

    def text(value: str, style: ParagraphStyle = body) -> Paragraph:
        return Paragraph(escape(value), style)

    buf = io.BytesIO()
    document = SimpleDocTemplate(
        buf, pagesize=A4, leftMargin=40, rightMargin=40, topMargin=40, bottomMargin=40
    )
    document.title = report["title"]
    story: list[Flowable] = [
        text(report["title"], title),
        *[text(line, small) for line in _meta(report)],
        text("Decision", heading),
        text(str(report["decision"].get("label")), title),
        text(report["executive_summary"]),
    ]
    for section in _sections(report):
        story.append(text(section.title, heading))
        if section.text:
            story.append(text(section.text))
        if section.rows:
            cells = [[text(cell, strong) for cell in section.head]]
            cells += [[text(cell) for cell in row] for row in section.rows]
            style = [
                ("LINEBELOW", (0, 0), (-1, 0), 1, colors.black),
                ("LINEBELOW", (0, 1), (-1, -1), 0.3, colors.lightgrey),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
            ]
            # The page frame adds 6 points of padding on each side of the text.
            width = (document.width - 12) / len(section.head)
            story.append(
                Table(cells, colWidths=[width] * len(section.head), repeatRows=1, style=style)
            )
    story.append(text("Limitations", heading))
    story += [text(f"• {item}") for item in report["limitations"]]
    document.build(story)
    return buf.getvalue()
