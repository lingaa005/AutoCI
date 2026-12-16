import shutil
import sys
from pathlib import Path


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