from typing import Literal, Optional
from pydantic import BaseModel, Field

FrameworkType = Literal["flask", "fastapi", "unknown"]


class ProjectProfile(BaseModel):
    name: str
    root_dir: str
    framework: FrameworkType = "unknown"
    entrypoint: Optional[str] = None
    default_port: int = 8000
    dependency_file: Optional[str] = None
    db_driver: Optional[str] = None
    migration_tool: Optional[str] = None
    has_pytest: bool = False
    custom_request_tests: list[str] = Field(default_factory=list)
    has_dockerfile: bool = False


class CommandResult(BaseModel):
    command: list[str]
    returncode: int
    stdout: str
    stderr: str
    duration_sec: float
    success: bool


class ProjectSection(BaseModel):
    name: str
    framework: str = "auto"
    entrypoint: str = "auto"
    port: int = 8000


class EnvironmentSection(BaseModel):
    manager: str = "auto"
    env_file: str = ".env"
    install_cmd: str = "auto"


class DatabaseSection(BaseModel):
    enabled: bool = False
    driver: Optional[str] = None
    prompt_if_missing: bool = True
    save_to_env: bool = True
    migrate_cmd: str = "auto"


class PytestSection(BaseModel):
    enabled: bool = True
    args: list[str] = Field(default_factory=lambda: ["-v"])


class CustomScriptsSection(BaseModel):
    enabled: bool = True
    auto_discover: bool = True
    paths: list[str] = Field(default_factory=list)
    health_endpoint: str = "/health"
    startup_timeout_sec: int = 15


class TestsSection(BaseModel):
    pytest: PytestSection = Field(default_factory=PytestSection)
    custom_scripts: CustomScriptsSection = Field(default_factory=CustomScriptsSection)


class ContainerSection(BaseModel):
    engine: str = "auto"
    dockerfile: str = "auto"
    tag_strategy: str = "git-sha"


class DeploySection(BaseModel):
    target: str = "local"
    host_port: int = 8000
    container_port: int = 8000


class ReportsSection(BaseModel):
    output_dir: str = ".autoci/reports"
    open_browser: bool = False


class AutoCIConfig(BaseModel):
    project: ProjectSection
    environment: EnvironmentSection = Field(default_factory=EnvironmentSection)
    database: DatabaseSection = Field(default_factory=DatabaseSection)
    tests: TestsSection = Field(default_factory=TestsSection)
    container: ContainerSection = Field(default_factory=ContainerSection)
    deploy: DeploySection = Field(default_factory=DeploySection)
    reports: ReportsSection = Field(default_factory=ReportsSection)


class TestCaseResult(BaseModel):
    name: str
    kind: Literal["pytest", "custom_requests"]
    passed: bool
    duration_sec: float
    stdout: str = ""
    stderr: str = ""
    returncode: int = 0


class TestSuiteResult(BaseModel):
    passed: bool
    total: int
    failed: int
    duration_sec: float
    cases: list[TestCaseResult] = Field(default_factory=list)

class StageResult(BaseModel):
    name: str
    status: Literal["passed", "failed", "skipped"]
    duration_sec: float
    message: str = ""
    logs: str = ""


class RunResult(BaseModel):
    run_id: str
    project_name: str
    framework: str
    timestamp: str
    git_sha: str = "nogit"
    status: Literal["passed", "failed"]
    duration_sec: float
    image_tag: Optional[str] = None
    deploy_url: Optional[str] = None
    run_type: Literal["pipeline", "test"] = "pipeline"
    report_path: Optional[str] = None
    stages: list[StageResult] = Field(default_factory=list)