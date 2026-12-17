from pathlib import Path
from types import SimpleNamespace

from autoci.detectors.base import discover_tests, extract_imports, read_dependencies
from autoci.env.venv_manager import VenvManager
from autoci.models import RunResult, StageResult
from autoci.reporters.renderer import render_html_report, render_test_html_report
from autoci.storage.history import HistoryStore
from autoci.utils import redact_secrets, resolve_report_path, to_portable_report_path


def test_venv_manager_importable():
    assert VenvManager is not None


def test_redact_secrets_masks_db_uri_and_tokens():
    raw = "Error connecting to postgresql://admin:SuperSecret123@db.local:5432/app api_key=abc999"
    cleaned = redact_secrets(raw)
    assert "SuperSecret123" not in cleaned
    assert "abc999" not in cleaned
    assert "postgresql://admin:***@db.local:5432/app" in cleaned
    assert "api_key=***" in cleaned


def test_portable_report_paths(tmp_path: Path):
    report = tmp_path / ".autoci" / "reports" / "latest.html"
    report.parent.mkdir(parents=True)
    report.write_text("ok", encoding="utf-8")

    rel = to_portable_report_path(report, tmp_path)
    assert rel == ".autoci/reports/latest.html"
    assert resolve_report_path(rel, tmp_path) == report
    # Legacy absolute paths still resolve
    assert resolve_report_path(str(report), tmp_path) == report


def test_read_dependencies_pyproject_tomllib(tmp_path: Path):
    (tmp_path / "pyproject.toml").write_text(
        """
[project]
name = "demo"
dependencies = ["fastapi>=0.110", "uvicorn[standard]"]

[project.optional-dependencies]
dev = ["pytest>=8.0"]

[dependency-groups]
lint = ["ruff"]
""",
        encoding="utf-8",
    )
    manifest, deps = read_dependencies(tmp_path)
    assert manifest == "pyproject.toml"
    assert {"fastapi", "uvicorn", "pytest", "ruff"}.issubset(deps)


def test_read_dependencies_handles_broken_toml(tmp_path: Path):
    (tmp_path / "pyproject.toml").write_text("not = [valid toml", encoding="utf-8")
    manifest, deps = read_dependencies(tmp_path)
    assert manifest == "pyproject.toml"
    assert deps == set()


def test_extract_imports_handles_syntax_error(tmp_path: Path):
    bad = tmp_path / "broken.py"
    bad.write_text("def oops(:\n    pass\n", encoding="utf-8")
    assert extract_imports(bad) == set()


def test_discover_tests_separates_pytest_and_custom_requests(tmp_path: Path):
    (tmp_path / "test_unit.py").write_text("import pytest\ndef test_ok(): assert True\n", encoding="utf-8")
    (tmp_path / "check_api.py").write_text("import requests\nrequests.get('http://localhost:8000')\n", encoding="utf-8")
    has_pytest, custom = discover_tests(tmp_path)
    assert has_pytest is True
    assert custom == ["check_api.py"]


def test_html_reports_autoescape_untrusted_content(tmp_path: Path):
    xss = "<script>alert('xss')</script>"
    run = RunResult(
        run_id="run-001",
        project_name=xss,
        framework="fastapi",
        timestamp="2026-12-17 00:00:00 UTC",
        status="failed",
        duration_sec=1.0,
        run_type="pipeline",
        stages=[StageResult(name="Test", status="failed", duration_sec=1.0, message="fail", logs=xss)],
    )
    out = render_html_report(run, [run], tmp_path / "reports")
    html = out.read_text(encoding="utf-8")
    assert xss not in html
    assert "&lt;script&gt;" in html

    fake_suite = SimpleNamespace(
        passed=False,
        total=1,
        failed=1,
        duration_sec=0.5,
        cases=[
            SimpleNamespace(
                name="check.py",
                kind="custom_requests",
                passed=False,
                duration_sec=0.5,
                returncode=1,
                stdout=xss,
                stderr="",
            )
        ],
    )
    test_out = render_test_html_report(xss, "flask", fake_suite, tmp_path / "reports")
    test_html = test_out.read_text(encoding="utf-8")
    assert xss not in test_html
    assert "&lt;script&gt;" in test_html


def test_history_store_save_filter_and_lookup(tmp_path: Path):
    store = HistoryStore(tmp_path)
    r1 = RunResult(
        run_id="pipe-111",
        project_name="app",
        framework="fastapi",
        timestamp="2026-12-17 10:00:00 UTC",
        status="passed",
        duration_sec=2.0,
        run_type="pipeline",
        report_path=".autoci/reports/run-pipe-111.html",
        stages=[],
    )
    r2 = RunResult(
        run_id="tst-222",
        project_name="app",
        framework="fastapi",
        timestamp="2026-12-17 11:00:00 UTC",
        status="passed",
        duration_sec=0.8,
        run_type="test",
        report_path=".autoci/reports/test-latest.html",
        stages=[],
    )
    store.save_run(r1)
    store.save_run(r2)

    assert len(store.list_runs()) == 2
    assert [r.run_id for r in store.list_runs(run_type="test")] == ["tst-222"]
    assert store.get_by_id("pipe-1") is not None
    assert store.get_latest().run_id == "tst-222"