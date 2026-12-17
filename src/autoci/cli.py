import shutil
import sys
import webbrowser
from pathlib import Path
from typing import Optional

import typer
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from autoci import __version__
from autoci.utils import redact_secrets, resolve_report_path, to_portable_report_path
from autoci.models import RunResult, StageResult
from autoci.config.env_manager import load_project_env, resolve_db_credentials
from autoci.config.loader import build_default_config, load_config, save_config
from autoci.container.engine import ContainerEngine
from autoci.db.migrator import ping_database, run_migrations
from autoci.deploy.local import deploy_local
from autoci.detectors.registry import detect_project
from autoci.env.venv_manager import VenvManager
from autoci.reporters.renderer import render_cli_summary, render_html_report, render_test_html_report
from autoci.runner.pipeline import run_full_pipeline
from autoci.storage.history import HistoryStore
from autoci.testing.runners import run_test_suite

app = typer.Typer(help="AutoCI — Zero-config CI/CD automation for Flask & FastAPI.")
console = Console()


def _load_or_build_config(target: Path):
    profile = detect_project(target)
    cfg_path = target / "autoci.yaml"
    config = load_config(cfg_path) if cfg_path.exists() else build_default_config(profile)
    return profile, config


@app.command()
def version() -> None:
    """Show AutoCI version."""
    console.print(f"[bold cyan]AutoCI[/bold cyan] v{__version__}")


@app.command()
def doctor() -> None:
    """Check local environment readiness (Python, uv, git, podman, docker)."""
    tools = {
        "python": sys.executable,
        "uv": shutil.which("uv"),
        "git": shutil.which("git"),
        "podman": shutil.which("podman"),
        "docker": shutil.which("docker"),
    }
    table = Table(title="AutoCI Environment Doctor")
    table.add_column("Tool", style="cyan", no_wrap=True)
    table.add_column("Status", style="bold")
    table.add_column("Path")
    for name, path in tools.items():
        status = "[green]OK[/green]" if path else "[yellow]MISSING[/yellow]"
        table.add_row(name, status, path or "-")
    console.print(table)


@app.command()
def init(
    path: Path = typer.Argument(Path("."), help="Target Flask/FastAPI project directory."),
    force: bool = typer.Option(False, "--force", "-f", help="Overwrite existing autoci.yaml."),
) -> None:
    """Auto-detect project stack and generate autoci.yaml."""
    target = path.resolve()
    profile = detect_project(target)

    table = Table(title=f"Detected Project: {profile.name}")
    table.add_column("Property", style="cyan")
    table.add_column("Value", style="white")
    table.add_row("Framework", f"[bold green]{profile.framework}[/bold green]" if profile.framework != "unknown" else "[bold red]unknown[/bold red]")
    table.add_row("Entrypoint", profile.entrypoint or "-")
    table.add_row("Default Port", str(profile.default_port))
    table.add_row("Dependencies", profile.dependency_file or "None found")
    table.add_row("DB Driver", profile.db_driver or "None")
    table.add_row("Migration Tool", profile.migration_tool or "None")
    table.add_row("Pytest Detected", "Yes" if profile.has_pytest else "No")
    table.add_row("Custom Requests Tests", ", ".join(profile.custom_request_tests) or "None")
    table.add_row("Dockerfile / Containerfile", "Yes" if profile.has_dockerfile else "No (will auto-generate)")
    console.print(table)

    config_path = target / "autoci.yaml"
    if config_path.exists() and not force:
        console.print(f"[yellow]autoci.yaml already exists at {config_path}. Use --force to overwrite.[/yellow]")
        raise typer.Exit(code=1)

    save_config(build_default_config(profile), config_path)
    console.print(f"[bold green]Generated[/bold green] {config_path}")


@app.command()
def env(
    path: Path = typer.Argument(Path("."), help="Target project directory."),
    manager: str = typer.Option("auto", help="Environment manager: auto | uv | venv"),
) -> None:
    """Create .venv and install project dependencies."""
    target = path.resolve()
    vm = VenvManager(target, manager=manager)
    with console.status("[cyan]Setting up virtual environment...[/cyan]"):
        res_venv = vm.create_venv()
    if not res_venv.success:
        console.print(f"[bold red]Venv creation failed:[/bold red]\n{res_venv.stderr}")
        raise typer.Exit(code=1)
    console.print(f"[green]Venv ready:[/green] {vm.python_bin} ({res_venv.duration_sec}s)")

    with console.status("[cyan]Installing dependencies...[/cyan]"):
        res_install = vm.install_dependencies()
    if not res_install.success:
        console.print(f"[bold red]Dependency install failed:[/bold red]\n{res_install.stderr}")
        raise typer.Exit(code=1)
    console.print(f"[green]Dependencies synced[/green] ({res_install.duration_sec}s)")


@app.command()
def migrate(
    path: Path = typer.Argument(Path("."), help="Target project directory."),
    reconfigure_db: bool = typer.Option(False, "--reconfigure-db", help="Force interactive DB credential prompt."),
) -> None:
    """Resolve DB credentials (.env or CLI prompt), ping DB, and run migrations."""
    target = path.resolve()
    profile, config = _load_or_build_config(target)
    env_vars = resolve_db_credentials(
        project_root=target,
        driver_hint=config.database.driver or profile.db_driver,
        env_filename=config.environment.env_file,
        reconfigure=reconfigure_db,
        prompt_if_missing=config.database.prompt_if_missing,
        save_to_env=config.database.save_to_env,
    )
    db_url = env_vars.get("DATABASE_URL", "")
    if db_url:
        ok, msg = ping_database(db_url, target)
        if not ok:
            console.print(f"[bold red]DB Ping Failed:[/bold red] {msg}")
            raise typer.Exit(code=1)
        console.print(f"[green]DB Ping OK:[/green] {msg}")

    vm = VenvManager(target, manager=config.environment.manager)
    if not vm.python_bin.exists():
        console.print("[yellow]No .venv found. Run 'autoci env' first.[/yellow]")
        raise typer.Exit(code=1)

    with console.status("[cyan]Running database migrations...[/cyan]"):
        res = run_migrations(target, vm.python_bin, profile.migration_tool, env_vars, config.database.migrate_cmd)
    if not res.success:
        console.print(f"[bold red]Migration failed:[/bold red]\n{res.stderr or res.stdout}")
        raise typer.Exit(code=1)
    console.print(f"[green]Migrations complete[/green] ({res.duration_sec}s)\n{res.stdout.strip()}")


@app.command()
def test(
    path: Path = typer.Argument(Path("."), help="Target project directory."),
    only_custom: bool = typer.Option(False, "--only-custom", help="Run only custom requests/httpx scripts."),
    html: bool = typer.Option(True, "--html/--no-html", help="Generate standalone HTML test report."),
    open_report: bool = typer.Option(False, "--open", help="Open HTML test report in browser after run."),
) -> None:
    """Run pytest and custom requests/httpx API test scripts and record results in history."""
    from datetime import datetime, timezone
    import uuid

    target = path.resolve()
    profile, config = _load_or_build_config(target)
    vm = VenvManager(target, manager=config.environment.manager)
    if not vm.python_bin.exists():
        vm.create_venv()
        vm.install_dependencies()
    env_vars = load_project_env(target, config.environment.env_file)

    with console.status("[cyan]Running hybrid test suite...[/cyan]"):
        result = run_test_suite(target, profile, config, vm.python_bin, env_vars, only_custom=only_custom)

    table = Table(title=f"Test Results: {profile.name} ({result.duration_sec}s)")
    table.add_column("Test", style="cyan")
    table.add_column("Type", style="magenta")
    table.add_column("Status", style="bold")
    table.add_column("Duration", justify="right")
    for case in result.cases:
        status = "[green]PASS[/green]" if case.passed else "[bold red]FAIL[/bold red]"
        table.add_row(case.name, case.kind, status, f"{case.duration_sec}s")
    console.print(table)

    report_path_str: Optional[str] = None
    if html or open_report:
        report_path = render_test_html_report(
            project_name=profile.name,
            framework=profile.framework,
            result=result,
            output_dir=target / config.reports.output_dir,
        )
        report_path_str = to_portable_report_path(report_path, target)
        console.print(f"[cyan]HTML Test Report:[/cyan] {report_path}")
        if open_report:
            webbrowser.open(report_path.as_uri())

    # Save test run to unified history
    run_record = RunResult(
        run_id=f"tst-{uuid.uuid4().hex[:6]}",
        project_name=profile.name,
        framework=profile.framework,
        timestamp=datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"),
        status="passed" if result.passed else "failed",
        duration_sec=result.duration_sec,
        run_type="test",
        report_path=report_path_str,
        stages=[
            StageResult(
                name=f"{c.name} ({c.kind})",
                status="passed" if c.passed else "failed",
                duration_sec=c.duration_sec,
                message=f"exit {c.returncode}",
                logs=redact_secrets((c.stdout + ("\n" + c.stderr if c.stderr else "")).strip()),
            )
            for c in result.cases
        ],
    )
    HistoryStore(target).save_run(run_record)
    console.print(f"[dim]Saved to history as[/dim] [cyan]{run_record.run_id}[/cyan]")

    if not result.passed:
        raise typer.Exit(code=1)
@app.command()
def pack(
    path: Path = typer.Argument(Path("."), help="Target project directory."),
    engine: str = typer.Option("auto", "--engine", help="Container engine: auto | podman | docker"),
    tag: str = typer.Option("latest", "--tag", help="Image tag"),
) -> None:
    """Generate Containerfile (if missing) and build OCI image with Podman or Docker."""
    target = path.resolve()
    profile, config = _load_or_build_config(target)
    ce = ContainerEngine(preferred=engine)
    cfile = ce.ensure_containerfile(target, profile, config.deploy.container_port)
    image_tag = f"{config.project.name.lower()}:{tag}"
    with console.status(f"[cyan]Building {image_tag} with {ce.engine}...[/cyan]"):
        res = ce.build(target, image_tag, cfile)
    if not res.success:
        console.print(f"[bold red]Build failed:[/bold red]\n{res.stderr or res.stdout}")
        raise typer.Exit(code=1)
    console.print(f"[bold green]Built[/bold green] {image_tag} ({res.duration_sec}s)")


@app.command()
def up(
    path: Path = typer.Argument(Path("."), help="Target project directory."),
    engine: Optional[str] = typer.Option(None, "--engine", help="Container engine: podman | docker"),
    no_deploy: bool = typer.Option(False, "--no-deploy", help="Stop after building container image."),
    skip_db: bool = typer.Option(False, "--skip-db", help="Skip DB credential/migration stage."),
    open_report: bool = typer.Option(False, "--open", help="Open HTML dashboard after run."),
) -> None:
    """Run the full 6-stage AutoCI pipeline and generate CLI + HTML reports."""
    target = path.resolve()
    profile, config = _load_or_build_config(target)
    run = run_full_pipeline(
        project_root=target,
        profile=profile,
        config=config,
        engine_override=engine,
        skip_deploy=no_deploy,
        skip_db=skip_db,
    )
    store = HistoryStore(target)
    history = [run] + store.list_runs(limit=14)
    report_path = render_html_report(run, history, target / config.reports.output_dir)
    run.report_path = to_portable_report_path(report_path, target)
    store.save_run(run)
    render_cli_summary(run, console)
    console.print(f"[cyan]HTML Dashboard:[/cyan] {report_path}")

    if open_report or config.reports.open_browser:
        webbrowser.open(report_path.as_uri())

    if run.status != "passed":
        raise typer.Exit(code=1)


@app.command()
def report(
    path: Path = typer.Argument(Path("."), help="Target project directory."),
    run_id: Optional[str] = typer.Option(None, "--id", help="Specific Run ID from 'autoci history' (defaults to latest)."),
    cli_detail: bool = typer.Option(False, "--cli", help="Print detailed stage/test logs directly in the terminal."),
    open_browser: bool = typer.Option(True, "--open/--no-open", help="Open the HTML report in your browser."),
) -> None:
    """View detailed CLI report and/or open any past HTML report (from 'up' or 'test')."""
    target = path.resolve()
    _, config = _load_or_build_config(target)
    store = HistoryStore(target)
    run = store.get_by_id(run_id) if run_id else store.get_latest()

    if not run:
        console.print(f"[yellow]No matching run found{f' for id {run_id}' if run_id else ''}. Run 'autoci up' or 'autoci test' first.[/yellow]")
        raise typer.Exit(code=1)

    render_cli_summary(run, console)

    if cli_detail:
        console.print(f"\n[bold cyan]Detailed Logs — {run.run_id} ({run.run_type})[/bold cyan]")
        for s in run.stages:
            border = "green" if s.status == "passed" else "yellow" if s.status == "skipped" else "red"
            body = s.logs.strip() if s.logs and s.logs.strip() else "(no logs recorded)"
            console.print(Panel(body, title=f"{s.name} [{s.status.upper()} | {s.duration_sec}s]", border_style=border))

    if open_browser:
        html_file = resolve_report_path(run.report_path, target)
        if not html_file or not html_file.exists():
            html_file = render_html_report(run, store.list_runs(limit=15), target / config.reports.output_dir)
            run.report_path = to_portable_report_path(html_file, target)
            store.save_run(run)
        console.print(f"[green]Opening HTML Report:[/green] {html_file}")
        webbrowser.open(html_file.as_uri())


@app.command()
def history(
    path: Path = typer.Argument(Path("."), help="Target project directory."),
    limit: int = typer.Option(20, "--limit", help="Number of recent runs to show."),
    run_type: str = typer.Option("all", "--type", help="Filter runs: all | pipeline | test"),
) -> None:
    """List all past AutoCI reports (both 'up' pipeline runs and 'test' runs)."""
    target = path.resolve()
    runs = HistoryStore(target).list_runs(limit=limit, run_type=run_type)
    if not runs:
        console.print("[yellow]No runs recorded yet.[/yellow]")
        return

    table = Table(title=f"AutoCI Report History ({target.name})")
    table.add_column("Run ID", style="cyan", no_wrap=True)
    table.add_column("Type", style="magenta")
    table.add_column("Timestamp")
    table.add_column("Duration", justify="right")
    table.add_column("Status", style="bold")
    table.add_column("HTML Report")

    for r in runs:
        st = "[green]PASS[/green]" if r.status == "passed" else "[bold red]FAIL[/bold red]"
        rpt = Path(r.report_path).name if r.report_path else "-"
        table.add_row(r.run_id, r.run_type, r.timestamp, f"{r.duration_sec}s", st, rpt)
    console.print(table)
    console.print("[dim]Tip: run 'autoci report . --id <RUN_ID> --cli --open' to inspect any past report.[/dim]")
@app.command()
def deploy(
    path: Path = typer.Argument(Path("."), help="Target project directory."),
    engine: Optional[str] = typer.Option(None, "--engine", help="Container engine: podman | docker"),
    port: Optional[int] = typer.Option(None, "--port", help="Host port to expose the live container."),
    tag: Optional[str] = typer.Option(None, "--tag", help="Image tag to deploy (defaults to latest recorded run or 'latest')."),
    test_live: bool = typer.Option(False, "--test-live", help="Run custom requests tests against the live deployed container."),
) -> None:
    """Deploy the container live and optionally verify it with custom requests tests."""
    target = path.resolve()
    profile, config = _load_or_build_config(target)
    ce = ContainerEngine(preferred=engine or config.container.engine)

    store = HistoryStore(target)
    latest_run = store.get_latest()
    image_tag = (
        f"{config.project.name.lower()}:{tag}"
        if tag
        else (latest_run.image_tag if latest_run and latest_run.image_tag else f"{config.project.name.lower()}:latest")
    )

    host_port = port or config.deploy.host_port
    container_name = f"autoci-{config.project.name.lower()}"
    env_file = target / config.environment.env_file

    with console.status(f"[cyan]Deploying {image_tag} live on port {host_port} via {ce.engine}...[/cyan]"):
        ok, msg, _ = deploy_local(
            engine=ce,
            project_root=target,
            container_name=container_name,
            image_tag=image_tag,
            host_port=host_port,
            container_port=config.deploy.container_port,
            env_file=env_file if env_file.exists() else None,
            health_endpoint=config.tests.custom_scripts.health_endpoint,
        )

    if not ok:
        console.print(f"[bold red]Deploy failed:[/bold red]\n{msg}")
        raise typer.Exit(code=1)

    console.print(f"[bold green]Live Deployed:[/bold green] {msg}  (container: [cyan]{container_name}[/cyan])")

    if test_live:
        custom_paths = list(dict.fromkeys(config.tests.custom_scripts.paths or profile.custom_request_tests))
        if not custom_paths:
            console.print("[yellow]No custom requests test scripts found to run against live container.[/yellow]")
            return

        from autoci.runner.executor import run_command

        vm = VenvManager(target, manager=config.environment.manager)
        py_bin = str(vm.python_bin) if vm.python_bin.exists() else sys.executable
        env_vars = {**load_project_env(target, config.environment.env_file), "AUTOCI_BASE_URL": msg, "BASE_URL": msg}

        table = Table(title=f"Live Container Tests ({msg})")
        table.add_column("Script", style="cyan")
        table.add_column("Status", style="bold")
        table.add_column("Duration", justify="right")

        all_ok = True
        for rel_script in custom_paths:
            res = run_command([py_bin, str(target / rel_script)], cwd=target, env=env_vars)
            status = "[green]PASS[/green]" if res.success else "[bold red]FAIL[/bold red]"
            table.add_row(rel_script, status, f"{res.duration_sec}s")
            if not res.success:
                all_ok = False
                console.print(f"[bold red]Error in {rel_script}:[/bold red]\n{res.stderr or res.stdout}")

        console.print(table)
        if not all_ok:
            raise typer.Exit(code=1)


@app.command()
def stop(
    path: Path = typer.Argument(Path("."), help="Target project directory."),
    engine: Optional[str] = typer.Option(None, "--engine", help="Container engine: podman | docker"),
) -> None:
    """Stop and remove the live deployed container for this project."""
    target = path.resolve()
    _, config = _load_or_build_config(target)
    ce = ContainerEngine(preferred=engine or config.container.engine)
    container_name = f"autoci-{config.project.name.lower()}"

    with console.status(f"[cyan]Checking {container_name} via {ce.engine}...[/cyan]"):
        removed = ce.remove_if_exists(container_name, target)

    if removed:
        console.print(f"[bold green]Stopped and removed:[/bold green] {container_name}")
    else:
        console.print(f"[yellow]Container '{container_name}' does not exist (nothing to stop).[/yellow]")


@app.command()
def status(
    path: Path = typer.Argument(Path("."), help="Target project directory."),
    engine: Optional[str] = typer.Option(None, "--engine", help="Container engine: podman | docker"),
) -> None:
    """Check whether the project's container and local image currently exist."""
    target = path.resolve()
    _, config = _load_or_build_config(target)
    ce = ContainerEngine(preferred=engine or config.container.engine)
    container_name = f"autoci-{config.project.name.lower()}"

    store = HistoryStore(target)
    latest_run = store.get_latest()
    image_tag = latest_run.image_tag if latest_run and latest_run.image_tag else f"{config.project.name.lower()}:latest"

    c_state = ce.get_container_state(container_name, target)
    local_img = ce.resolve_local_image(image_tag, target)

    table = Table(title=f"AutoCI Status: {config.project.name} ({ce.engine})")
    table.add_column("Resource", style="cyan")
    table.add_column("Name / Tag")
    table.add_column("State", style="bold")
    table.add_row(
        "Container",
        container_name,
        "[green]RUNNING[/green]" if c_state == "running" else f"[yellow]{c_state.upper()}[/yellow]",
    )
    table.add_row(
        "Local Image",
        local_img or image_tag,
        "[green]EXISTS[/green]" if local_img else "[yellow]NOT BUILT[/yellow]",
    )
    console.print(table)



@app.command()
def setenv(
    path: Path = typer.Argument(Path("."), help="Target project directory."),
    manager: str = typer.Option("auto", "--manager", help="Environment manager: auto | uv | venv"),
    force: bool = typer.Option(False, "--force", "-f", help="Force reinstall dependencies even if cached."),
) -> None:
    """Create .venv and install project dependencies alone (without running the full pipeline)."""
    target = path.resolve()
    vm = VenvManager(target, manager=manager)

    with console.status("[cyan]Creating virtual environment...[/cyan]"):
        res_venv = vm.create_venv()
    if not res_venv.success:
        console.print(f"[bold red]Venv creation failed:[/bold red]\n{res_venv.stderr}")
        raise typer.Exit(code=1)
    console.print(f"[green]Venv ready:[/green] {vm.python_bin} ({res_venv.duration_sec}s)")

    with console.status("[cyan]Installing dependencies...[/cyan]"):
        res_install = vm.install_dependencies(force=force)
    if not res_install.success:
        console.print(f"[bold red]Dependency install failed:[/bold red]\n{res_install.stderr}")
        raise typer.Exit(code=1)
    console.print(f"[bold green]Environment ready[/bold green] ({res_install.duration_sec}s) — {res_install.stdout.strip().splitlines()[-1] if res_install.stdout.strip() else 'synced'}")


@app.command()
def clearenv(
    path: Path = typer.Argument(Path("."), help="Target project directory."),
    caches: bool = typer.Option(False, "--caches", help="Also delete __pycache__, .pytest_cache, and linter caches."),
    yes: bool = typer.Option(False, "--yes", "-y", help="Skip confirmation prompt."),
) -> None:
    """Delete .venv (and optionally caches) after work is done to reclaim disk space."""
    target = path.resolve()
    vm = VenvManager(target)

    if not yes:
        msg = f"Delete .venv{' and Python caches' if caches else ''} in {target}?"
        if not typer.confirm(msg, default=True):
            console.print("[yellow]Cancelled.[/yellow]")
            raise typer.Exit(code=0)

    with console.status("[cyan]Cleaning environment...[/cyan]"):
        removed, freed_mb = vm.clear_venv(include_caches=caches)

    if not removed:
        console.print("[yellow]Nothing to clean (no .venv or caches found).[/yellow]")
        return

    console.print(f"[bold green]Cleaned:[/bold green] {', '.join(removed)}  ([cyan]{freed_mb} MB freed[/cyan])")



@app.command()
def rmi(
    path: Path = typer.Argument(Path("."), help="Target project directory."),
    engine: Optional[str] = typer.Option(None, "--engine", help="Container engine: podman | docker"),
    tag: Optional[str] = typer.Option(None, "--tag", help="Image tag to delete (defaults to latest recorded run or 'latest')."),
    force: bool = typer.Option(False, "--force", "-f", help="Stop/remove running container first and force-delete the image."),
) -> None:
    """Delete the project's local container image (Podman / Docker)."""
    target = path.resolve()
    _, config = _load_or_build_config(target)
    ce = ContainerEngine(preferred=engine or config.container.engine)
    container_name = f"autoci-{config.project.name.lower()}"

    store = HistoryStore(target)
    latest_run = store.get_latest(run_type="pipeline")
    image_tag = (
        f"{config.project.name.lower()}:{tag}"
        if tag
        else (latest_run.image_tag if latest_run and latest_run.image_tag else f"{config.project.name.lower()}:latest")
    )

    if force:
        ce.remove_if_exists(container_name, target)

    with console.status(f"[cyan]Deleting image {image_tag} via {ce.engine}...[/cyan]"):
        ok, msg = ce.remove_image(image_tag, target, force=force)

    if ok:
        console.print(f"[bold green]{msg}[/bold green]")
    else:
        console.print(f"[yellow]{msg}[/yellow]")
        if "in use" in msg.lower() or "running" in msg.lower():
            console.print("[dim]Tip: re-run with --force to stop the container and remove the image.[/dim]")


if __name__ == "__main__":
    try:
        app()
    except KeyboardInterrupt:
        console.print("\n[yellow]Interrupted by user.[/yellow]")
        raise SystemExit(130)
