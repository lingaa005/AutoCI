import hashlib
import os
import shutil
from pathlib import Path

from autoci.models import CommandResult
from autoci.runner.executor import run_command
from autoci.utils import get_host_python


class VenvManager:
    def __init__(self, project_root: Path, manager: str = "auto") -> None:
        self.project_root = project_root.resolve()
        self.venv_dir = self.project_root / ".venv"
        self.hash_file = self.project_root / ".autoci" / "deps.sha256"
        self.use_uv = (manager == "uv") or (manager == "auto" and shutil.which("uv") is not None)

    @property
    def python_bin(self) -> Path:
        if os.name == "nt":
            return self.venv_dir / "Scripts" / "python.exe"
        return self.venv_dir / "bin" / "python"

    def _compute_deps_hash(self, dep_file: Path) -> str:
        return hashlib.sha256(dep_file.read_bytes()).hexdigest()

    def create_venv(self) -> CommandResult:
        if self.python_bin.exists():
            return CommandResult(
                command=[],
                returncode=0,
                stdout=f"Using existing virtual environment at {self.venv_dir}",
                stderr="",
                duration_sec=0.0,
                success=True,
            )

        cmd = ["uv", "venv", str(self.venv_dir)] if self.use_uv else [get_host_python(), "-m", "venv", str(self.venv_dir)]
        return run_command(cmd, cwd=self.project_root)

    def install_dependencies(self, force: bool = False) -> CommandResult:
        req_file = self.project_root / "requirements.txt"
        pyproject_file = self.project_root / "pyproject.toml"
        dep_file = req_file if req_file.exists() else (pyproject_file if pyproject_file.exists() else None)

        if dep_file is None:
            return CommandResult(
                command=[],
                returncode=0,
                stdout="No requirements.txt or pyproject.toml found; skipped install.",
                stderr="",
                duration_sec=0.0,
                success=True,
            )

        current_hash = self._compute_deps_hash(dep_file)
        if not force and self.python_bin.exists() and self.hash_file.exists():
            if self.hash_file.read_text(encoding="utf-8").strip() == current_hash:
                return CommandResult(
                    command=[],
                    returncode=0,
                    stdout=f"Dependencies unchanged ({dep_file.name} cached); skipped install.",
                    stderr="",
                    duration_sec=0.0,
                    success=True,
                )

        if dep_file == req_file:
            cmd = (
                ["uv", "pip", "install", "--python", str(self.python_bin), "-r", str(req_file)]
                if self.use_uv
                else [str(self.python_bin), "-m", "pip", "install", "-r", str(req_file)]
            )
        else:
            cmd = (
                ["uv", "pip", "install", "--python", str(self.python_bin), "-e", "."]
                if self.use_uv
                else [str(self.python_bin), "-m", "pip", "install", "-e", "."]
            )

        res = run_command(cmd, cwd=self.project_root)
        if res.success:
            self.hash_file.parent.mkdir(parents=True, exist_ok=True)
            self.hash_file.write_text(current_hash, encoding="utf-8")
        return res
    @staticmethod
    def _dir_size_bytes(path: Path) -> int:
        if not path.exists():
            return 0
        if path.is_file():
            return path.stat().st_size
        return sum(f.stat().st_size for f in path.rglob("*") if f.is_file())

    def clear_venv(self, include_caches: bool = False) -> tuple[list[str], float]:
        """Remove .venv, dependency hash, and optionally Python caches. Returns (removed_items, freed_mb)."""
        removed: list[str] = []
        freed_bytes = 0

        if self.venv_dir.exists():
            freed_bytes += self._dir_size_bytes(self.venv_dir)
            shutil.rmtree(self.venv_dir, ignore_errors=True)
            removed.append(".venv")

        if self.hash_file.exists():
            freed_bytes += self._dir_size_bytes(self.hash_file)
            self.hash_file.unlink(missing_ok=True)
            removed.append(".autoci/deps.sha256")

        if include_caches:
            for cache_name in (".pytest_cache", ".mypy_cache", ".ruff_cache"):
                cpath = self.project_root / cache_name
                if cpath.exists():
                    freed_bytes += self._dir_size_bytes(cpath)
                    shutil.rmtree(cpath, ignore_errors=True)
                    removed.append(cache_name)

            pycache_count = 0
            for pycache in self.project_root.rglob("__pycache__"):
                if pycache.is_dir():
                    freed_bytes += self._dir_size_bytes(pycache)
                    shutil.rmtree(pycache, ignore_errors=True)
                    pycache_count += 1
            if pycache_count:
                removed.append(f"__pycache__ ({pycache_count} dirs)")

        return removed, round(freed_bytes / (1024 * 1024), 2)