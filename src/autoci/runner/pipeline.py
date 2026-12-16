import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from autoci.config.env_manager import load_project_env, resolve_db_credentials
from autoci.container.engine import ContainerEngine
from autoci.db.migrator import ping_database, run_migrations
from autoci.deploy.local import deploy_local
from autoci.env.venv_manager import VenvManager
from autoci.models import AutoCIConfig, ProjectProfile, RunResult, StageResult
from autoci.runner.executor import run_command
from autoci.testing.runners import run_test_suite


def _get_git_sha(root: Path) -> str:
    res = run_command(["git", "rev-parse", "--short", "HEAD"], cwd=root)
    return res.stdout.strip() if res.success and res.stdout.strip() else "local"


def run_full_pipeline(
    project_root: Path,
    profile: ProjectProfile,
    config: AutoCIConfig,
    engine_override: Optional[str] = None,
    skip_deploy: bool = False,
    skip_db: bool = False,
    allow_test_fail: bool = False,
) -> RunResult:
    overall_start = time.perf_counter()
    run_id = uuid.uuid4().hex[:8]
    git_sha = _get_git_sha(project_root)
    timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")

    stages: list[StageResult] = []
    image_tag: Optional[str] = None
    deploy_url: Optional[str] = None
    failed = False

    print("[1/6] Detecting project...", flush=True)
    stages.append(
        StageResult(
            name="1. Detect",
            status="passed" if profile.framework != "unknown" else "failed",
            duration_sec=0.01,
            message=f"{profile.framework} ({profile.entrypoint or 'auto'})",
            logs=profile.model_dump_json(indent=2),
        )
    )
    if profile.framework == "unknown":
        failed = True

    # Stage 2: Env & Build
    vm = VenvManager(project_root, manager=config.environment.manager)
    if not failed:
        t0 = time.perf_counter()
        r1 = vm.create_venv()
        r2 = vm.install_dependencies() if r1.success else r1
        ok = r1.success and r2.success
        stages.append(
            StageResult(
                name="2. Env & Build",
                status="passed" if ok else "failed",
                duration_sec=round(time.perf_counter() - t0, 3),
                message="Venv & dependencies synced" if ok else "Env setup failed",
                logs=(r1.stdout + "\n" + r2.stdout + "\n" + r2.stderr).strip(),
            )
        )
        if not ok:
            failed = True

    # Stage 3: DB & Migrate
    env_vars = load_project_env(project_root, config.environment.env_file)
    if not failed:
        if skip_db or not config.database.enabled:
            stages.append(StageResult(name="3. DB & Migrate", status="skipped", duration_sec=0.0, message="DB stage skipped"))
        else:
            t0 = time.perf_counter()
            env_vars = resolve_db_credentials(
                project_root=project_root,
                driver_hint=config.database.driver or profile.db_driver,
                env_filename=config.environment.env_file,
                prompt_if_missing=config.database.prompt_if_missing,
                save_to_env=config.database.save_to_env,
            )
            db_url = env_vars.get("DATABASE_URL", "")
            ping_ok, ping_msg = ping_database(db_url, project_root) if db_url else (True, "No DATABASE_URL")
            if not ping_ok:
                stages.append(StageResult(name="3. DB & Migrate", status="failed", duration_sec=round(time.perf_counter() - t0, 3), message="DB ping failed", logs=ping_msg))
                failed = True
            else:
                mig = run_migrations(project_root, vm.python_bin, profile.migration_tool, env_vars, config.database.migrate_cmd)
                stages.append(
                    StageResult(
                        name="3. DB & Migrate",
                        status="passed" if mig.success else "failed",
                        duration_sec=round(time.perf_counter() - t0, 3),
                        message=ping_msg if mig.success else "Migration failed",
                        logs=(ping_msg + "\n" + mig.stdout + "\n" + mig.stderr).strip(),
                    )
                )
                if not mig.success:
                    failed = True

    # Stage 4: Hybrid Test Suite
    if not failed:
        t_res = run_test_suite(project_root, profile, config, vm.python_bin, env_vars)
        test_logs = "\n\n".join(
            f"=== {c.name} ({c.kind}) [{'PASS' if c.passed else 'FAIL'}] ===\n{c.stdout}\n{c.stderr}"
            for c in t_res.cases
        )
        stages.append(
            StageResult(
                name="4. Test Suite",
                status="passed" if t_res.passed else "failed",
                duration_sec=t_res.duration_sec,
                message=f"{t_res.total - t_res.failed}/{t_res.total} passed" if t_res.total else "No tests found",
                logs=test_logs.strip(),
            )
        )
        if not t_res.passed and not allow_test_fail:
            failed = True

    # Stage 5: Pack (Podman / Docker)
    container_engine: Optional[ContainerEngine] = None
    if not failed:
        t0 = time.perf_counter()
        try:
            container_engine = ContainerEngine(preferred=engine_override or config.container.engine)
            cfile = container_engine.ensure_containerfile(project_root, profile, config.deploy.container_port)
            image_tag = f"{config.project.name.lower()}:{git_sha}"
            b_res = container_engine.build(project_root, image_tag, cfile)
            stages.append(
                StageResult(
                    name="5. Pack",
                    status="passed" if b_res.success else "failed",
                    duration_sec=round(time.perf_counter() - t0, 3),
                    message=f"{container_engine.engine} built {image_tag}" if b_res.success else "Image build failed",
                    logs=(b_res.stdout + "\n" + b_res.stderr).strip(),
                )
            )
            if not b_res.success:
                failed = True
        except Exception as exc:
            stages.append(StageResult(name="5. Pack", status="failed", duration_sec=round(time.perf_counter() - t0, 3), message="Container engine error", logs=str(exc)))
            failed = True

    # Stage 6: Deploy
    if not failed:
        if skip_deploy or config.deploy.target == "none" or not container_engine or not image_tag:
            stages.append(StageResult(name="6. Deploy", status="skipped", duration_sec=0.0, message="Deploy skipped"))
        else:
            t0 = time.perf_counter()
            env_file = project_root / config.environment.env_file
            ok, msg, d_res = deploy_local(
                engine=container_engine,
                project_root=project_root,
                container_name=f"autoci-{config.project.name.lower()}",
                image_tag=image_tag,
                host_port=config.deploy.host_port,
                container_port=config.deploy.container_port,
                env_file=env_file if env_file.exists() else None,
                health_endpoint=config.tests.custom_scripts.health_endpoint,
            )
            if ok:
                deploy_url = msg
            stages.append(
                StageResult(
                    name="6. Deploy",
                    status="passed" if ok else "failed",
                    duration_sec=round(time.perf_counter() - t0, 3),
                    message=f"Live at {msg}" if ok else "Deploy failed",
                    logs=(msg + "\n" + d_res.stdout + "\n" + d_res.stderr).strip(),
                )
            )
            if not ok:
                failed = True

    return RunResult(
        run_id=run_id,
        project_name=config.project.name,
        framework=profile.framework,
        timestamp=timestamp,
        git_sha=git_sha,
        status="failed" if failed else "passed",
        duration_sec=round(time.perf_counter() - overall_start, 3),
        image_tag=image_tag,
        deploy_url=deploy_url,
        stages=stages,
    )