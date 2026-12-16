import socket
from pathlib import Path
from typing import Optional
from urllib.parse import urlparse

from autoci.models import CommandResult
from autoci.runner.executor import run_command


def ping_database(database_url: str, project_root: Path, timeout: float = 3.0) -> tuple[bool, str]:
    """Fast pre-flight connectivity check (SQLite path or TCP socket ping)."""
    if not database_url:
        return False, "DATABASE_URL is empty."

    if database_url.startswith("sqlite"):
        raw_path = database_url.split("///", 1)[-1]
        if raw_path in (":memory:", ""):
            return True, "SQLite in-memory database."
        db_path = (project_root / raw_path).resolve()
        if db_path.parent.exists():
            return True, f"SQLite ready at {db_path}"
        return False, f"SQLite parent directory does not exist: {db_path.parent}"

    parsed = urlparse(database_url)
    host = parsed.hostname or "127.0.0.1"
    default_port = 5432 if "postgres" in parsed.scheme else 3306 if "mysql" in parsed.scheme else 27017
    port = parsed.port or default_port

    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True, f"TCP connection succeeded to {host}:{port}"
    except OSError as exc:
        return False, f"Cannot reach database at {host}:{port} ({exc})"


def run_migrations(
    project_root: Path,
    python_bin: Path,
    migration_tool: Optional[str],
    env_vars: dict[str, str],
    custom_cmd: str = "auto",
) -> CommandResult:
    """Execute Alembic or Flask-Migrate using the target project's virtual environment."""
    if custom_cmd and custom_cmd != "auto":
        parts = custom_cmd.split()
        if parts[0] in ("flask", "alembic"):
            cmd = [str(python_bin), "-m", *parts]
        else:
            cmd = parts
        return run_command(cmd, cwd=project_root, env=env_vars)

    if migration_tool == "flask-migrate" or (project_root / "migrations" / "env.py").exists():
        cmd = [str(python_bin), "-m", "flask", "db", "upgrade"]
        return run_command(cmd, cwd=project_root, env=env_vars)

    if migration_tool == "alembic" or (project_root / "alembic.ini").exists():
        cmd = [str(python_bin), "-m", "alembic", "upgrade", "head"]
        return run_command(cmd, cwd=project_root, env=env_vars)

    return CommandResult(
        command=[],
        returncode=0,
        stdout="No Alembic or Flask-Migrate configuration found; skipped migrations.",
        stderr="",
        duration_sec=0.0,
        success=True,
    )