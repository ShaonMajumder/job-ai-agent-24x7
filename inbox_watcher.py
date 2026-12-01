import email
import imaplib
import logging
import os
import re
import time
from dataclasses import dataclass
from email.header import decode_header, make_header
from email.message import Message
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, Callable, Iterable

import alert_engine
import db
import inbox_classifier

logger = logging.getLogger(__name__)


@dataclass
class InboxMessage:
    """Normalized representation of an email fetched from the inbox."""

    message_id: str
    sender: str
    subject: str
    body_text: str
    thread_id: str | None = None
    received_at: str | None = None


@dataclass
class ImapConfig:
    """Read-only IMAP connection and polling settings."""

    host: str = ""
    port: int = 993
    username: str = ""
    password: str = ""
    use_ssl: bool = True
    mailbox: str = "INBOX"
    poll_interval_sec: float = 90.0
    max_messages_per_poll: int = 25
    unseen_only: bool = True
    mark_seen: bool = False
    max_body_chars: int = 3500
    socket_timeout_sec: float = 30.0


class _HTMLTextExtractor(HTMLParser):
    """Strip HTML tags cleanly while preserving basic line breaks."""

    _BLOCK_TAGS = frozenset({"p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "hr", "table"})

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._chunks: list[str] = []
        self._skip_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = (tag or "").lower()
        if t in {"style", "script"}:
            self._skip_depth += 1
            return
        if self._skip_depth == 0 and t in self._BLOCK_TAGS:
            self._chunks.append("\n")

    def handle_endtag(self, tag: str) -> None:
        t = (tag or "").lower()
        if t in {"style", "script"} and self._skip_depth > 0:
            self._skip_depth -= 1
            return
        if self._skip_depth == 0 and t in self._BLOCK_TAGS:
            self._chunks.append("\n")

    def handle_data(self, data: str) -> None:
        if self._skip_depth == 0 and data:
            self._chunks.append(data)

    def get_text(self) -> str:
        raw = "".join(self._chunks)
        raw = re.sub(r"\r\n?", "\n", raw)
        raw = re.sub(r"[ \t]+", " ", raw)
        raw = re.sub(r"\n{3,}", "\n\n", raw)
        return raw.strip()


def html_to_text(html_content: str) -> str:
    if not html_content:
        return ""
    parser = _HTMLTextExtractor()
    try:
        parser.feed(html_content)
        parser.close()
        return parser.get_text()
    except Exception:
        cleaned = re.sub(r"<[^>]+>", " ", html_content)
        cleaned = re.sub(r"\s+", " ", cleaned)
        return cleaned.strip()


def decode_mime_header(raw_value: str | None) -> str:
    if not raw_value:
        return ""
    try:
        decoded = str(make_header(decode_header(raw_value)))
        return re.sub(r"\s+", " ", decoded).strip()
    except Exception:
        return re.sub(r"\s+", " ", str(raw_value)).strip()


def _decode_payload(part: Message) -> str:
    payload = part.get_payload(decode=True)
    if payload is None:
        raw = part.get_payload()
        return raw if isinstance(raw, str) else ""
    charset = part.get_content_charset() or "utf-8"
    for enc in (charset, "utf-8", "latin-1"):
        try:
            return payload.decode(enc, errors="replace")
        except LookupError:
            continue
    return payload.decode("utf-8", errors="replace")


def extract_body_text(msg: Message) -> str:
    """Extract clean plain text from a single or multipart email.message.Message."""
    plain_parts: list[str] = []
    html_parts: list[str] = []

    if msg.is_multipart():
        for part in msg.walk():
            disposition = (part.get_content_disposition() or "").lower()
            if disposition == "attachment":
                continue
            if part.is_multipart():
                continue
            ctype = part.get_content_type().lower()
            decoded = _decode_payload(part)
            if not decoded.strip():
                continue
            if ctype == "text/plain":
                plain_parts.append(decoded)
            elif ctype == "text/html":
                html_parts.append(html_to_text(decoded))
    else:
        ctype = msg.get_content_type().lower()
        decoded = _decode_payload(msg)
        if decoded.strip():
            if ctype == "text/html":
                html_parts.append(html_to_text(decoded))
            else:
                plain_parts.append(decoded)

    combined = "\n\n".join(p.strip() for p in plain_parts if p.strip())
    if not combined and html_parts:
        combined = "\n\n".join(h.strip() for h in html_parts if h.strip())

    combined = re.sub(r"\r\n?", "\n", combined)
    combined = re.sub(r"\n{3,}", "\n\n", combined)
    return combined.strip()


def normalize_received_at(raw_date: str | None) -> str | None:
    if not raw_date:
        return None
    cleaned = raw_date.strip()
    try:
        dt = parsedate_to_datetime(cleaned)
        return dt.isoformat()
    except Exception:
        return cleaned


def extract_thread_id(msg: Message) -> str | None:
    """Derive a stable thread identifier from X-GM-THRID, Thread-Index, References, or In-Reply-To."""
    for header_name in ("X-GM-THRID", "Thread-Topic", "References", "In-Reply-To"):
        val = msg.get(header_name)
        if val:
            decoded = decode_mime_header(str(val)).strip()
            if header_name in {"References", "In-Reply-To"}:
                tokens = re.findall(r"<[^>]+>|\S+", decoded)
                if tokens:
                    return tokens[0][:255]
            elif decoded:
                return decoded[:255]
    return None


def parse_email_message(
    raw_bytes: bytes,
    *,
    fallback_uid: str | None = None,
    max_body_chars: int = 3500,
) -> InboxMessage:
    """Parse raw RFC822 bytes into a normalized InboxMessage."""
    msg = email.message_from_bytes(raw_bytes)
    raw_msg_id = decode_mime_header(msg.get("Message-ID"))
    uid_part = (fallback_uid or "").strip()
    message_id = raw_msg_id.strip() if raw_msg_id.strip() else (f"imap-uid:{uid_part}" if uid_part else "")

    sender = decode_mime_header(msg.get("From"))
    subject = decode_mime_header(msg.get("Subject")) or "(no subject)"
    received_at = normalize_received_at(decode_mime_header(msg.get("Date")))
    thread_id = extract_thread_id(msg)
    body_text = extract_body_text(msg)

    if max_body_chars > 0 and len(body_text) > max_body_chars:
        body_text = body_text[:max_body_chars].rstrip() + "\n...[truncated]"

    return InboxMessage(
        message_id=message_id,
        sender=sender,
        subject=subject,
        body_text=body_text,
        thread_id=thread_id,
        received_at=received_at,
    )


def load_imap_config() -> ImapConfig:
    """Load IMAP poller settings from config module or environment variables."""
    cfg_obj = ImapConfig(
        host=os.getenv("IMAP_HOST", "").strip(),
        port=int(os.getenv("IMAP_PORT", "993")),
        username=os.getenv("IMAP_USERNAME", "").strip(),
        password=os.getenv("IMAP_PASSWORD", ""),
        use_ssl=os.getenv("IMAP_USE_SSL", "true").strip().lower() not in {"0", "false", "no"},
        mailbox=os.getenv("IMAP_MAILBOX", "INBOX").strip() or "INBOX",
        poll_interval_sec=max(10.0, float(os.getenv("IMAP_POLL_INTERVAL_SEC", "90"))),
        max_messages_per_poll=max(1, int(os.getenv("IMAP_MAX_MESSAGES_PER_POLL", "25"))),
        unseen_only=os.getenv("IMAP_UNSEEN_ONLY", "true").strip().lower() not in {"0", "false", "no"},
        mark_seen=os.getenv("IMAP_MARK_SEEN", "false").strip().lower() in {"1", "true", "yes"},
        max_body_chars=max(500, int(os.getenv("INBOX_MAX_BODY_CHARS", "3500"))),
        socket_timeout_sec=max(5.0, float(os.getenv("IMAP_SOCKET_TIMEOUT_SEC", "30"))),
    )

    try:
        import config as cfg  # type: ignore

        mapping = {
            "host": "IMAP_HOST",
            "port": "IMAP_PORT",
            "username": "IMAP_USERNAME",
            "password": "IMAP_PASSWORD",
            "use_ssl": "IMAP_USE_SSL",
            "mailbox": "IMAP_MAILBOX",
            "poll_interval_sec": "IMAP_POLL_INTERVAL_SEC",
            "max_messages_per_poll": "IMAP_MAX_MESSAGES_PER_POLL",
            "unseen_only": "IMAP_UNSEEN_ONLY",
            "mark_seen": "IMAP_MARK_SEEN",
            "max_body_chars": "INBOX_MAX_BODY_CHARS",
            "socket_timeout_sec": "IMAP_SOCKET_TIMEOUT_SEC",
        }
        for attr, const_name in mapping.items():
            if hasattr(cfg, const_name):
                val = getattr(cfg, const_name)
                if val is not None:
                    setattr(cfg_obj, attr, val)
    except ImportError:
        pass

    return cfg_obj


def fetch_imap_messages(imap_cfg: ImapConfig) -> list[InboxMessage]:
    """Connect to IMAP server, fetch recent/unseen messages, and return parsed InboxMessage items."""
    if not imap_cfg.host or not imap_cfg.username or not imap_cfg.password:
        raise ValueError(
            "IMAP configuration incomplete: set IMAP_HOST, IMAP_USERNAME, and IMAP_PASSWORD."
        )

    messages: list[InboxMessage] = []
    client: imaplib.IMAP4 | imaplib.IMAP4_SSL | None = None
    t_start = time.monotonic()

    try:
        logger.info(
            "Connecting to IMAP %s:%s (ssl=%s, timeout=%.1fs)...",
            imap_cfg.host,
            imap_cfg.port,
            imap_cfg.use_ssl,
            imap_cfg.socket_timeout_sec,
        )
        if imap_cfg.use_ssl:
            client = imaplib.IMAP4_SSL(
                imap_cfg.host,
                imap_cfg.port,
                timeout=imap_cfg.socket_timeout_sec,
            )
        else:
            client = imaplib.IMAP4(
                imap_cfg.host,
                imap_cfg.port,
                timeout=imap_cfg.socket_timeout_sec,
            )

        client.login(imap_cfg.username, imap_cfg.password)
        status, _ = client.select(imap_cfg.mailbox, readonly=not imap_cfg.mark_seen)
        if status != "OK":
            raise RuntimeError(f"Failed to select IMAP mailbox '{imap_cfg.mailbox}': {status}")

        criteria = "UNSEEN" if imap_cfg.unseen_only else "ALL"
        logger.info("Searching IMAP mailbox '%s' with criteria='%s'...", imap_cfg.mailbox, criteria)
        typ, data = client.uid("search", None, criteria)
        if typ != "OK" or not data or not data[0]:
            logger.info("IMAP search returned 0 matching UIDs in %.2fs.", time.monotonic() - t_start)
            return []

        uids = data[0].split()
        total_found = len(uids)
        if imap_cfg.max_messages_per_poll > 0 and len(uids) > imap_cfg.max_messages_per_poll:
            uids = uids[-imap_cfg.max_messages_per_poll :]

        logger.info(
            "IMAP search found %d UID(s); fetching up to %d message(s)...",
            total_found,
            len(uids),
        )

        for idx, uid_bytes in enumerate(uids, start=1):
            uid_str = uid_bytes.decode("ascii", errors="ignore").strip()
            if not uid_str:
                continue

            fetch_spec = "(RFC822)" if imap_cfg.mark_seen else "(BODY.PEEK[])"
            fetch_typ, msg_data = client.uid("fetch", uid_str, fetch_spec)
            if fetch_typ != "OK" or not msg_data:
                logger.warning("IMAP fetch failed for UID %s (status=%s).", uid_str, fetch_typ)
                continue

            raw_rfc822: bytes | None = None
            for item in msg_data:
                if isinstance(item, tuple) and len(item) >= 2 and isinstance(item[1], bytes):
                    raw_rfc822 = item[1]
                    break

            if raw_rfc822:
                parsed = parse_email_message(
                    raw_rfc822,
                    fallback_uid=uid_str,
                    max_body_chars=imap_cfg.max_body_chars,
                )
                if parsed.message_id:
                    messages.append(parsed)
                    logger.info(
                        "Fetched [%d/%d] UID=%s id=%s subject=%r",
                        idx,
                        len(uids),
                        uid_str,
                        parsed.message_id[:40],
                        parsed.subject[:60],
                    )

        logger.info("IMAP fetch complete: %d message(s) parsed in %.2fs.", len(messages), time.monotonic() - t_start)

    finally:
        if client is not None:
            try:
                client.logout()
            except Exception:
                pass

    return messages


def process_inbox_messages(
    db_path: Path | str,
    messages: Iterable[InboxMessage],
    *,
    classifier_fn: Callable[[InboxMessage], inbox_classifier.EmailClassificationResult] | None = None,
    batch_classifier_fn: Callable[[list[dict[str, str]]], list[inbox_classifier.EmailClassificationResult]] | None = None,
    alert_fn: Callable[[Path | str, InboxMessage, inbox_classifier.EmailClassificationResult], str | None] | None = None,
    trigger_alerts: bool = True,
    batch_size: int = 5,
) -> list[dict[str, Any]]:
    """
    1. Deduplicate fetched messages against SQLite.
    2. Run preclassify_batch first so obvious noise becomes category="other" immediately.
    3. Send remaining non-noise messages in batches of up to 5 (sender + subject) to the LLM.
    4. Persist records and trigger alerts for non-'other' categories.
    """
    db.init_db(db_path)
    msg_list = list(messages)
    processed_records: list[dict[str, Any]] = []
    skipped_existing = 0
    chunk_size = max(1, int(batch_size))

    def _default_alert(
        target_db: Path | str,
        msg: InboxMessage,
        result: inbox_classifier.EmailClassificationResult,
    ) -> str | None:
        return alert_engine.trigger_category_alert(
            target_db,
            message_id=msg.message_id,
            category=result.category,
            spoken_phrase=result.spoken_phrase,
            mark_spoken_in_db=True,
        )

    alert_cb = alert_fn or _default_alert
    logger.info("Evaluating %d fetched message(s) against SQLite (%s)...", len(msg_list), db_path)

    unseen_msgs: list[InboxMessage] = []
    for idx, msg in enumerate(msg_list, start=1):
        msg_id = (msg.message_id or "").strip()
        if not msg_id:
            logger.warning(
                "Skipping inbox message [%d/%d] with empty message_id and subject '%s'.",
                idx,
                len(msg_list),
                msg.subject,
            )
            continue
        if db.is_email_processed(db_path, msg_id):
            skipped_existing += 1
            logger.debug("Skipping already processed inbox message: %s", msg_id)
            continue
        unseen_msgs.append(msg)

    if not unseen_msgs:
        logger.info(
            "Message processing summary: 0 newly classified, %d skipped (already in DB).",
            skipped_existing,
        )
        return []

    pre_inputs = [
        {"sender": m.sender, "subject": m.subject, "body_text": m.body_text}
        for m in unseen_msgs
    ]
    pre_results = inbox_classifier.preclassify_batch(pre_inputs)

    resolved_pairs: list[tuple[InboxMessage, inbox_classifier.EmailClassificationResult]] = []
    llm_candidates: list[tuple[InboxMessage, dict[str, str]]] = []
    noise_count = 0

    for msg, pre_res in zip(unseen_msgs, pre_results):
        if pre_res is not None:
            noise_count += 1
            resolved_pairs.append((msg, pre_res))
        else:
            llm_candidates.append(
                (msg, {"sender": msg.sender or "", "subject": msg.subject or ""})
            )

    logger.info(
        "Pre-filter complete: %d immediate 'other' noise item(s), %d candidate(s) for LLM batching.",
        noise_count,
        len(llm_candidates),
    )

    for start in range(0, len(llm_candidates), chunk_size):
        chunk = llm_candidates[start : start + chunk_size]
        chunk_msgs = [pair[0] for pair in chunk]
        chunk_payloads = [pair[1] for pair in chunk]
        logger.info(
            "Sending LLM batch [%d..%d] of %d candidate(s) (sender + subject)...",
            start + 1,
            start + len(chunk),
            len(llm_candidates),
        )
        try:
            if batch_classifier_fn is not None:
                batch_res = batch_classifier_fn(chunk_payloads)
            elif classifier_fn is not None:
                batch_res = [classifier_fn(m) for m in chunk_msgs]
            else:
                batch_res = inbox_classifier.classify_email_batch(chunk_payloads, timeout=180.0)
        except Exception as exc:
            logger.warning(
                "Batch LLM classification failed for [%d..%d]; skipping batch: %s",
                start + 1,
                start + len(chunk),
                exc,
            )
            continue

        for m, r in zip(chunk_msgs, batch_res):
            logger.info(
                "LLM batch result -> subject=%r category=%s confidence=%.2f",
                m.subject[:60],
                r.category,
                r.confidence,
            )
            resolved_pairs.append((m, r))

    for msg, classification in resolved_pairs:
        msg_id = (msg.message_id or "").strip()
        record_dict = inbox_classifier.to_email_alert_record(
            message_id=msg_id,
            sender=msg.sender,
            subject=msg.subject,
            classification=classification,
            thread_id=msg.thread_id,
            received_at=msg.received_at,
            reply_status="none",
        )
        try:
            inserted_id = db.insert_email_alert(db_path, record_dict)
        except Exception as exc:
            logger.warning("Failed inserting alert for message '%s': %s", msg_id[:40], exc)
            continue
        if inserted_id is None:
            logger.warning("Insert returned None (duplicate/ignored) for message: %s", msg_id[:40])
            continue

        record_dict["id"] = inserted_id
        spoken_phrase = None
        if trigger_alerts and classification.category != "other":
            logger.info(
                "Triggering alert for message '%s' (category=%s)...",
                msg_id[:40],
                classification.category,
            )
            spoken_phrase = alert_cb(db_path, msg, classification)
            if spoken_phrase:
                record_dict["alarm_spoken"] = 1
                record_dict["spoken_phrase"] = spoken_phrase

        processed_records.append(record_dict)
        logger.info(
            "Processed inbox message '%s' -> category=%s, phrase=%s",
            msg_id[:40],
            classification.category,
            spoken_phrase or "none",
        )

    logger.info(
        "Message processing summary: %d newly classified, %d skipped (already in DB).",
        len(processed_records),
        skipped_existing,
    )
    return processed_records


def dump_messages_to_text_file(
    messages: Iterable[InboxMessage],
    dump_path: Path | str = Path("logs") / "fetched_emails_debug.txt",
) -> Path:
    """Append fetched emails in readable text format to a debug file for inspection."""
    out_path = Path(dump_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    lines: list[str] = []
    for msg in messages:
        lines.append("=" * 72)
        lines.append(f"Message-ID : {msg.message_id}")
        lines.append(f"Thread-ID  : {msg.thread_id or 'None'}")
        lines.append(f"From       : {msg.sender}")
        lines.append(f"Subject    : {msg.subject}")
        lines.append(f"Date       : {msg.received_at or 'None'}")
        lines.append("-" * 72)
        lines.append(msg.body_text or "(empty body)")
        lines.append("")
    if lines:
        with out_path.open("a", encoding="utf-8") as fh:
            fh.write("\n".join(lines) + "\n")
    return out_path


def poll_inbox_once(
    db_path: Path | str,
    imap_cfg: ImapConfig | None = None,
    *,
    classifier_fn: Callable[[InboxMessage], inbox_classifier.EmailClassificationResult] | None = None,
    alert_fn: Callable[[Path | str, InboxMessage, inbox_classifier.EmailClassificationResult], str | None] | None = None,
    trigger_alerts: bool = True,
    debug_dump_path: Path | str | None = None,
) -> list[dict[str, Any]]:
    """Run one IMAP inbox poll cycle and process any unseen messages."""
    cfg = imap_cfg or load_imap_config()
    fetched = fetch_imap_messages(cfg)
    resolved_dump = debug_dump_path if debug_dump_path is not None else os.getenv("INBOX_DEBUG_DUMP_PATH", "").strip()
    if resolved_dump and fetched:
        try:
            dumped = dump_messages_to_text_file(fetched, resolved_dump)
            logger.info("Dumped %d fetched email(s) to debug text file: %s", len(fetched), dumped)
        except Exception as exc:
            logger.warning("Failed to write inbox debug text dump: %s", exc)
    return process_inbox_messages(
        db_path,
        fetched,
        classifier_fn=classifier_fn,
        alert_fn=alert_fn,
        trigger_alerts=trigger_alerts,
    )


def run_inbox_poll_loop(
    db_path: Path | str,
    *,
    imap_cfg: ImapConfig | None = None,
    poll_interval_sec: float | None = None,
    max_cycles: int | None = None,
    stop_flag: Callable[[], bool] | None = None,
    trigger_alerts: bool = True,
) -> int:
    """Poll the inbox continuously on a schedule until stopped."""
    cfg = imap_cfg or load_imap_config()
    interval = max(5.0, float(poll_interval_sec if poll_interval_sec is not None else cfg.poll_interval_sec))

    cycles = 0
    while True:
        if stop_flag is not None and stop_flag():
            break
        if max_cycles is not None and cycles >= max_cycles:
            break

        cycles += 1
        try:
            poll_inbox_once(db_path, cfg, trigger_alerts=trigger_alerts)
        except Exception as exc:
            logger.error("Inbox poll cycle %d failed: %s", cycles, exc)

        if max_cycles is not None and cycles >= max_cycles:
            break

        slept = 0.0
        while slept < interval:
            if stop_flag is not None and stop_flag():
                return cycles
            step = min(0.5, interval - slept)
            time.sleep(step)
            slept += step

    return cycles
