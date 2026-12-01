import sqlite3
from datetime import datetime, timezone
from pathlib import Path


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def get_conn(db_path: Path) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def init_db(db_path: Path) -> None:
    with get_conn(db_path) as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS circulars (
                url TEXT PRIMARY KEY,
                title TEXT,
                organization TEXT,
                roles_summary TEXT,
                deadline_text TEXT,
                apply_info TEXT,
                one_line_summary TEXT,
                first_seen_at TEXT NOT NULL,
                digest_status TEXT NOT NULL DEFAULT 'pending',
                sent_at TEXT
            );

            CREATE TABLE IF NOT EXISTS circular_sources (
                circular_url TEXT NOT NULL,
                source_key TEXT NOT NULL,
                PRIMARY KEY (circular_url, source_key),
                FOREIGN KEY (circular_url) REFERENCES circulars(url) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS digest_runs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                generated_at TEXT NOT NULL,
                item_count INTEGER NOT NULL,
                output_path TEXT NOT NULL
            );
            """
        )


def is_seen(db_path: Path, url: str) -> bool:
    with get_conn(db_path) as conn:
        row = conn.execute("SELECT 1 FROM circulars WHERE url = ?", (url,)).fetchone()
        return row is not None


def record_source(db_path: Path, url: str, source_key: str) -> None:
    with get_conn(db_path) as conn:
        conn.execute(
            "INSERT OR IGNORE INTO circular_sources (circular_url, source_key) VALUES (?, ?)",
            (url, source_key),
        )


def insert_circular(db_path: Path, data: dict, source_key: str) -> None:
    with get_conn(db_path) as conn:
        conn.execute(
            """
            INSERT OR IGNORE INTO circulars (
                url, title, organization, roles_summary, deadline_text,
                apply_info, one_line_summary, first_seen_at, digest_status
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'pending')
            """,
            (
                data["url"],
                data.get("title"),
                data.get("organization"),
                data.get("roles_summary"),
                data.get("deadline_text"),
                data.get("apply_info"),
                data.get("one_line_summary"),
                utc_now(),
            ),
        )
        conn.execute(
            "INSERT OR IGNORE INTO circular_sources (circular_url, source_key) VALUES (?, ?)",
            (data["url"], source_key),
        )


def get_pending_circulars(db_path: Path) -> list[dict]:
    with get_conn(db_path) as conn:
        rows = conn.execute(
            """
            SELECT c.*, GROUP_CONCAT(cs.source_key, ', ') AS matched_feeds
            FROM circulars c
            LEFT JOIN circular_sources cs ON cs.circular_url = c.url
            WHERE c.digest_status = 'pending'
            GROUP BY c.url
            ORDER BY c.first_seen_at ASC
            """
        ).fetchall()
        return [dict(r) for r in rows]


def mark_circulars_sent(db_path: Path, urls: list[str], output_path: str) -> None:
    if not urls:
        return
    now = utc_now()
    placeholders = ",".join("?" for _ in urls)
    with get_conn(db_path) as conn:
        conn.execute(
            f"UPDATE circulars SET digest_status = 'sent', sent_at = ? WHERE url IN ({placeholders})",
            [now, *urls],
        )
        conn.execute(
            "INSERT INTO digest_runs (generated_at, item_count, output_path) VALUES (?, ?, ?)",
            (now, len(urls), output_path),
        )
