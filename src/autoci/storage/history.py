import json
import sqlite3
from pathlib import Path
from typing import Optional

from autoci.models import RunResult


class HistoryStore:
    def __init__(self, project_root: Path) -> None:
        self.db_dir = project_root / ".autoci"
        self.db_dir.mkdir(parents=True, exist_ok=True)
        self.db_path = self.db_dir / "history.db"
        self._init_db()

    def _init_db(self) -> None:
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS runs (
                    run_id TEXT PRIMARY KEY,
                    project_name TEXT,
                    framework TEXT,
                    timestamp TEXT,
                    git_sha TEXT,
                    status TEXT,
                    duration_sec REAL,
                    image_tag TEXT,
                    deploy_url TEXT,
                    payload_json TEXT
                )
                """
            )

    def save_run(self, run: RunResult) -> None:
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO runs
                (run_id, project_name, framework, timestamp, git_sha, status, duration_sec, image_tag, deploy_url, payload_json)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    run.run_id,
                    run.project_name,
                    run.framework,
                    run.timestamp,
                    run.git_sha,
                    run.status,
                    run.duration_sec,
                    run.image_tag,
                    run.deploy_url,
                    run.model_dump_json(),
                ),
            )

    def list_runs(self, limit: int = 20, run_type: Optional[str] = None) -> list[RunResult]:
        with sqlite3.connect(self.db_path) as conn:
            rows = conn.execute(
                "SELECT payload_json FROM runs ORDER BY timestamp DESC"
            ).fetchall()
        runs = [RunResult.model_validate(json.loads(r[0])) for r in rows]
        if run_type and run_type != "all":
            runs = [r for r in runs if r.run_type == run_type]
        return runs[:limit]

    def get_by_id(self, run_id: str) -> Optional[RunResult]:
        with sqlite3.connect(self.db_path) as conn:
            row = conn.execute(
                "SELECT payload_json FROM runs WHERE run_id = ? OR run_id LIKE ? ORDER BY timestamp DESC LIMIT 1",
                (run_id, f"{run_id}%"),
            ).fetchone()
        return RunResult.model_validate(json.loads(row[0])) if row else None

    def get_latest(self, run_type: Optional[str] = None) -> Optional[RunResult]:
        runs = self.list_runs(limit=1, run_type=run_type)
        return runs[0] if runs else None