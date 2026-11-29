"""SQLite persistence for discovered jobs and application tracking."""
from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any, Dict, List, Optional

DB_PATH = Path(__file__).resolve().parent / "data" / "applications.db"


def _connect(db_path: Optional[str] = None) -> sqlite3.Connection:
    path = Path(db_path) if db_path else DB_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=20)
    conn.row_factory = sqlite3.Row
    return conn


def init_db(db_path: Optional[str] = None) -> None:
    with _connect(db_path) as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS jobs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                job_key TEXT NOT NULL UNIQUE,
                title TEXT NOT NULL,
                company TEXT DEFAULT '',
                location TEXT DEFAULT '',
                work_mode TEXT DEFAULT 'Unspecified',
                source TEXT DEFAULT '',
                url TEXT NOT NULL,
                posted_at TEXT DEFAULT '',
                snippet TEXT DEFAULT '',
                match_score REAL DEFAULT 0,
                matched_skills TEXT DEFAULT '',
                missing_skills TEXT DEFAULT '',
                status TEXT DEFAULT 'Saved',
                notes TEXT DEFAULT '',
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
        """)
        conn.execute("CREATE INDEX IF NOT EXISTS idx_jobs_status ON jobs(status)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_jobs_score ON jobs(match_score)")


def save_job(job: Dict[str, Any], db_path: Optional[str] = None) -> int:
    """Insert or refresh a job without overwriting an existing application status."""
    init_db(db_path)
    job_key = str(job.get("job_key") or job.get("url") or "").strip()
    if not job_key:
        raise ValueError("A job_key or URL is required.")
    with _connect(db_path) as conn:
        conn.execute("""
            INSERT INTO jobs (
                job_key, title, company, location, work_mode, source, url,
                posted_at, snippet, match_score, matched_skills, missing_skills
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(job_key) DO UPDATE SET
                title=excluded.title, company=excluded.company,
                location=excluded.location, work_mode=excluded.work_mode,
                source=excluded.source, url=excluded.url,
                posted_at=excluded.posted_at, snippet=excluded.snippet,
                match_score=excluded.match_score,
                matched_skills=excluded.matched_skills,
                missing_skills=excluded.missing_skills,
                updated_at=CURRENT_TIMESTAMP
        """, (
            job_key, str(job.get("title", "Untitled role")),
            str(job.get("company", "")), str(job.get("location", "")),
            str(job.get("work_mode", "Unspecified")), str(job.get("source", "")),
            str(job.get("url", "")), str(job.get("posted_at", "")),
            str(job.get("snippet", "")), float(job.get("match_score", 0) or 0),
            ", ".join(job.get("matched_skills", [])) if isinstance(job.get("matched_skills"), list) else str(job.get("matched_skills", "")),
            ", ".join(job.get("missing_skills", [])) if isinstance(job.get("missing_skills"), list) else str(job.get("missing_skills", "")),
        ))
        row = conn.execute("SELECT id FROM jobs WHERE job_key=?", (job_key,)).fetchone()
        return int(row["id"])


def list_jobs(status: Optional[str] = None, db_path: Optional[str] = None) -> List[Dict[str, Any]]:
    init_db(db_path)
    with _connect(db_path) as conn:
        if status and status != "All":
            rows = conn.execute(
                "SELECT * FROM jobs WHERE status=? ORDER BY match_score DESC, created_at DESC",
                (status,),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM jobs ORDER BY match_score DESC, created_at DESC"
            ).fetchall()
        return [dict(row) for row in rows]


def update_application(job_id: int, status: str, notes: str = "",
                       db_path: Optional[str] = None) -> bool:
    allowed = {"Saved", "Applied", "Interview", "Offer", "Rejected", "Not Interested"}
    if status not in allowed:
        raise ValueError(f"Status must be one of: {', '.join(sorted(allowed))}")
    init_db(db_path)
    with _connect(db_path) as conn:
        cur = conn.execute("""
            UPDATE jobs SET status=?, notes=?, updated_at=CURRENT_TIMESTAMP WHERE id=?
        """, (status, notes, int(job_id)))
        return cur.rowcount > 0
