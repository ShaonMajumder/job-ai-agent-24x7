import argparse
import logging
import os
import signal
import sys
import threading
import time
from pathlib import Path
from typing import Any

import alert_engine
import db
import desktop_alarm_ui
import inbox_watcher

DEFAULT_DB_PATH = Path("data") / "circulars.db"
DEFAULT_INBOX_LOG_PATH = Path("logs") / "inbox_daemon.log"


def _resolve_default_db_path() -> Path:
    env_db = os.getenv("AGENT_DB_PATH", "").strip()
    if env_db:
        return Path(env_db)
    try:
        import config as cfg  # type: ignore

        if hasattr(cfg, "DB_PATH") and getattr(cfg, "DB_PATH"):
            return Path(getattr(cfg, "DB_PATH"))
    except ImportError:
        pass
    return DEFAULT_DB_PATH


def _resolve_default_log_path() -> Path:
    env_log = os.getenv("INBOX_DAEMON_LOG_PATH", "").strip()
    if env_log:
        return Path(env_log)
    try:
        import config as cfg  # type: ignore

        if hasattr(cfg, "LOG_PATH") and getattr(cfg, "LOG_PATH"):
            return Path(getattr(cfg, "LOG_PATH")).parent / "inbox_daemon.log"
    except ImportError:
        pass
    return DEFAULT_INBOX_LOG_PATH


def _configure_logging(log_path: Path) -> logging.Logger:
    log_path.parent.mkdir(parents=True, exist_ok=True)
    d_logger = logging.getLogger("inbox_daemon")
    d_logger.setLevel(logging.INFO)
    d_logger.propagate = False
    if not d_logger.handlers:
        formatter = logging.Formatter(
            "%(asctime)s [%(levelname)s] %(name)s: %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        )
        stream_handler = logging.StreamHandler(sys.stdout)
        stream_handler.setFormatter(formatter)
        d_logger.addHandler(stream_handler)

        file_handler = logging.FileHandler(log_path, encoding="utf-8")
        file_handler.setFormatter(formatter)
        d_logger.addHandler(file_handler)

    for sub_name in ("inbox_watcher", "inbox_classifier", "alert_engine"):
        sub_logger = logging.getLogger(sub_name)
        sub_logger.setLevel(logging.INFO)
        if not sub_logger.handlers:
            for h in d_logger.handlers:
                sub_logger.addHandler(h)

    return d_logger


class InboxAlertDaemon:
    """Dedicated daemon wiring inbox_watcher, alert_engine, and desktop_alarm_ui."""

    def __init__(
        self,
        db_path: Path | str = DEFAULT_DB_PATH,
        *,
        inbox_poll_interval_sec: float | None = None,
        alarm_poll_interval_sec: float | None = None,
        play_audio: bool = True,
        imap_cfg: inbox_watcher.ImapConfig | None = None,
        logger: logging.Logger | None = None,
    ) -> None:
        self.db_path = Path(db_path)
        self.imap_cfg = imap_cfg or inbox_watcher.load_imap_config()
        self.inbox_poll_interval_sec = max(
            10.0,
            float(
                inbox_poll_interval_sec
                if inbox_poll_interval_sec is not None
                else self.imap_cfg.poll_interval_sec
            ),
        )
        self.alarm_poll_interval_sec = alarm_poll_interval_sec
        self.play_audio = play_audio
        self.logger = logger or logging.getLogger("inbox_daemon")

        self._stop_event = threading.Event()
        self._poller_thread: threading.Thread | None = None
        self._alarm_manager = alert_engine.JobOfferAlarmManager(
            self.db_path,
            poll_interval_sec=self.alarm_poll_interval_sec,
            play_audio=self.play_audio,
        )

    def poll_once(self) -> list[dict[str, Any]]:
        if not (self.imap_cfg.host and self.imap_cfg.username and self.imap_cfg.password):
            self.logger.warning(
                "Inbox poll skipped: IMAP credentials missing (host=%r, username=%r, password_set=%s).",
                self.imap_cfg.host,
                self.imap_cfg.username,
                bool(self.imap_cfg.password),
            )
            return []

        started = time.monotonic()
        self.logger.info(
            "Starting inbox poll cycle (host=%s:%s, user=%s, mailbox=%s, unseen_only=%s).",
            self.imap_cfg.host,
            self.imap_cfg.port,
            self.imap_cfg.username,
            self.imap_cfg.mailbox,
            self.imap_cfg.unseen_only,
        )
        new_alerts = inbox_watcher.poll_inbox_once(
            self.db_path,
            self.imap_cfg,
            trigger_alerts=self.play_audio,
        )
        elapsed = time.monotonic() - started
        self.logger.info(
            "Inbox poll cycle finished in %.2fs -> %d new alert(s).",
            elapsed,
            len(new_alerts),
        )
        if any(item.get("category") == "job_offer" for item in new_alerts):
            self._alarm_manager.start()
        return new_alerts

    def _inbox_worker(self) -> None:
        self.logger.info(
            "Inbox poller started (interval=%.1fs, mailbox=%s, immediate startup poll enabled).",
            self.inbox_poll_interval_sec,
            self.imap_cfg.mailbox,
        )
        while not self._stop_event.is_set():
            try:
                self.poll_once()
            except Exception as exc:
                self.logger.error("Inbox poll cycle error: %s", exc)

            if self._stop_event.wait(timeout=self.inbox_poll_interval_sec):
                break
        self.logger.info("Inbox poller stopped.")

    def start_background(self) -> None:
        db.init_db(self.db_path)
        self._stop_event.clear()
        self._alarm_manager.start()

        if self._poller_thread is None or not self._poller_thread.is_alive():
            self._poller_thread = threading.Thread(
                target=self._inbox_worker,
                name="InboxWatcherThread",
                daemon=True,
            )
            self._poller_thread.start()

    def stop(self, join_timeout: float = 4.0) -> None:
        if self._stop_event.is_set():
            return
        self.logger.info("Stopping InboxAlertDaemon...")
        self._stop_event.set()
        self._alarm_manager.stop(join_timeout=join_timeout)
        if self._poller_thread is not None and self._poller_thread.is_alive():
            self._poller_thread.join(timeout=join_timeout)
        self.logger.info("InboxAlertDaemon stopped cleanly.")

    def run_headless(self, max_runtime_sec: float | None = None) -> None:
        self.start_background()
        start_ts = time.monotonic()
        try:
            while not self._stop_event.is_set():
                if max_runtime_sec is not None and (time.monotonic() - start_ts) >= max_runtime_sec:
                    break
                self._stop_event.wait(timeout=0.5)
        finally:
            self.stop()

    def run_with_ui(self, refresh_interval_ms: int = 1500) -> None:
        """Run background inbox poller + alarm loop with Tkinter UI on main thread."""
        self.start_background()
        try:
            win = desktop_alarm_ui.JobOfferAlarmDesktopWindow(
                self.db_path,
                refresh_interval_ms=refresh_interval_ms,
                alarm_manager=self._alarm_manager,
                play_audio=self.play_audio,
            )
            win.run()
        finally:
            self.stop()


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Dedicated Inbox Watcher & Job Offer Alarm Daemon")
    parser.add_argument(
        "--db",
        type=Path,
        default=_resolve_default_db_path(),
        help="Path to SQLite database file",
    )
    parser.add_argument(
        "--log-file",
        type=Path,
        default=_resolve_default_log_path(),
        help="Path to dedicated inbox daemon log file",
    )
    parser.add_argument(
        "--inbox-interval",
        type=float,
        default=None,
        help="Inbox polling interval in seconds",
    )
    parser.add_argument(
        "--alarm-interval",
        type=float,
        default=None,
        help="Persistent job-offer alarm loop interval in seconds",
    )
    parser.add_argument(
        "--no-audio",
        action="store_true",
        help="Disable voice speech and alarm sound playback",
    )
    parser.add_argument(
        "--ui",
        action="store_true",
        default=True,
        help="Launch the desktop Accept / Stop Alarm window on the main thread (default: enabled)",
    )
    parser.add_argument(
        "--headless",
        action="store_true",
        help="Run without opening the Tkinter desktop alarm window",
    )
    parser.add_argument(
        "--max-runtime",
        type=float,
        default=None,
        help="Optional runtime limit in seconds (headless mode)",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    d_logger = _configure_logging(args.log_file)

    daemon = InboxAlertDaemon(
        db_path=args.db,
        inbox_poll_interval_sec=args.inbox_interval,
        alarm_poll_interval_sec=args.alarm_interval,
        play_audio=not args.no_audio,
        logger=d_logger,
    )

    def _handle_exit(signum: int, _frame: Any) -> None:
        d_logger.info("Received signal %s; shutting down inbox daemon.", signum)
        daemon.stop()

    for sig_name in ("SIGINT", "SIGTERM"):
        sig = getattr(signal, sig_name, None)
        if sig is not None:
            try:
                signal.signal(sig, _handle_exit)
            except Exception:
                pass

    if args.headless:
        daemon.run_headless(max_runtime_sec=args.max_runtime)
    else:
        daemon.run_with_ui()

    return 0


if __name__ == "__main__":
    raise SystemExit(main())