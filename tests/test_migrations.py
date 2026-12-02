from __future__ import annotations

import json
import os
import sqlite3
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_old_records_database_is_stamped_upgraded_and_keeps_records(tmp_path):
    db_path = tmp_path / "old.db"
    connection = sqlite3.connect(db_path)
    connection.executescript(
        """
        CREATE TABLE records (
            id TEXT PRIMARY KEY,
            created_at TEXT NOT NULL,
            status TEXT NOT NULL,
            summary TEXT NOT NULL,
            result_json TEXT NOT NULL,
            input_json TEXT NOT NULL,
            source_text TEXT NOT NULL DEFAULT ''
        );
        """
    )
    connection.execute(
        "INSERT INTO records VALUES (?, ?, ?, ?, ?, ?, ?)",
        (
            "legacy-1",
            "2026-11-01T09:00:00",
            "partial",
            "旧版记录仍在",
            json.dumps({"title": "旧记录"}, ensure_ascii=False),
            "{}",
            "旧输入",
        ),
    )
    connection.commit()
    connection.close()

    env = {**os.environ, "GRANT_BINDER_DB": str(db_path), "GRANT_BINDER_ATTACHMENTS": str(tmp_path / "attachments")}
    completed = subprocess.run(
        [sys.executable, "-m", "grant_binder", "doctor"],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stdout + completed.stderr

    connection = sqlite3.connect(db_path)
    tables = {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert "records" in tables
    assert "call_versions" in tables
    assert "requirements" in tables
    assert "submission_checks" in tables
    assert "grant_reviews" in tables
    record = connection.execute("SELECT id, summary FROM records").fetchone()
    assert record == ("legacy-1", "旧版记录仍在")
    assert connection.execute("SELECT COUNT(*) FROM call_versions").fetchone()[0] == 2
    assert connection.execute("SELECT COUNT(*) FROM requirements").fetchone()[0] == 14
    connection.close()
