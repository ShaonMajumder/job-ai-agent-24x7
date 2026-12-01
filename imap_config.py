import os
from pathlib import Path


def _env_str(name: str, default: str = "") -> str:
    val = os.getenv(name)
    return val.strip() if val is not None else default


def _env_int(name: str, default: int) -> int:
    val = os.getenv(name)
    if val is None or not val.strip():
        return default
    try:
        return int(val.strip())
    except ValueError:
        return default


def _env_float(name: str, default: float) -> float:
    val = os.getenv(name)
    if val is None or not val.strip():
        return default
    try:
        return float(val.strip())
    except ValueError:
        return default


def _env_bool(name: str, default: bool) -> bool:
    val = os.getenv(name)
    if val is None or not val.strip():
        return default
    return val.strip().lower() in {"1", "true", "yes", "on"}


# Non-secret IMAP defaults (override with environment variables or a local .env file)
IMAP_HOST: str = _env_str("IMAP_HOST", "imap.gmail.com")
IMAP_PORT: int = _env_int("IMAP_PORT", 993)
IMAP_USERNAME: str = _env_str("IMAP_USERNAME", "")
IMAP_PASSWORD: str = _env_str("IMAP_PASSWORD", "")
IMAP_USE_SSL: bool = _env_bool("IMAP_USE_SSL", True)
IMAP_MAILBOX: str = _env_str("IMAP_MAILBOX", "INBOX") or "INBOX"
IMAP_POLL_INTERVAL_SEC: float = max(10.0, _env_float("IMAP_POLL_INTERVAL_SEC", 90.0))
IMAP_MAX_MESSAGES_PER_POLL: int = max(1, _env_int("IMAP_MAX_MESSAGES_PER_POLL", 25))
IMAP_UNSEEN_ONLY: bool = _env_bool("IMAP_UNSEEN_ONLY", True)
IMAP_MARK_SEEN: bool = _env_bool("IMAP_MARK_SEEN", False)
INBOX_MAX_BODY_CHARS: int = max(500, _env_int("INBOX_MAX_BODY_CHARS", 3500))
IMAP_SOCKET_TIMEOUT_SEC: float = max(5.0, _env_float("IMAP_SOCKET_TIMEOUT_SEC", 30.0))

# Optional TTS & persistent job-offer alarm settings
ALERT_VOICE_RATE: int = max(-10, min(10, _env_int("ALERT_VOICE_RATE", 0)))
ALERT_VOICE_VOLUME: int = max(0, min(100, _env_int("ALERT_VOICE_VOLUME", 100)))
JOB_OFFER_ALARM_INTERVAL_SEC: float = max(0.5, _env_float("JOB_OFFER_ALARM_INTERVAL_SEC", 4.0))
JOB_OFFER_ALARM_WAV: Path = Path(_env_str("JOB_OFFER_ALARM_WAV", str(Path("data") / "job_offer_alarm.wav")))
JOB_OFFER_ACK_SIGNAL: Path = Path(_env_str("JOB_OFFER_ACK_SIGNAL", str(Path("data") / "stop_alarm.signal")))
