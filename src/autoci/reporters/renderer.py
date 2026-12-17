from datetime import datetime, timezone
from pathlib import Path
import uuid

from jinja2 import Environment
from rich.console import Console
from rich.table import Table

from autoci.models import RunResult
from autoci.utils import resource_path

_JINJA_ENV = Environment(autoescape=True)


def render_cli_summary(run: RunResult, console: Console) -> None:
    color = "green" if run.status == "passed" else "red"
    table = Table(
        title=f"AutoCI Pipeline Summary - {run.project_name} [{color}]{run.status.upper()}[/{color}] ({run.duration_sec}s)"
    )
    table.add_column("Stage", style="cyan")
    table.add_column("Status", style="bold")
    table.add_column("Duration", justify="right")
    table.add_column("Details")

    for s in run.stages:
        st = (
            "[green]PASS[/green]" if s.status == "passed"
            else "[yellow]SKIP[/yellow]" if s.status == "skipped"
            else "[bold red]FAIL[/bold red]"
        )
        table.add_row(s.name, st, f"{s.duration_sec}s", s.message)

    console.print(table)


def render_html_report(run: RunResult, history: list[RunResult], output_dir: Path) -> Path:
    output_dir.mkdir(parents=True, exist_ok=True)
    tpl_path = resource_path("reporters/templates/dashboard.html.j2")
    tpl = _JINJA_ENV.from_string(tpl_path.read_text(encoding="utf-8"))
    html = tpl.render(run=run, history=history)

    report_file = output_dir / f"run-{run.run_id}.html"
    latest_file = output_dir / "latest.html"
    report_file.write_text(html, encoding="utf-8")
    latest_file.write_text(html, encoding="utf-8")
    return report_file


def render_test_html_report(
    project_name: str,
    framework: str,
    result,
    output_dir: Path,
) -> Path:
    output_dir.mkdir(parents=True, exist_ok=True)
    tpl_path = resource_path("reporters/templates/test_report.html.j2")
    tpl = _JINJA_ENV.from_string(tpl_path.read_text(encoding="utf-8"))

    passed_count = result.total - result.failed
    pass_rate = round((passed_count / result.total) * 100, 1) if result.total else 100.0
    timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")

    html = tpl.render(
        project_name=project_name,
        framework=framework,
        timestamp=timestamp,
        result=result,
        passed_count=passed_count,
        pass_rate=pass_rate,
    )

    run_tag = uuid.uuid4().hex[:8]
    report_file = output_dir / f"test-report-{run_tag}.html"
    latest_file = output_dir / "test-latest.html"
    report_file.write_text(html, encoding="utf-8")
    latest_file.write_text(html, encoding="utf-8")
    return report_file