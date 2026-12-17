import ast
import re
import tomllib
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Optional

from autoci.models import ProjectProfile

IGNORE_DIRS = {".venv", "venv", ".git", "__pycache__", "node_modules", ".autoci", "dist", "build"}
HTTP_CLIENT_LIBS = {"requests", "httpx", "urllib"}
DB_DRIVERS = {
    "psycopg2": "postgresql",
    "psycopg2-binary": "postgresql",
    "psycopg": "postgresql",
    "asyncpg": "postgresql",
    "pymysql": "mysql",
    "mysqlclient": "mysql",
    "aiosqlite": "sqlite",
    "sqlalchemy": "sqlalchemy",
    "flask-sqlalchemy": "sqlalchemy",
    "pymongo": "mongodb",
}


def _extract_pkg_name(spec: str) -> str:
    clean = spec.strip().split("#")[0].strip()
    if not clean or clean.startswith("-"):
        return ""
    return re.split(r"[=<>!~\[\s;@]", clean)[0].lower()


def read_dependencies(root: Path) -> tuple[Optional[str], set[str]]:
    deps: set[str] = set()
    req_file = root / "requirements.txt"
    pyproject_file = root / "pyproject.toml"

    if req_file.exists():
        for line in req_file.read_text(encoding="utf-8-sig", errors="ignore").splitlines():
            pkg = _extract_pkg_name(line)
            if pkg:
                deps.add(pkg)
        return "requirements.txt", deps

    if pyproject_file.exists():
        try:
            data = tomllib.loads(pyproject_file.read_text(encoding="utf-8-sig", errors="ignore"))
        except (tomllib.TOMLDecodeError, OSError):
            return "pyproject.toml", deps

        project = data.get("project", {})
        for item in project.get("dependencies", []):
            if isinstance(item, str):
                pkg = _extract_pkg_name(item)
                if pkg:
                    deps.add(pkg)

        for group in project.get("optional-dependencies", {}).values():
            if isinstance(group, list):
                for item in group:
                    if isinstance(item, str):
                        pkg = _extract_pkg_name(item)
                        if pkg:
                            deps.add(pkg)

        for group in data.get("dependency-groups", {}).values():
            if isinstance(group, list):
                for item in group:
                    if isinstance(item, str):
                        pkg = _extract_pkg_name(item)
                        if pkg:
                            deps.add(pkg)

        poetry_deps = data.get("tool", {}).get("poetry", {}).get("dependencies", {})
        if isinstance(poetry_deps, dict):
            for name in poetry_deps:
                if name.lower() != "python":
                    deps.add(name.lower())

        return "pyproject.toml", deps

    return None, deps


def iter_python_files(root: Path) -> list[Path]:
    files: list[Path] = []
    for path in root.rglob("*.py"):
        if any(part in IGNORE_DIRS for part in path.parts):
            continue
        files.append(path)
    return files


def extract_imports(py_file: Path) -> set[str]:
    imports: set[str] = set()
    try:
        tree = ast.parse(py_file.read_text(encoding="utf-8-sig", errors="ignore"))
    except (SyntaxError, ValueError, OSError):
        return imports

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imports.add(alias.name.split(".")[0].lower())
        elif isinstance(node, ast.ImportFrom) and node.module:
            imports.add(node.module.split(".")[0].lower())
    return imports


def detect_db_and_migrations(root: Path, deps: set[str]) -> tuple[Optional[str], Optional[str]]:
    db_driver = None
    for pkg, name in DB_DRIVERS.items():
        if pkg in deps:
            db_driver = name
            break

    migration_tool = None
    if (root / "migrations" / "env.py").exists() or "flask-migrate" in deps:
        migration_tool = "flask-migrate"
    elif (root / "alembic.ini").exists() or "alembic" in deps:
        migration_tool = "alembic"

    return db_driver, migration_tool


def discover_tests(root: Path) -> tuple[bool, list[str]]:
    has_pytest = False
    custom_request_tests: list[str] = []

    for py_file in iter_python_files(root):
        rel = py_file.relative_to(root).as_posix()
        name = py_file.name.lower()
        imports = extract_imports(py_file)

        is_test_named = (
            name.startswith("test_")
            or name.endswith("_test.py")
            or "check" in name
            or "smoke" in name
            or "api_test" in name
        )

        if "pytest" in imports or (name.startswith("test_") and not (imports & HTTP_CLIENT_LIBS)):
            has_pytest = True

        if is_test_named and (imports & HTTP_CLIENT_LIBS) and "pytest" not in imports:
            custom_request_tests.append(rel)

    return has_pytest, sorted(custom_request_tests)


def has_containerfile(root: Path) -> bool:
    return (root / "Dockerfile").exists() or (root / "Containerfile").exists()


class BaseDetector(ABC):
    name: str = "base"

    @abstractmethod
    def detect(self, root: Path) -> Optional[ProjectProfile]:
        pass

    @abstractmethod
    def get_start_command(self, profile: ProjectProfile, python_bin: str) -> list[str]:
        pass