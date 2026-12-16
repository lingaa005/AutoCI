import ast
from pathlib import Path
from typing import Optional

from autoci.detectors.base import (
    BaseDetector,
    detect_db_and_migrations,
    discover_tests,
    extract_imports,
    has_containerfile,
    iter_python_files,
    read_dependencies,
)
from autoci.models import ProjectProfile


class FlaskDetector(BaseDetector):
    name = "flask"

    def _find_entrypoint(self, root: Path) -> Optional[str]:
        candidates = [root / "app.py", root / "wsgi.py", root / "main.py", root / "run.py"]
        ordered = [p for p in candidates if p.exists()] + [
            p for p in iter_python_files(root) if p not in candidates
        ]

        for py_file in ordered:
            if "flask" not in extract_imports(py_file):
                continue
            try:
                tree = ast.parse(py_file.read_text(encoding="utf-8-sig", errors="ignore"))
            except SyntaxError:
                continue

            module = py_file.relative_to(root).with_suffix("").as_posix().replace("/", ".")
            for node in ast.walk(tree):
                if isinstance(node, ast.FunctionDef) and node.name == "create_app":
                    return f"{module}:create_app()"
                if isinstance(node, ast.Assign) and isinstance(node.value, ast.Call):
                    func = node.value.func
                    func_name = func.id if isinstance(func, ast.Name) else getattr(func, "attr", "")
                    if func_name == "Flask" and node.targets and isinstance(node.targets[0], ast.Name):
                        return f"{module}:{node.targets[0].id}"
        return None

    def detect(self, root: Path) -> Optional[ProjectProfile]:
        dep_file, deps = read_dependencies(root)
        entrypoint = self._find_entrypoint(root)

        if "flask" not in deps and entrypoint is None:
            return None

        db_driver, migration_tool = detect_db_and_migrations(root, deps)
        has_pytest, custom_tests = discover_tests(root)

        return ProjectProfile(
            name=root.name,
            root_dir=str(root.resolve()),
            framework="flask",
            entrypoint=entrypoint or "app:app",
            default_port=5000,
            dependency_file=dep_file,
            db_driver=db_driver,
            migration_tool=migration_tool,
            has_pytest=has_pytest,
            custom_request_tests=custom_tests,
            has_dockerfile=has_containerfile(root),
        )

    def get_start_command(self, profile: ProjectProfile, python_bin: str) -> list[str]:
        ep = profile.entrypoint or "app:app"
        return [python_bin, "-m", "flask", "--app", ep, "run", "--host", "127.0.0.1", "--port", str(profile.default_port)]
