import os
from pathlib import Path
from typing import Optional
from urllib.parse import quote_plus

import typer
from dotenv import dotenv_values


def load_project_env(project_root: Path, env_filename: str = ".env") -> dict[str, str]:
    """Load key-values from project .env file (without mutating global os.environ)."""
    env_path = project_root / env_filename
    if not env_path.exists():
        return {}
    raw = dotenv_values(env_path)
    return {k: v for k, v in raw.items() if k and v is not None}


def ensure_gitignore_has_env(project_root: Path, env_filename: str = ".env") -> None:
    gitignore = project_root / ".gitignore"
    if gitignore.exists():
        lines = gitignore.read_text(encoding="utf-8-sig", errors="ignore").splitlines()
        if env_filename not in [line.strip() for line in lines]:
            lines.append(env_filename)
            gitignore.write_text("\n".join(lines) + "\n", encoding="utf-8")
    else:
        gitignore.write_text(f"{env_filename}\n.venv/\n.autoci/\n", encoding="utf-8")


def save_env_vars(project_root: Path, updates: dict[str, str], env_filename: str = ".env") -> Path:
    env_path = project_root / env_filename
    existing = load_project_env(project_root, env_filename)
    existing.update(updates)
    lines = [f"{k}={v}" for k, v in existing.items()]
    env_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    ensure_gitignore_has_env(project_root, env_filename)
    return env_path


def resolve_db_credentials(
    project_root: Path,
    driver_hint: Optional[str] = None,
    env_filename: str = ".env",
    reconfigure: bool = False,
    prompt_if_missing: bool = True,
    save_to_env: bool = True,
) -> dict[str, str]:
    """Resolve DATABASE_URL from .env -> OS env -> interactive Typer prompt."""
    env_vars = load_project_env(project_root, env_filename)

    if not reconfigure:
        if "DATABASE_URL" in env_vars:
            return env_vars
        if "DATABASE_URL" in os.environ:
            env_vars["DATABASE_URL"] = os.environ["DATABASE_URL"]
            return env_vars

    if not prompt_if_missing:
        return env_vars

    typer.secho("\nDatabase credentials required (not found in .env or OS env):", fg=typer.colors.CYAN, bold=True)
    db_type = typer.prompt("DB engine (sqlite / postgresql / mysql)", default=driver_hint or "sqlite").strip().lower()

    if db_type == "sqlite":
        db_file = typer.prompt("SQLite file path", default="app.db").strip()
        db_url = f"sqlite:///{db_file}"
        updates = {"DATABASE_URL": db_url}
    else:
        default_port = "5432" if "postgres" in db_type else "3306"
        scheme = "postgresql" if "postgres" in db_type else "mysql+pymysql"
        host = typer.prompt("DB Host", default="127.0.0.1").strip()
        port = typer.prompt("DB Port", default=default_port).strip()
        name = typer.prompt("DB Name", default=project_root.name).strip()
        user = typer.prompt("DB User", default="postgres" if "postgres" in db_type else "root").strip()
        password = typer.prompt("DB Password", hide_input=True, default="")
        safe_pw = quote_plus(password)
        db_url = f"{scheme}://{user}:{safe_pw}@{host}:{port}/{name}"
        updates = {
            "DATABASE_URL": db_url,
            "DB_HOST": host,
            "DB_PORT": port,
            "DB_NAME": name,
            "DB_USER": user,
            "DB_PASSWORD": password,
        }

    env_vars.update(updates)
    if save_to_env and typer.confirm(f"Save credentials to {env_filename} (and add to .gitignore)?", default=True):
        save_env_vars(project_root, updates, env_filename)

    return env_vars