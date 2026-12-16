from pathlib import Path

from autoci.detectors.base import BaseDetector, detect_db_and_migrations, discover_tests, has_containerfile, read_dependencies
from autoci.detectors.fastapi import FastAPIDetector
from autoci.detectors.flask import FlaskDetector
from autoci.models import ProjectProfile

DETECTORS: list[BaseDetector] = [
    FastAPIDetector(),
    FlaskDetector(),
]


def detect_project(root: Path) -> ProjectProfile:
    root = root.resolve()
    for detector in DETECTORS:
        profile = detector.detect(root)
        if profile is not None:
            return profile

    dep_file, deps = read_dependencies(root)
    db_driver, migration_tool = detect_db_and_migrations(root, deps)
    has_pytest, custom_tests = discover_tests(root)
    return ProjectProfile(
        name=root.name,
        root_dir=str(root),
        framework="unknown",
        dependency_file=dep_file,
        db_driver=db_driver,
        migration_tool=migration_tool,
        has_pytest=has_pytest,
        custom_request_tests=custom_tests,
        has_dockerfile=has_containerfile(root),
    )
