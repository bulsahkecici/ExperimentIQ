"""Downloaded reports: readable, complete, and the same content in every format."""

import re

import pytest

from experimentiq.pipeline import analyze_experiment
from experimentiq.reporting.export import export_report
from experimentiq.simulation.generator import generate_experiment

NAME = "Ödeme sayfası: ş ğ ı İ"
CONFIG = {
    "name": NAME,
    "primary_metric": "converted",
    "planned_sample_size": 4000,
    "minimum_practical_effect": 0.005,
    "preregistered": True,
    "guardrails": [{"metric": "session_count", "margin": 0.2}, {"metric": "latency", "margin": 1}],
}


def _report(**changes) -> dict:
    frame = generate_experiment(n_users=4000, seed=5, scenario="positive", absolute_effect=0.05)
    return analyze_experiment(frame, experiment={**CONFIG, **changes})["report"]


@pytest.fixture(scope="module")
def report() -> dict:
    return _report(monthly_users=1000, revenue_per_conversion=10)


def _readable(html: str) -> str:
    """The page without the collapsed raw data."""
    return html.split("<details>")[0]


@pytest.mark.parametrize("fmt", ["markdown", "html"])
def test_text_reports_show_effect_guardrails_quality_and_impact(report, fmt):
    text = _readable(export_report(report, fmt))
    effect = report["treatment_effect"]
    for expected in (
        NAME,
        report["decision"]["label"],
        f"{effect['estimate']:+.5f}",
        f"{effect['n_control']:,}",
        "95% confidence interval",
        "session_count",
        "non-inferior",
        "sample ratio mismatch",
        "Projection over 12 months",
    ):
        assert expected in text, expected


@pytest.mark.parametrize("fmt", ["markdown", "html"])
def test_guardrail_without_data_is_not_evaluated(report, fmt):
    text = _readable(export_report(report, fmt))
    assert re.search(r"not evaluated: column .{1,6}latency", text)


def test_html_tables_replace_the_raw_dump(report):
    html = export_report(report, "html")
    assert "<table>" in _readable(html)
    assert "&#34;reason_codes&#34;" not in _readable(html)
    assert "null" not in _readable(_html_without_projection())


def _html_without_projection() -> str:
    html = export_report(_report(), "html")
    assert "No projection" in html
    return html


def test_markdown_cells_cannot_break_the_table():
    odd = _report(guardrails=[{"metric": "a|b", "margin": 1}])
    [line] = [x for x in export_report(odd, "markdown").splitlines() if x.startswith("| a")]
    assert len(re.findall(r"(?<!\\)\|", line)) == 6


def _pdf(report: dict, monkeypatch: pytest.MonkeyPatch) -> tuple[bytes, list[str]]:
    """The PDF and the texts it was built from (the file itself is compressed)."""
    from reportlab import platypus

    texts: list[str] = []

    class Recorded(platypus.Paragraph):
        def __init__(self, text, *args, **kwargs):
            texts.append(text)
            super().__init__(text, *args, **kwargs)

    monkeypatch.setattr(platypus, "Paragraph", Recorded)
    return export_report(report, "pdf"), texts


def test_pdf_keeps_long_texts_and_wraps_them(report, monkeypatch):
    """Regression: every line was cut after 110 characters."""
    summary = "word " * 400 + "end."
    pdf, texts = _pdf({**report, "executive_summary": summary}, monkeypatch)
    assert pdf.startswith(b"%PDF")
    assert summary in texts
    assert f"{report['treatment_effect']['estimate']:+.5f}" in texts


def test_pdf_font_has_the_letters_of_the_name(report, monkeypatch):
    from reportlab.pdfbase.pdfmetrics import getFont

    _pdf(report, monkeypatch)
    glyphs = getFont("Vera").face.charToGlyph
    assert all(ord(letter) in glyphs for letter in NAME + "−±•—")


def test_pdf_escapes_markup_in_the_name(monkeypatch):
    pdf, texts = _pdf(_report(name="<b>5 < 6 & more"), monkeypatch)
    assert pdf.startswith(b"%PDF")
    assert "ExperimentIQ report: &lt;b&gt;5 &lt; 6 &amp; more" in texts


@pytest.mark.parametrize("fmt", ["markdown", "html", "pdf", "csv", "json"])
def test_blocked_experiment_still_has_a_report(fmt):
    frame = generate_experiment(n_users=4000, seed=5).iloc[:0]
    blocked = analyze_experiment(frame, experiment=CONFIG)["report"]
    assert blocked["decision"]["label"] == "INVALID_EXPERIMENT"
    assert export_report(blocked, fmt)
