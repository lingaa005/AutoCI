import os
import subprocess
import time
from pathlib import Path
from typing import Optional

from autoci.models import CommandResult


def run_command(
    cmd: list[str],
    cwd: Path,
    env: Optional[dict[str, str]] = None,
    timeout: Optional[int] = None,
) -> CommandResult:
    merged_env = os.environ.copy()
    if env:
        merged_env.update(env)

    start = time.perf_counter()
    try:
        proc = subprocess.run(
            cmd,
            cwd=str(cwd),
            env=merged_env,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        duration = round(time.perf_counter() - start, 3)
        return CommandResult(
            command=cmd,
            returncode=proc.returncode,
            stdout=proc.stdout,
            stderr=proc.stderr,
            duration_sec=duration,
            success=(proc.returncode == 0),
        )
    except subprocess.TimeoutExpired as exc:
        duration = round(time.perf_counter() - start, 3)
        return CommandResult(
            command=cmd,
            returncode=124,
            stdout=exc.stdout.decode() if isinstance(exc.stdout, bytes) else (exc.stdout or ""),
            stderr=f"Command timed out after {timeout}s",
            duration_sec=duration,
            success=False,
        )
    except FileNotFoundError as exc:
        duration = round(time.perf_counter() - start, 3)
        return CommandResult(
            command=cmd,
            returncode=127,
            stdout="",
            stderr=str(exc),
            duration_sec=duration,
            success=False,
        )
