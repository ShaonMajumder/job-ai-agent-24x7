import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _connect(db_path: Path | str) -> sqlite3.Connection:
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=30.0)
    conn.row_factory = sqlite3.Row
    return conn


def init_db(db_path: Path | str) -> None:
    """Ensure the email_alerts table and indexes exist without altering existing tables."""
    with _connect(db_path) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS email_alerts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                message_id TEXT NOT NULL UNIQUE,
                thread_id TEXT,
                sender TEXT,
                subject TEXT,
                received_at TEXT,
                category TEXT NOT NULL DEFAULT 'other',
                proposed_times_json TEXT NOT NULL DEFAULT '[]',
                role_summary TEXT,
                offer_summary TEXT,
                extracted_details_json TEXT NOT NULL DEFAULT '{}',
                spoken_phrase TEXT,
                alarm_spoken INTEGER NOT NULL DEFAULT 0,
                alarm_accepted INTEGER NOT NULL DEFAULT 0,
                reply_status TEXT NOT NULL DEFAULT 'none',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                accepted_at TEXT
            )
            """
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_email_alerts_category ON email_alerts(category)"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_email_alerts_alarm_accepted ON email_alerts(alarm_accepted)"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_email_alerts_created_at ON email_alerts(created_at)"
        )
        conn.commit()


def is_email_processed(db_path: Path | str, message_id: str) -> bool:
    """Return True if an email with this message_id is already stored in email_alerts."""
    msg_id = (message_id or "").strip()
    if not msg_id:
        return False
    init_db(db_path)
    with _connect(db_path) as conn:
        row = conn.execute(
            "SELECT 1 FROM email_alerts WHERE message_id = ? LIMIT 1",
            (msg_id,),
        ).fetchone()
        return row is not None


def insert_email_alert(db_path: Path | str, record: dict[str, Any]) -> int | None:
    """Insert a classified email alert record; returns new row ID or None if duplicate."""
    msg_id = str(record.get("message_id") or "").strip()
    if not msg_id:
        return None
    init_db(db_path)
    now = utc_now()

    proposed_times = record.get("proposed_times")
    if isinstance(proposed_times, str):
        proposed_times_json = proposed_times
    else:
        proposed_times_json = json.dumps(proposed_times or [], ensure_ascii=False)

    extracted_details = record.get("extracted_details")
    if isinstance(extracted_details, str):
        extracted_details_json = extracted_details
    else:
        extracted_details_json = json.dumps(extracted_details or {}, ensure_ascii=False)

    with _connect(db_path) as conn:
        cur = conn.execute(
            """
            INSERT OR IGNORE INTO email_alerts (
                message_id,
                thread_id,
                sender,
                subject,
                received_at,
                category,
                proposed_times_json,
                role_summary,
                offer_summary,
                extracted_details_json,
                spoken_phrase,
                alarm_spoken,
                alarm_accepted,
                reply_status,
                created_at,
                updated_at,
                accepted_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                msg_id,
                record.get("thread_id"),
                record.get("sender"),
                record.get("subject"),
                record.get("received_at"),
                str(record.get("category") or "other").strip().lower(),
                proposed_times_json,
                record.get("role_summary"),
                record.get("offer_summary"),
                extracted_details_json,
                record.get("spoken_phrase"),
                int(record.get("alarm_spoken") or 0),
                int(record.get("alarm_accepted") or 0),
                str(record.get("reply_status") or "none"),
                record.get("created_at") or now,
                record.get("updated_at") or now,
                record.get("accepted_at"),
            ),
        )
        conn.commit()
        if cur.rowcount and cur.rowcount > 0:
            return int(cur.lastrowid)
        return None


def _row_to_alert_dict(row: sqlite3.Row) -> dict[str, Any]:
    item = dict(row)
    try:
        item["proposed_times"] = json.loads(item.get("proposed_times_json") or "[]")
    except Exception:
        item["proposed_times"] = []
    try:
        item["extracted_details"] = json.loads(item.get("extracted_details_json") or "{}")
    except Exception:
        item["extracted_details"] = {}
    return item


def get_unaccepted_job_offers(db_path: Path | str) -> list[dict[str, Any]]:
    """Return all job_offer alerts that have not yet been accepted (alarm_accepted == 0)."""
    init_db(db_path)
    with _connect(db_path) as conn:
        rows = conn.execute(
            """
            SELECT *
            FROM email_alerts
            WHERE category = 'job_offer' AND alarm_accepted = 0
            ORDER BY id ASC
            """
        ).fetchall()
        return [_row_to_alert_dict(r) for r in rows]


def get_recent_email_alerts(db_path: Path | str, limit: int = 100) -> list[dict[str, Any]]:
    """Return most recent email_alerts rows ordered newest first."""
    init_db(db_path)
    safe_limit = max(1, int(limit))
    with _connect(db_path) as conn:
        rows = conn.execute(
            """
            SELECT *
            FROM email_alerts
            ORDER BY id DESC
            LIMIT ?
            """,
            (safe_limit,),
        ).fetchall()
        return [_row_to_alert_dict(r) for r in rows]


def mark_email_alarm_spoken(
    db_path: Path | str,
    message_id: str,
    spoken_phrase: str | None = None,
) -> bool:
    """Mark alarm_spoken = 1 (and optionally set spoken_phrase) for a message_id."""
    msg_id = (message_id or "").strip()
    if not msg_id:
        return False
    init_db(db_path)
    now = utc_now()
    with _connect(db_path) as conn:
        if spoken_phrase:
            cur = conn.execute(
                """
                UPDATE email_alerts
                SET alarm_spoken = 1, spoken_phrase = ?, updated_at = ?
                WHERE message_id = ?
                """,
                (spoken_phrase, now, msg_id),
            )
        else:
            cur = conn.execute(
                """
                UPDATE email_alerts
                SET alarm_spoken = 1, updated_at = ?
                WHERE message_id = ?
                """,
                (now, msg_id),
            )
        conn.commit()
        return (cur.rowcount or 0) > 0


def accept_email_alarm(db_path: Path | str, message_id: str) -> bool:
    """Mark alarm_accepted = 1 and record accepted_at for a job offer / email alert."""
    msg_id = (message_id or "").strip()
    if not msg_id:
        return False
    init_db(db_path)
    now = utc_now()
    with _connect(db_path) as conn:
        cur = conn.execute(
            """
            UPDATE email_alerts
            SET alarm_accepted = 1, accepted_at = ?, updated_at = ?
            WHERE message_id = ?
            """,
            (now, now, msg_id),
        )
        conn.commit()
        return (cur.rowcount or 0) > 0


def update_email_reply_status(
    db_path: Path | str,
    message_id: str,
    reply_status: str,
) -> bool:
    """Update reply_status (e.g., 'none', 'replied', 'dismissed') for a message_id."""
    msg_id = (message_id or "").strip()
    if not msg_id:
        return False
    init_db(db_path)
    now = utc_now()
    with _connect(db_path) as conn:
        cur = conn.execute(
            """
            UPDATE email_alerts
            SET reply_status = ?, updated_at = ?
            WHERE message_id = ?
            """,
            (str(reply_status or "none").strip(), now, msg_id),
        )
        conn.commit()
        return (cur.rowcount or 0) > 0
