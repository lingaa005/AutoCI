from pathlib import Path
import yaml

from autoci.models import (
    AutoCIConfig,
    CustomScriptsSection,
    DatabaseSection,
    DeploySection,
    ProjectProfile,
    ProjectSection,
    PytestSection,
    TestsSection,
)


def build_default_config(profile: ProjectProfile) -> AutoCIConfig:
    migrate_cmd = "auto"
    if profile.migration_tool == "flask-migrate":
        migrate_cmd = "flask db upgrade"
    elif profile.migration_tool == "alembic":
        migrate_cmd = "alembic upgrade head"

    return AutoCIConfig(
        project=ProjectSection(
            name=profile.name,
            framework=profile.framework,
            entrypoint=profile.entrypoint or "auto",
            port=profile.default_port,
        ),
        database=DatabaseSection(
            enabled=profile.db_driver is not None or profile.migration_tool is not None,
            driver=profile.db_driver,
            migrate_cmd=migrate_cmd,
        ),
        tests=TestsSection(
            pytest=PytestSection(enabled=profile.has_pytest),
            custom_scripts=CustomScriptsSection(
                enabled=bool(profile.custom_request_tests) or True,
                auto_discover=True,
                paths=profile.custom_request_tests,
                health_endpoint="/openapi.json" if profile.framework == "fastapi" else "/health",
            ),
        ),
        deploy=DeploySection(
            target="local",
            host_port=profile.default_port,
            container_port=profile.default_port,
        ),
    )


def save_config(config: AutoCIConfig, config_path: Path) -> Path:
    data = config.model_dump()
    config_path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    return config_path


def load_config(config_path: Path) -> AutoCIConfig:
    raw = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    return AutoCIConfig.model_validate(raw)
