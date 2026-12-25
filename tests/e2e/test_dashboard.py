"""Browser end-to-end tests: the React dashboard against the real FastAPI backend.

The tests start the API (temporary SQLite database and upload folder) and the
Vite dev server on free ports, then drive Chromium with Playwright.

They are opt-in because they need Node dependencies and a browser:

    uv sync --extra dev --extra e2e
    .venv/bin/playwright install chromium
    EXPERIMENTIQ_E2E=1 .venv/bin/python -m pytest tests/e2e

``PLAYWRIGHT_CHROMIUM_EXECUTABLE`` may point at an existing Chromium build.
"""

from __future__ import annotations

import os
import re
import socket
import subprocess
import sys
import time
import urllib.request
from collections.abc import Iterator
from pathlib import Path

import pytest

if os.environ.get("EXPERIMENTIQ_E2E") != "1":
    pytest.skip("set EXPERIMENTIQ_E2E=1 to run browser end-to-end tests", allow_module_level=True)

sync_api = pytest.importorskip("playwright.sync_api")

pytestmark = pytest.mark.e2e

ROOT = Path(__file__).resolve().parents[2]
DEMO_CSV = ROOT / "data" / "synthetic" / "demo_experiment.csv"

PAGES = {
    "/": "Experiment status",
    "/designer": "Experiment Designer",
    "/upload": "Data Upload",
    "/quality": "Data Quality",
    "/frequentist": "Frequentist Analysis",
    "/bayesian": "Bayesian Analysis",
    "/cuped": "Variance Reduction",
    "/sequential": "Sequential Monitoring",
    "/segments": "Segment Analysis",
    "/impact": "Business Impact",
    "/decision": "Decision Report",
    "/history": "Experiment History",
    "/methodology": "Methodology",
    "/benchmarks": "Benchmark Results",
    "/settings": "Settings",
}


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _wait_for(url: str, timeout: float = 60.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=2) as response:  # noqa: S310 - local URL
                if response.status == 200:
                    return
        except OSError:
            time.sleep(0.3)
    raise RuntimeError(f"{url} did not become ready within {timeout} s")


@pytest.fixture(scope="module")
def app_url(tmp_path_factory: pytest.TempPathFactory) -> Iterator[str]:
    work = tmp_path_factory.mktemp("e2e")
    api_port, ui_port = _free_port(), _free_port()
    env = {
        **os.environ,
        "EXPERIMENTIQ_DATABASE_URL": f"sqlite:///{work / 'e2e.db'}",
        "EXPERIMENTIQ_UPLOAD_DIR": str(work / "uploads"),
        "EXPERIMENTIQ_DATA_DIR": str(work / "data"),
        "VITE_API_PROXY": f"http://127.0.0.1:{api_port}",
    }
    api = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "app.main:app",
            "--app-dir",
            "backend",
            "--port",
            str(api_port),
        ],
        cwd=ROOT,
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    ui = subprocess.Popen(
        # Vite allows one dev server per project; the tests may run next to `make dev`.
        [
            "npx",
            "vite",
            "--host",
            "127.0.0.1",
            "--port",
            str(ui_port),
            "--strictPort",
            "--bypass-lock",
        ],
        cwd=ROOT / "frontend",
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        _wait_for(f"http://127.0.0.1:{api_port}/api/v1/health")
        _wait_for(f"http://127.0.0.1:{ui_port}/api/v1/health")
        yield f"http://127.0.0.1:{ui_port}"
    finally:
        for proc in (ui, api):
            proc.terminate()
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()


@pytest.fixture(scope="module")
def browser() -> Iterator[object]:
    executable = os.environ.get("PLAYWRIGHT_CHROMIUM_EXECUTABLE") or None
    with sync_api.sync_playwright() as playwright:
        instance = playwright.chromium.launch(executable_path=executable)
        yield instance
        instance.close()


@pytest.fixture()
def page(browser: object) -> Iterator[object]:
    context = browser.new_context(viewport={"width": 1440, "height": 1000})  # type: ignore[attr-defined]
    tab = context.new_page()
    errors: list[str] = []
    tab.on("pageerror", lambda exc: errors.append(f"pageerror: {exc}"))
    tab.on(
        "console",
        lambda msg: errors.append(f"console: {msg.text}") if msg.type == "error" else None,
    )
    tab.errors = errors
    yield tab
    context.close()


def _heading(page: object, text: str) -> None:
    sync_api.expect(page.get_by_role("heading", name=text, exact=True)).to_be_visible(timeout=15000)  # type: ignore[attr-defined]


def test_demo_flow_reaches_ship_decision(app_url: str, page: object) -> None:
    page.goto(app_url + "/")  # type: ignore[attr-defined]
    page.get_by_role("button", name="Load demo experiment").click()  # type: ignore[attr-defined]
    decision = page.get_by_role("region", name="Decision")  # type: ignore[attr-defined]
    sync_api.expect(decision).to_contain_text("SHIP", timeout=60000)
    sync_api.expect(page.locator("body")).to_contain_text("< 0.0001")  # type: ignore[attr-defined]
    assert page.errors == []  # type: ignore[attr-defined]


def test_every_page_renders_without_errors(app_url: str, page: object) -> None:
    for path, title in PAGES.items():
        page.goto(app_url + path)  # type: ignore[attr-defined]
        _heading(page, title)
        page.wait_for_load_state("networkidle")  # type: ignore[attr-defined]
    assert page.errors == []  # type: ignore[attr-defined]


def test_result_pages_show_api_results_after_demo(app_url: str, page: object) -> None:
    page.goto(app_url + "/frequentist")  # type: ignore[attr-defined]
    sync_api.expect(page.locator("body")).to_contain_text("two_proportion_ztest")  # type: ignore[attr-defined]
    page.goto(app_url + "/bayesian")  # type: ignore[attr-defined]
    sync_api.expect(page.locator("body")).to_contain_text("beta_binomial")  # type: ignore[attr-defined]
    page.goto(app_url + "/decision")  # type: ignore[attr-defined]
    sync_api.expect(page.locator("body")).to_contain_text("session_count")  # type: ignore[attr-defined]
    page.goto(app_url + "/benchmarks")  # type: ignore[attr-defined]
    sync_api.expect(page.locator("table")).to_contain_text("A/A Type I error")  # type: ignore[attr-defined]
    page.goto(app_url + "/settings")  # type: ignore[attr-defined]
    sync_api.expect(page.locator("body")).to_contain_text(re.compile(r"API health\s*ok"))  # type: ignore[attr-defined]
    assert page.errors == []  # type: ignore[attr-defined]


def test_report_downloads(app_url: str, page: object) -> None:
    experiments = page.request.get(app_url + "/api/v1/experiments").json()  # type: ignore[attr-defined]
    with_run = next(e for e in experiments if e["latest_run_id"])
    expected = {"json": "json", "markdown": "markdown", "html": "html", "csv": "csv", "pdf": "pdf"}
    for fmt, content_type in expected.items():
        response = page.request.get(
            f"{app_url}/api/v1/experiments/{with_run['id']}/report?fmt={fmt}"
        )  # type: ignore[attr-defined]
        assert response.status == 200, fmt
        assert content_type in response.headers["content-type"], (
            fmt,
            response.headers["content-type"],
        )
        assert len(response.body()) > 100


def test_design_upload_validate_analyze_flow(app_url: str, page: object) -> None:
    page.goto(app_url + "/designer")  # type: ignore[attr-defined]
    name = f"E2E checkout {int(time.time())}"
    page.get_by_label("Name").fill(name)  # type: ignore[attr-defined]
    page.get_by_label("Guardrail metric column (optional)").fill("session_count")  # type: ignore[attr-defined]
    page.get_by_role("button", name=re.compile("pre-register")).click()  # type: ignore[attr-defined]
    sync_api.expect(page.locator("body")).to_contain_text("Total sample size", timeout=15000)  # type: ignore[attr-defined]

    experiments = page.request.get(app_url + "/api/v1/experiments").json()  # type: ignore[attr-defined]
    experiment_id = str(next(e["id"] for e in experiments if e["name"] == name))

    page.goto(app_url + "/upload")  # type: ignore[attr-defined]
    page.locator("select").first.select_option(value=experiment_id)  # type: ignore[attr-defined]
    page.locator("input[type=file]").set_input_files(str(DEMO_CSV))  # type: ignore[attr-defined]
    page.get_by_role("button", name="Upload CSV or Parquet").click()  # type: ignore[attr-defined]
    sync_api.expect(page.locator("body")).to_contain_text("Uploaded 4000 rows", timeout=15000)  # type: ignore[attr-defined]

    page.goto(app_url + "/quality")  # type: ignore[attr-defined]
    page.locator("select").first.select_option(value=experiment_id)  # type: ignore[attr-defined]
    page.get_by_role("button", name="Run checks").click()  # type: ignore[attr-defined]
    sync_api.expect(page.locator("body")).to_contain_text("sample_ratio_mismatch", timeout=15000)  # type: ignore[attr-defined]

    page.get_by_role("button", name="Run analysis").click()  # type: ignore[attr-defined]
    sync_api.expect(page.locator("body")).to_contain_text("Decision:", timeout=60000)  # type: ignore[attr-defined]
    # The demo CSV has 4,000 users; the plan requires more, so SHIP is impossible.
    sync_api.expect(page.locator("body")).to_contain_text("CONTINUE_EXPERIMENT")  # type: ignore[attr-defined]
    assert page.errors == []  # type: ignore[attr-defined]


def test_sequential_monitoring_evaluates_looks(app_url: str, page: object) -> None:
    page.goto(app_url + "/sequential")  # type: ignore[attr-defined]
    page.get_by_role("button", name="Evaluate looks").click()  # type: ignore[attr-defined]
    sync_api.expect(page.locator("body")).to_contain_text("CONTINUE", timeout=15000)  # type: ignore[attr-defined]
    sync_api.expect(page.locator(".js-plotly-plot")).to_be_visible()  # type: ignore[attr-defined]
    assert page.errors == []  # type: ignore[attr-defined]


def test_interim_look_stops_a_sequential_experiment(
    app_url: str, page: object, tmp_path: Path
) -> None:
    from experimentiq.simulation.generator import generate_experiment

    page.goto(app_url + "/designer")  # type: ignore[attr-defined]
    name = f"E2E sequential {int(time.time())}"
    page.get_by_label("Name").fill(name)  # type: ignore[attr-defined]
    page.get_by_label(re.compile("^Stopping rule")).select_option("obrien_fleming")  # type: ignore[attr-defined]
    page.get_by_role("button", name=re.compile("pre-register")).click()  # type: ignore[attr-defined]
    sync_api.expect(page.locator("body")).to_contain_text("Total sample size", timeout=15000)  # type: ignore[attr-defined]
    experiments = page.request.get(app_url + "/api/v1/experiments").json()  # type: ignore[attr-defined]
    experiment = next(e for e in experiments if e["name"] == name)

    data = tmp_path / "look.csv"
    n_users = int(experiment["planned_sample_size"] * 0.6)
    generate_experiment(n_users=n_users, absolute_effect=0.06, scenario="positive", seed=11).to_csv(
        data, index=False
    )
    page.goto(app_url + "/upload")  # type: ignore[attr-defined]
    page.locator("select").first.select_option(value=str(experiment["id"]))  # type: ignore[attr-defined]
    page.locator("input[type=file]").set_input_files(str(data))  # type: ignore[attr-defined]
    page.get_by_role("button", name="Upload CSV or Parquet").click()  # type: ignore[attr-defined]
    sync_api.expect(page.locator("body")).to_contain_text(f"Uploaded {n_users} rows", timeout=15000)  # type: ignore[attr-defined]

    page.goto(app_url + "/quality")  # type: ignore[attr-defined]
    page.locator("select").first.select_option(value=str(experiment["id"]))  # type: ignore[attr-defined]
    page.get_by_role("button", name="Run checks").click()  # type: ignore[attr-defined]
    page.get_by_role("button", name="Run analysis").click()  # type: ignore[attr-defined]
    sync_api.expect(page.locator("body")).to_contain_text("Decision: SHIP", timeout=60000)  # type: ignore[attr-defined]
    page.goto(app_url + "/decision")  # type: ignore[attr-defined]
    sync_api.expect(page.locator("body")).to_contain_text(
        "Efficacy boundary crossed at look 1", timeout=15000
    )  # type: ignore[attr-defined]
    assert page.errors == []  # type: ignore[attr-defined]


def test_lower_is_better_abn_flow_recommends_the_winning_arm(
    app_url: str, page: object, tmp_path: Path
) -> None:
    """Design a churn-style A/B/n test in the UI, upload data, and get a per-arm decision."""
    import numpy as np

    from experimentiq.simulation.generator import generate_experiment

    page.goto(app_url + "/designer")  # type: ignore[attr-defined]
    name = f"E2E churn abn {int(time.time())}"
    page.get_by_label("Name").fill(name)  # type: ignore[attr-defined]
    page.get_by_label("Primary metric column").fill("churned")  # type: ignore[attr-defined]
    page.get_by_label("Better direction of the primary metric").select_option("lower")  # type: ignore[attr-defined]
    page.get_by_label(re.compile("^Control arm label")).fill("0")  # type: ignore[attr-defined]
    page.get_by_label(re.compile("^Treatment arm labels")).fill("a, b")  # type: ignore[attr-defined]
    page.get_by_role("button", name=re.compile("pre-register")).click()  # type: ignore[attr-defined]
    sync_api.expect(page.locator("body")).to_contain_text(
        "2 arms, alpha per comparison 0.025", timeout=15000
    )  # type: ignore[attr-defined]
    sync_api.expect(page.locator(".js-plotly-plot")).to_be_visible(
        timeout=15000
    )  # power curve, lower-is-better

    experiments = page.request.get(app_url + "/api/v1/experiments").json()  # type: ignore[attr-defined]
    experiment = next(e for e in experiments if e["name"] == name)
    n_users = int(experiment["planned_sample_size"])
    frame = generate_experiment(n_users=n_users, seed=77, scenario="aa", n_variants=3)
    frame["variant"] = frame["variant"].map({"control": "0", "treatment": "a", "treatment2": "b"})
    rng = np.random.default_rng(77)
    rates = frame["variant"].map({"0": 0.10, "a": 0.10, "b": 0.05}).to_numpy()
    frame["churned"] = rng.binomial(1, rates)
    data = tmp_path / "churn_abn.csv"
    frame.to_csv(data, index=False)

    page.goto(app_url + "/upload")  # type: ignore[attr-defined]
    page.locator("select").first.select_option(value=str(experiment["id"]))  # type: ignore[attr-defined]
    page.locator("input[type=file]").set_input_files(str(data))  # type: ignore[attr-defined]
    page.get_by_role("button", name="Upload CSV or Parquet").click()  # type: ignore[attr-defined]
    sync_api.expect(page.locator("body")).to_contain_text(f"Uploaded {n_users} rows", timeout=15000)  # type: ignore[attr-defined]

    page.goto(app_url + "/quality")  # type: ignore[attr-defined]
    page.locator("select").first.select_option(value=str(experiment["id"]))  # type: ignore[attr-defined]
    page.get_by_role("button", name="Run checks").click()  # type: ignore[attr-defined]
    page.get_by_role("button", name="Run analysis").click()  # type: ignore[attr-defined]
    sync_api.expect(page.locator("body")).to_contain_text("Decision: SHIP", timeout=60000)  # type: ignore[attr-defined]

    page.goto(app_url + "/frequentist")  # type: ignore[attr-defined]
    sync_api.expect(page.locator("body")).to_contain_text(
        "A/B/n: every arm vs. control", timeout=15000
    )  # type: ignore[attr-defined]
    sync_api.expect(page.locator("body")).to_contain_text("Lower values are better")  # type: ignore[attr-defined]
    page.goto(app_url + "/decision")  # type: ignore[attr-defined]
    sync_api.expect(page.locator("body")).to_contain_text("Recommended arm: b", timeout=15000)  # type: ignore[attr-defined]
    assert page.errors == []  # type: ignore[attr-defined]


def test_earlier_results_open_from_the_history(app_url: str, page: object) -> None:
    """The demo is no longer the latest analysis here; its results must stay reachable."""
    page.goto(app_url + "/history")  # type: ignore[attr-defined]
    page.get_by_role("link", name="Demo checkout conversion").last.click()  # type: ignore[attr-defined]
    body = page.locator("body")  # type: ignore[attr-defined]
    sync_api.expect(body).to_contain_text("Experiment #1", timeout=15000)
    sync_api.expect(body).not_to_contain_text("Latest analysis")
    page.get_by_role("link", name="Segments").click()  # type: ignore[attr-defined]
    sync_api.expect(body).to_contain_text("Experiment #1", timeout=15000)
    sync_api.expect(page.locator("table").first).to_contain_text("Holm p")  # type: ignore[attr-defined]
    assert page.errors == []  # type: ignore[attr-defined]


def test_double_click_registers_one_experiment_with_free_numbers(
    app_url: str, page: object
) -> None:
    page.goto(app_url + "/designer")  # type: ignore[attr-defined]
    name = f"E2E double {int(time.time())}"
    page.get_by_label("Name").fill(name)  # type: ignore[attr-defined]
    page.get_by_label("Significance level (alpha)").fill("0.001")  # type: ignore[attr-defined]
    page.get_by_label("Daily eligible users").fill("1234")  # type: ignore[attr-defined]
    page.get_by_role("button", name=re.compile("pre-register")).dblclick()  # type: ignore[attr-defined]
    sync_api.expect(page.locator("body")).to_contain_text("Total sample size", timeout=15000)  # type: ignore[attr-defined]
    page.wait_for_load_state("networkidle")  # type: ignore[attr-defined]
    experiments = page.request.get(app_url + "/api/v1/experiments").json()  # type: ignore[attr-defined]
    assert [e["name"] for e in experiments].count(name) == 1
    assert page.errors == []  # type: ignore[attr-defined]


def test_invalid_experiment_is_marked_and_its_label_wraps_between_words(
    app_url: str, page: object, tmp_path: Path
) -> None:
    from experimentiq.simulation.generator import generate_experiment

    api = app_url + "/api/v1/experiments"
    plan = {"name": "E2E srm", "planned_sample_size": 3000, "minimum_practical_effect": 0.005}
    base = f"{api}/{page.request.post(api, data=plan).json()['id']}"  # type: ignore[attr-defined]
    data = tmp_path / "srm.csv"
    generate_experiment(n_users=3000, seed=3, scenario="srm").to_csv(data, index=False)
    upload = {"file": {"name": "srm.csv", "mimeType": "text/csv", "buffer": data.read_bytes()}}
    assert page.request.post(f"{base}/upload", multipart=upload).ok  # type: ignore[attr-defined]
    assert page.request.post(f"{base}/analyze").ok  # type: ignore[attr-defined]

    page.goto(app_url + "/frequentist")  # type: ignore[attr-defined]
    sync_api.expect(page.get_by_role("note")).to_contain_text("sample_ratio_mismatch")  # type: ignore[attr-defined]
    for width in (1440, 1000, 375):
        page.set_viewport_size({"width": width, "height": 900})  # type: ignore[attr-defined]
        page.goto(app_url + "/")  # type: ignore[attr-defined]
        label = page.get_by_text("INVALID_EXPERIMENT", exact=True)  # type: ignore[attr-defined]
        sync_api.expect(label).to_be_visible(timeout=15000)
        # One box per line: more than one means that a word was broken.
        lines = label.evaluate(
            """(element) => {
                const words = [...element.childNodes].filter((node) => node.data);
                return words.map((node) => {
                    const range = document.createRange();
                    range.selectNodeContents(node);
                    return range.getClientRects().length;
                });
            }"""
        )
        assert lines == [1, 1], (width, lines)
    assert page.errors == []  # type: ignore[attr-defined]


def test_current_section_stays_visible_on_a_phone(app_url: str, page: object) -> None:
    page.set_viewport_size({"width": 375, "height": 800})  # type: ignore[attr-defined]
    for path in ("/history", "/settings"):
        page.goto(app_url + path)  # type: ignore[attr-defined]
        link = page.get_by_label("Main").locator("[aria-current]")  # type: ignore[attr-defined]
        sync_api.expect(link).to_be_in_viewport(ratio=0.99)
