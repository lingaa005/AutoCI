import time
from pathlib import Path
from typing import Optional

from autoci.detectors.fastapi import FastAPIDetector
from autoci.detectors.flask import FlaskDetector
from autoci.models import AutoCIConfig, ProjectProfile, TestCaseResult, TestSuiteResult
from autoci.runner.executor import run_command
from autoci.testing.live_server import LiveServer
from autoci.utils import redact_secrets


def _get_start_command(profile: ProjectProfile, python_bin: Path) -> list[str]:
    if profile.framework == "fastapi":
        return FastAPIDetector().get_start_command(profile, str(python_bin))
    if profile.framework == "flask":
        return FlaskDetector().get_start_command(profile, str(python_bin))
    raise ValueError(f"Unsupported framework for LiveServer: {profile.framework}")


def run_test_suite(
    project_root: Path,
    profile: ProjectProfile,
    config: AutoCIConfig,
    python_bin: Path,
    env_vars: Optional[dict[str, str]] = None,
    only_custom: bool = False,
) -> TestSuiteResult:
    start = time.perf_counter()
    cases: list[TestCaseResult] = []
    merged_env = dict(env_vars or {})

    # 1. Pytest Suite
    if not only_custom and config.tests.pytest.enabled and profile.has_pytest:
        cmd = [str(python_bin), "-m", "pytest", *config.tests.pytest.args]
        res = run_command(cmd, cwd=project_root, env=merged_env)
        cases.append(
            TestCaseResult(
                name="pytest",
                kind="pytest",
                passed=res.success,
                duration_sec=res.duration_sec,
                stdout=redact_secrets(res.stdout),
                stderr=redact_secrets(res.stderr),
                returncode=res.returncode,
            )
        )

    # 2. Custom requests / httpx scripts against managed LiveServer
    custom_paths = list(dict.fromkeys(config.tests.custom_scripts.paths or profile.custom_request_tests))
    if config.tests.custom_scripts.enabled and custom_paths:
        start_cmd = _get_start_command(profile, python_bin)
        try:
            with LiveServer(
                cmd=start_cmd,
                cwd=project_root,
                port=config.project.port,
                health_endpoint=config.tests.custom_scripts.health_endpoint,
                env=merged_env,
                timeout_sec=config.tests.custom_scripts.startup_timeout_sec,
            ) as server:
                script_env = {
                    **merged_env,
                    "AUTOCI_BASE_URL": server.base_url,
                    "BASE_URL": server.base_url,
                }
                for rel_script in custom_paths:
                    script_path = project_root / rel_script
                    if not script_path.exists():
                        cases.append(
                            TestCaseResult(
                                name=rel_script,
                                kind="custom_requests",
                                passed=False,
                                duration_sec=0.0,
                                stdout="",
                                stderr=f"Custom test script not found: {rel_script}",
                                returncode=1,
                            )
                        )
                        continue
                    res = run_command([str(python_bin), str(script_path)], cwd=project_root, env=script_env)
                    cases.append(
                        TestCaseResult(
                            name=rel_script,
                            kind="custom_requests",
                            passed=res.success,
                            duration_sec=res.duration_sec,
                            stdout=redact_secrets(res.stdout),
                            stderr=redact_secrets(res.stderr),
                            returncode=res.returncode,
                        )
                    )
        except Exception as exc:
            cases.append(
                TestCaseResult(
                    name="LiveServer startup",
                    kind="custom_requests",
                    passed=False,
                    duration_sec=round(time.perf_counter() - start, 3),
                    stdout="",
                    stderr=redact_secrets(str(exc)),
                    returncode=1,
                )
            )

    total_duration = round(time.perf_counter() - start, 3)
    failed = sum(1 for c in cases if not c.passed)
    return TestSuiteResult(
        passed=(failed == 0),
        total=len(cases),
        failed=failed,
        duration_sec=total_duration,
        cases=cases,
    )