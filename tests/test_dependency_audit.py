"""BUG-011: the dependency audit blocks by severity, and its exceptions stay true."""

import json
import subprocess
import sys
from datetime import date
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from audit_dependencies import EXCEPTIONS, judge  # noqa: E402

TODAY = date(2027, 1, 1)
EXCEPTION = {
    "package": "pkg",
    "id": "CVE-1",
    "scopes": ["shipped", "optional"],
    "expires": "2027-02-01",
    "reason": "not reachable",
}


def _blocks(severity="MODERATE", scope="shipped", today=TODAY, exceptions=(EXCEPTION,), **extra):
    advisory = {"package": "pkg", "version": "1", "ids": ["CVE-1", "GHSA-1"], "fixed_in": []}
    found = [{**advisory, "severity": severity, **extra}]
    return judge(found, list(exceptions), scope, today)[0]["blocks"]


@pytest.mark.parametrize("severity", ["HIGH", "CRITICAL", "UNKNOWN"])
def test_severe_or_unrated_advisories_block_the_shipped_image(severity):
    assert _blocks(severity)
    assert not _blocks(severity, scope="optional")


def test_exceptions_are_specific_and_expire():
    assert not _blocks()
    assert _blocks(exceptions=())
    assert _blocks(today=date(2027, 2, 2))
    assert _blocks(package="other")
    assert _blocks(ids=["CVE-2"])
    assert _blocks(scope="optional", exceptions=[{**EXCEPTION, "scopes": ["shipped"]}])


def test_an_available_fix_ends_the_exception():
    assert _blocks(fixed_in=["2.0"])


def test_recorded_exceptions_are_complete():
    for entry in json.loads(EXCEPTIONS.read_text()):
        assert set(entry) == {"package", "id", "scopes", "expires", "reason"}
        assert date.fromisoformat(entry["expires"])
        assert set(entry["scopes"]) <= {"shipped", "optional"}


def test_the_application_never_loads_pillow_imagemath():
    """The reason given for the Pillow exception, checked with a real PDF report."""
    code = (
        "import sys, app.main\n"
        "from experimentiq.reporting.export import build_report, export_report\n"
        "report = build_report(experiment={'name': 'x'}, quality={'passed': True},\n"
        "    analysis={'frequentist': {}, 'methodology': {}}, impact=None, seed=1,\n"
        "    decision={'label': 'INCONCLUSIVE', 'explanation': 'x'}, data_version='v')\n"
        "assert export_report(report, 'pdf').startswith(b'%PDF')\n"
        "assert 'PIL.ImageMath' not in sys.modules\n"
    )
    import os

    paths = [str(ROOT / "src"), str(ROOT / "backend")]
    environment = {**os.environ, "PYTHONPATH": os.pathsep.join(paths)}
    environment["EXPERIMENTIQ_AUTO_CREATE_SCHEMA"] = "false"
    run = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, env=environment
    )
    assert run.returncode == 0, run.stderr


def test_docker_and_ci_use_the_lock_file():
    dockerfile = (ROOT / "Dockerfile").read_text()
    assert "uv sync --frozen" in dockerfile and "pip install" not in dockerfile
    workflow = (ROOT / ".github" / "workflows" / "ci.yml").read_text()
    assert "audit_dependencies.py" in workflow
    assert "continue-on-error" not in workflow
