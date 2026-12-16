import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Optional

from autoci.container.engine import ContainerEngine
from autoci.models import CommandResult


def verify_endpoint(url: str, timeout_sec: int = 12) -> tuple[bool, str]:
    deadline = time.perf_counter() + timeout_sec
    while time.perf_counter() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=1.5) as resp:
                if resp.status < 500:
                    return True, f"HTTP {resp.status} OK at {url}"
        except urllib.error.HTTPError as err:
            if err.code < 500:
                return True, f"HTTP {err.code} reachable at {url}"
        except Exception:
            pass
        time.sleep(0.5)
    return False, f"Container did not respond at {url} within {timeout_sec}s"


def deploy_local(
    engine: ContainerEngine,
    project_root: Path,
    container_name: str,
    image_tag: str,
    host_port: int,
    container_port: int,
    env_file: Optional[Path] = None,
    health_endpoint: str = "/health",
) -> tuple[bool, str, CommandResult]:
    res = engine.run_detached(
        cwd=project_root,
        container_name=container_name,
        image_tag=image_tag,
        host_port=host_port,
        container_port=container_port,
        env_file=env_file,
    )
    if not res.success:
        return False, f"Container start failed: {res.stderr}", res

    ep = health_endpoint if health_endpoint.startswith("/") else f"/{health_endpoint}"
    url = f"http://127.0.0.1:{host_port}{ep}"
    ok, msg = verify_endpoint(url)
    if not ok:
        logs = engine.logs(container_name, project_root)
        return False, f"{msg}\nContainer logs:\n{logs}", res

    return True, f"http://127.0.0.1:{host_port}", res