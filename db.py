import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def get_conn(db_path: Path | str) -> sqlite3.Connection:
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=30.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def _connect(db_path: Path | str) -> sqlite3.Connection:
    return get_conn(db_path)


def init_db(db_path: Path | str) -> None:
    """Initialize circular and email_alerts tables, indexes, and missing columns."""
    with _connect(db_path) as conn:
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
            );

            CREATE INDEX IF NOT EXISTS idx_email_alerts_category ON email_alerts(category);
            CREATE INDEX IF NOT EXISTS idx_email_alerts_alarm_accepted ON email_alerts(alarm_accepted);
            CREATE INDEX IF NOT EXISTS idx_email_alerts_created_at ON email_alerts(created_at);
            """
        )

        existing_cols = {
            row["name"]
            for row in conn.execute("PRAGMA table_info(email_alerts)").fetchall()
        }
        expected_cols: dict[str, str] = {
            "thread_id": "TEXT",
            "sender": "TEXT",
            "subject": "TEXT",
            "received_at": "TEXT",
            "category": "TEXT NOT NULL DEFAULT 'other'",
            "proposed_times_json": "TEXT NOT NULL DEFAULT '[]'",
            "role_summary": "TEXT",
            "offer_summary": "TEXT",
            "extracted_details_json": "TEXT NOT NULL DEFAULT '{}'",
            "spoken_phrase": "TEXT",
            "alarm_spoken": "INTEGER NOT NULL DEFAULT 0",
            "alarm_accepted": "INTEGER NOT NULL DEFAULT 0",
            "reply_status": "TEXT NOT NULL DEFAULT 'none'",
            "created_at": "TEXT NOT NULL DEFAULT ''",
            "updated_at": "TEXT NOT NULL DEFAULT ''",
            "accepted_at": "TEXT",
        }
        for col_name, col_def in expected_cols.items():
            if col_name not in existing_cols:
                conn.execute(f"ALTER TABLE email_alerts ADD COLUMN {col_name} {col_def}")
        conn.commit()


def is_seen(db_path: Path | str, url: str) -> bool:
    with get_conn(db_path) as conn:
        row = conn.execute("SELECT 1 FROM circulars WHERE url = ?", (url,)).fetchone()
        return row is not None


def record_source(db_path: Path | str, url: str, source_key: str) -> None:
    with get_conn(db_path) as conn:
        conn.execute(
            "INSERT OR IGNORE INTO circular_sources (circular_url, source_key) VALUES (?, ?)",
            (url, source_key),
        )


def insert_circular(db_path: Path | str, data: dict, source_key: str) -> None:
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


def get_pending_circulars(db_path: Path | str) -> list[dict]:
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


def mark_circulars_sent(db_path: Path | str, urls: list[str], output_path: str) -> None:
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


def is_email_processed(db_path: Path | str, message_id: str) -> bool:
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
    msg_id = str(record.get("message_id") or "").strip()
    if not msg_id:
        return None
    init_db(db_path)
    now = utc_now()

    category_val = str(record.get("category") or "other").strip().lower()
    summary_fallback = record.get("summary")
    role_summary = record.get("role_summary") or (
        summary_fallback if category_val in {"scheduling_request", "scheduled_interview"} else None
    )
    offer_summary = record.get("offer_summary") or (
        summary_fallback if category_val in {"job_offer", "business_offer"} else None
    )

    proposed_times = record.get("proposed_times")
    if isinstance(proposed_times, str):
        proposed_times_json = proposed_times
    elif proposed_times is not None:
        proposed_times_json = json.dumps(proposed_times, ensure_ascii=False)
    else:
        proposed_times_json = str(record.get("proposed_times_json") or "[]")

    extracted_details = record.get("extracted_details")
    if isinstance(extracted_details, str):
        extracted_details_json = extracted_details
    else:
        extracted_details_json = json.dumps(extracted_details or {}, ensure_ascii=False)

    accepted_flag = (
        record.get("alarm_accepted")
        if record.get("alarm_accepted") is not None
        else record.get("alarm_acknowledged")
    )

    with _connect(db_path) as conn:
        cols = {row["name"] for row in conn.execute("PRAGMA table_info(email_alerts)").fetchall()}
        insert_cols = [
            "message_id",
            "thread_id",
            "sender",
            "subject",
            "received_at",
            "category",
            "proposed_times_json",
            "role_summary",
            "offer_summary",
            "extracted_details_json",
            "spoken_phrase",
            "alarm_spoken",
            "alarm_accepted",
            "reply_status",
            "created_at",
            "updated_at",
            "accepted_at",
        ]
        vals: list[Any] = [
            msg_id,
            record.get("thread_id"),
            record.get("sender") or "",
            record.get("subject") or "(no subject)",
            record.get("received_at"),
            category_val,
            proposed_times_json,
            role_summary,
            offer_summary,
            extracted_details_json,
            record.get("spoken_phrase"),
            int(record.get("alarm_spoken") or 0),
            int(accepted_flag or 0),
            str(record.get("reply_status") or "none"),
            record.get("created_at") or now,
            record.get("updated_at") or now,
            record.get("accepted_at"),
        ]
        if "first_seen_at" in cols:
            insert_cols.append("first_seen_at")
            vals.append(record.get("first_seen_at") or now)

        placeholders = ", ".join("?" for _ in insert_cols)
        col_sql = ", ".join(insert_cols)
        cur = conn.execute(
            f"INSERT OR IGNORE INTO email_alerts ({col_sql}) VALUES ({placeholders})",
            vals,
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