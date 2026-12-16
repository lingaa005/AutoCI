import os
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Optional


class LiveServer:
    """Context manager that boots Flask/FastAPI in background, polls readiness, and guarantees teardown."""

    def __init__(
        self,
        cmd: list[str],
        cwd: Path,
        port: int,
        health_endpoint: str = "/health",
        env: Optional[dict[str, str]] = None,
        timeout_sec: int = 15,
    ) -> None:
        self.cmd = cmd
        self.cwd = cwd
        self.port = port
        self.health_endpoint = health_endpoint if health_endpoint.startswith("/") else f"/{health_endpoint}"
        self.env = env or {}
        self.timeout_sec = timeout_sec
        self.proc: Optional[subprocess.Popen[str]] = None
        self.base_url = f"http://127.0.0.1:{self.port}"

    def _is_ready(self) -> bool:
        endpoints = [self.health_endpoint, "/openapi.json", "/"]
        for ep in dict.fromkeys(endpoints):
            url = f"{self.base_url}{ep}"
            try:
                with urllib.request.urlopen(url, timeout=1.5) as resp:
                    if resp.status < 500:
                        return True
            except urllib.error.HTTPError as err:
                # Any HTTP response (even 404 on '/') means the server is up and listening
                if err.code < 500:
                    return True
            except Exception:
                continue
        return False

    def __enter__(self) -> "LiveServer":
        merged_env = os.environ.copy()
        merged_env.update(self.env)
        self.proc = subprocess.Popen(
            self.cmd,
            cwd=str(self.cwd),
            env=merged_env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )

        deadline = time.perf_counter() + self.timeout_sec
        while time.perf_counter() < deadline:
            if self.proc.poll() is not None:
                out, err = self.proc.communicate()
                raise RuntimeError(f"App server exited early (code {self.proc.returncode}):\n{err or out}")
            if self._is_ready():
                return self
            time.sleep(0.3)

        self.__exit__(None, None, None)
        raise TimeoutError(f"App server did not become ready at {self.base_url} within {self.timeout_sec}s.")

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=4)
            except subprocess.TimeoutExpired:
                self.proc.kill()