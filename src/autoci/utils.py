import re
import shutil
import sys
from pathlib import Path
from typing import Optional


_URI_CRED_RE = re.compile(r"([a-zA-Z][a-zA-Z0-9+\-.]*://[^:\s/@]+:)([^@\s/]+)(@)")
_KV_SECRET_RE = re.compile(
    r"(?i)(\b(?:password|passwd|pwd|secret|api_key|apikey|token|access_token|auth_token)\s*[=:]\s*)([^\s'\"`,;]+)"
)


def is_frozen() -> bool:
    """Return True when running inside a PyInstaller .exe bundle."""
    return getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS")


def resource_path(relative_path: str) -> Path:
    """Resolve bundled data files (Jinja2 templates, etc.) in both dev and .exe modes."""
    if is_frozen():
        base = Path(sys._MEIPASS) / "autoci"  # type: ignore[attr-defined]
    else:
        base = Path(__file__).resolve().parent
    return base / relative_path


def get_host_python() -> str:
    """Return a real Python interpreter path even when AutoCI is running as autoci.exe."""
    if not is_frozen():
        return sys.executable
    for candidate in ("python", "python3", "py"):
        found = shutil.which(candidate)
        if found:
            return found
    raise RuntimeError("Python interpreter not found on PATH. Install Python 3.11+ to manage target project venvs.")


def redact_secrets(text: str) -> str:
    """Mask passwords in database URIs and common key=value secrets before logging or reporting."""
    if not text:
        return text
    masked = _URI_CRED_RE.sub(r"\1***\3", text)
    masked = _KV_SECRET_RE.sub(r"\1***", masked)
    return masked


def to_portable_report_path(report_path: Path, project_root: Path) -> str:
    """Store report path relative to project_root (POSIX) so moving the repo doesn't break history."""
    try:
        return report_path.resolve().relative_to(project_root.resolve()).as_posix()
    except ValueError:
        return str(report_path)


def resolve_report_path(stored_path: Optional[str], project_root: Path) -> Optional[Path]:
    """Resolve either a relative POSIX path or a legacy absolute path from history.db."""
    if not stored_path:
        return None
    p = Path(stored_path)
    if p.is_absolute():
        return p
    return project_root / p