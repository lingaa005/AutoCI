import shutil
from pathlib import Path
from typing import Literal, Optional

from jinja2 import Template

from autoci.models import CommandResult, ProjectProfile
from autoci.runner.executor import run_command
from autoci.utils import resource_path

ContainerState = Literal["running", "exited", "created", "paused", "missing"]

DEFAULT_IGNORE = """.venv/
venv/
.git/
.autoci/
__pycache__/
*.pyc
*.pyo
.pytest_cache/
dist/
build/
.env
"""


class ContainerEngine:
    def __init__(self, preferred: str = "auto") -> None:
        self.engine = self._resolve_engine(preferred)

    @staticmethod
    def _resolve_engine(preferred: str) -> str:
        if preferred in ("podman", "docker"):
            if shutil.which(preferred):
                return preferred
            raise RuntimeError(f"Requested container engine '{preferred}' is not installed on PATH.")
        for candidate in ("podman", "docker"):
            if shutil.which(candidate):
                return candidate
        raise RuntimeError("Neither 'podman' nor 'docker' was found on PATH.")

    @staticmethod
    def ensure_ignore_files(project_root: Path) -> None:
        for name in (".dockerignore", ".containerignore"):
            p = project_root / name
            if not p.exists():
                p.write_text(DEFAULT_IGNORE, encoding="utf-8")

    def ensure_containerfile(self, project_root: Path, profile: ProjectProfile, port: int) -> Path:
        self.ensure_ignore_files(project_root)
        for name in ("Containerfile", "Dockerfile"):
            existing = project_root / name
            if existing.exists():
                return existing

        tpl_name = "fastapi.Containerfile.j2" if profile.framework == "fastapi" else "flask.Containerfile.j2"
        tpl_path = resource_path(f"container/templates/{tpl_name}")
        tpl = Template(tpl_path.read_text(encoding="utf-8"))
        rendered = tpl.render(
            port=port,
            entrypoint=profile.entrypoint or ("main:app" if profile.framework == "fastapi" else "app:app"),
        )
        out_file = project_root / "Containerfile"
        out_file.write_text(rendered, encoding="utf-8")
        return out_file

    def get_container_state(self, container_name: str, cwd: Path) -> ContainerState:
        """Reliably check container state across Podman and Docker."""
        res = run_command(
            [self.engine, "inspect", "--format", "{{.State.Status}}", container_name],
            cwd=cwd,
        )
        if not res.success:
            return "missing"
        state = res.stdout.strip().lower()
        if state in ("running", "exited", "created", "paused"):
            return state  # type: ignore[return-value]
        return "exited"

    def resolve_local_image(self, image_tag: str, cwd: Path) -> Optional[str]:
        """Return the exact local image reference (handles Podman's localhost/ prefix) or None."""
        candidates = [image_tag]
        if "/" not in image_tag:
            candidates.append(f"localhost/{image_tag}")

        for ref in candidates:
            if self.engine == "podman":
                res = run_command(["podman", "image", "exists", ref], cwd=cwd)
            else:
                res = run_command(["docker", "image", "inspect", ref], cwd=cwd)
            if res.success:
                return ref
        return None

    def image_exists(self, image_tag: str, cwd: Path) -> bool:
        return self.resolve_local_image(image_tag, cwd) is not None

    def build(self, project_root: Path, tag: str, containerfile: Optional[Path] = None) -> CommandResult:
        self.ensure_ignore_files(project_root)
        cmd = [self.engine, "build", "-t", tag]
        if containerfile:
            cmd.extend(["-f", str(containerfile)])
        cmd.append(".")
        return run_command(cmd, cwd=project_root)

    def remove_if_exists(self, container_name: str, cwd: Path) -> bool:
        """Stop and remove container only if it exists. Returns True if removed, False if already missing."""
        state = self.get_container_state(container_name, cwd)
        if state == "missing":
            return False
        if state == "running":
            run_command([self.engine, "stop", "-t", "5", container_name], cwd=cwd)
        run_command([self.engine, "rm", "-f", container_name], cwd=cwd)
        return True

    def run_detached(
        self,
        cwd: Path,
        container_name: str,
        image_tag: str,
        host_port: int,
        container_port: int,
        env_file: Optional[Path] = None,
    ) -> CommandResult:
        self.remove_if_exists(container_name, cwd)
        local_ref = self.resolve_local_image(image_tag, cwd) or image_tag
        cmd = [
            self.engine,
            "run",
            "-d",
            "--pull=never",
            "--name",
            container_name,
            "-p",
            f"{host_port}:{container_port}",
        ]
        if env_file and env_file.exists():
            cmd.extend(["--env-file", str(env_file)])
        cmd.append(local_ref)
        return run_command(cmd, cwd=cwd)

    def logs(self, container_name: str, cwd: Path) -> str:
        if self.get_container_state(container_name, cwd) == "missing":
            return "(container does not exist)"
        res = run_command([self.engine, "logs", container_name], cwd=cwd)
        return res.stdout + ("\n" + res.stderr if res.stderr else "")

    def remove_image(self, image_tag: str, cwd: Path, force: bool = False) -> tuple[bool, str]:
        """Delete a local container image safely. Returns (deleted, message)."""
        local_ref = self.resolve_local_image(image_tag, cwd)
        if not local_ref:
            return False, f"Image '{image_tag}' does not exist locally."

        cmd = [self.engine, "rmi"]
        if force:
            cmd.append("-f")
        cmd.append(local_ref)
        res = run_command(cmd, cwd=cwd)
        if not res.success:
            return False, res.stderr.strip() or res.stdout.strip() or "Failed to delete image."
        return True, f"Deleted image {local_ref}"
