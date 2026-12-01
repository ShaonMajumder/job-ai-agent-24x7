import json
import os
import subprocess
import threading
import time
import winsound
from pathlib import Path
from typing import Any

import db

SPOKEN_PHRASES: dict[str, str | None] = {
    "scheduling_request": "Reply for Scheduling Interview",
    "scheduled_interview": "Reply to Sceduled Interview",
    "job_offer": "new job offer",
    "business_offer": "new business offer",
    "other": None,
}

DEFAULT_ALARM_WAV = Path("data") / "job_offer_alarm.wav"
DEFAULT_ACK_SIGNAL_FILE = Path("data") / "stop_alarm.signal"


def _load_alert_config() -> dict[str, Any]:
    """Load optional alert settings from config module or environment."""
    cfg_dict: dict[str, Any] = {
        "voice_rate": int(os.getenv("ALERT_VOICE_RATE", "0")),
        "voice_volume": int(os.getenv("ALERT_VOICE_VOLUME", "100")),
        "alarm_loop_interval_sec": float(os.getenv("JOB_OFFER_ALARM_INTERVAL_SEC", "4.0")),
        "alarm_wav_path": Path(os.getenv("JOB_OFFER_ALARM_WAV", str(DEFAULT_ALARM_WAV))),
        "ack_signal_path": Path(os.getenv("JOB_OFFER_ACK_SIGNAL", str(DEFAULT_ACK_SIGNAL_FILE))),
    }
    try:
        import config as cfg  # type: ignore

        for key in list(cfg_dict.keys()):
            upper_key = key.upper()
            if hasattr(cfg, upper_key):
                val = getattr(cfg, upper_key)
                if key in {"alarm_wav_path", "ack_signal_path"} and val is not None:
                    cfg_dict[key] = Path(val)
                elif val is not None:
                    cfg_dict[key] = val
    except ImportError:
        pass

    cfg_dict["voice_volume"] = max(0, min(100, int(cfg_dict["voice_volume"])))
    cfg_dict["voice_rate"] = max(-10, min(10, int(cfg_dict["voice_rate"])))
    cfg_dict["alarm_loop_interval_sec"] = max(0.5, float(cfg_dict["alarm_loop_interval_sec"]))
    return cfg_dict


def resolve_spoken_phrase(category: str, explicit_phrase: str | None = None) -> str | None:
    """Return the exact voice alert phrase for a category."""
    if explicit_phrase and explicit_phrase.strip():
        return explicit_phrase.strip()
    return SPOKEN_PHRASES.get((category or "other").strip().lower())


def speak_phrase(
    phrase: str,
    *,
    rate: int = 0,
    volume: int = 100,
    timeout_sec: float = 15.0,
) -> bool:
    """Speak a text phrase locally on Windows using PowerShell System.Speech."""
    text = (phrase or "").strip()
    if not text:
        return False

    clamped_rate = max(-10, min(10, int(rate)))
    clamped_volume = max(0, min(100, int(volume)))

    # Pass text safely via environment variable so quotes/special chars never break PS syntax
    ps_script = (
        "Add-Type -AssemblyName System.Speech; "
        "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
        f"$s.Volume = {clamped_volume}; "
        f"$s.Rate = {clamped_rate}; "
        "$phrase = [Environment]::GetEnvironmentVariable('ALERT_SPOKEN_PHRASE', 'Process'); "
        "if (-not [string]::IsNullOrWhiteSpace($phrase)) { $s.Speak($phrase) }"
    )

    env = os.environ.copy()
    env["ALERT_SPOKEN_PHRASE"] = text

    try:
        completed = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", ps_script],
            env=env,
            capture_output=True,
            text=True,
            timeout=timeout_sec,
            check=False,
        )
        return completed.returncode == 0
    except Exception:
        return False


def _play_loud_tone_once(wav_path: Path | None = None) -> None:
    """Play a loud alert sound via winsound (WAV file if present, otherwise urgent system/beep)."""
    if wav_path and wav_path.is_file():
        try:
            winsound.PlaySound(str(wav_path), winsound.SND_FILENAME)
            return
        except Exception:
            pass

    # Fallback loud pattern using winsound MessageBeep + Beep
    try:
        winsound.MessageBeep(winsound.MB_ICONHAND)
    except Exception:
        pass

    for freq, duration_ms in ((1450, 260), (1900, 260), (1450, 320)):
        try:
            winsound.Beep(freq, duration_ms)
        except Exception:
            break


def trigger_category_alert(
    db_path: Path | str,
    *,
    message_id: str,
    category: str,
    spoken_phrase: str | None = None,
    mark_spoken_in_db: bool = True,
) -> str | None:
    """Speak the alert phrase for an email category and mark alarm_spoken in SQLite."""
    phrase = resolve_spoken_phrase(category, spoken_phrase)
    if not phrase:
        return None

    cfg = _load_alert_config()
    cat_norm = (category or "").strip().lower()

    if cat_norm == "business_offer":
        _play_loud_tone_once(cfg["alarm_wav_path"])

    spoken_ok = speak_phrase(
        phrase,
        rate=cfg["voice_rate"],
        volume=cfg["voice_volume"],
    )

    if cat_norm == "job_offer":
        _play_loud_tone_once(cfg["alarm_wav_path"])

    if mark_spoken_in_db and spoken_ok and message_id:
        db.mark_email_alarm_spoken(db_path, message_id, phrase)

    return phrase


def acknowledge_job_offer_alarm(
    db_path: Path | str,
    message_id: str,
    ack_signal_path: Path | str | None = None,
) -> bool:
    """Accept/stop a job-offer alarm in SQLite and write an immediate stop signal file."""
    updated = db.accept_email_alarm(db_path, message_id)
    sig_path = Path(ack_signal_path) if ack_signal_path else _load_alert_config()["ack_signal_path"]
    sig_path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "acknowledged_at": db.utc_now(),
        "message_id": (message_id or "").strip(),
    }
    sig_path.write_text(json.dumps(payload), encoding="utf-8")
    return updated


def _consume_stop_signal(ack_signal_path: Path) -> bool:
    """Return True and remove signal file if an external stop/accept signal was written."""
    if ack_signal_path.exists():
        try:
            ack_signal_path.unlink()
        except Exception:
            pass
        return True
    return False


def run_job_offer_alarm_loop(
    db_path: Path | str,
    *,
    stop_event: threading.Event | None = None,
    poll_interval_sec: float | None = None,
    max_cycles: int | None = None,
    play_audio: bool = True,
) -> int:
    """
    Continuously loop loud alarm + 'new job offer' voice while unaccepted job offers exist.
    Stops immediately when all job_offer rows have alarm_accepted == 1 or stop_event is set.
    """
    cfg = _load_alert_config()
    interval = (
        max(0.5, float(poll_interval_sec))
        if poll_interval_sec is not None
        else cfg["alarm_loop_interval_sec"]
    )
    ack_signal_path: Path = cfg["ack_signal_path"]
    wav_path: Path = cfg["alarm_wav_path"]

    cycles = 0
    while True:
        if stop_event is not None and stop_event.is_set():
            break
        if max_cycles is not None and cycles >= max_cycles:
            break

        _consume_stop_signal(ack_signal_path)
        unaccepted = db.get_unaccepted_job_offers(db_path)
        if not unaccepted:
            break

        cycles += 1
        for item in unaccepted:
            if stop_event is not None and stop_event.is_set():
                return cycles
            if _consume_stop_signal(ack_signal_path):
                if not db.get_unaccepted_job_offers(db_path):
                    return cycles

            msg_id = str(item.get("message_id") or "")
            phrase = resolve_spoken_phrase("job_offer", item.get("spoken_phrase")) or "new job offer"

            if play_audio:
                _play_loud_tone_once(wav_path)
                spoken = speak_phrase(
                    phrase,
                    rate=cfg["voice_rate"],
                    volume=cfg["voice_volume"],
                )
                _play_loud_tone_once(wav_path)
                if spoken and msg_id:
                    db.mark_email_alarm_spoken(db_path, msg_id, phrase)

        # Sleep in short increments so acceptance or stop_event halts quickly
        slept = 0.0
        while slept < interval:
            if stop_event is not None and stop_event.is_set():
                return cycles
            if _consume_stop_signal(ack_signal_path):
                break
            if not db.get_unaccepted_job_offers(db_path):
                return cycles
            step = min(0.25, interval - slept)
            time.sleep(step)
            slept += step

    return cycles


class JobOfferAlarmManager:
    """Background thread controller for persistent job-offer alarms."""

    def __init__(
        self,
        db_path: Path | str,
        *,
        poll_interval_sec: float | None = None,
        play_audio: bool = True,
    ) -> None:
        self.db_path = Path(db_path)
        self.poll_interval_sec = poll_interval_sec
        self.play_audio = play_audio
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(
            target=run_job_offer_alarm_loop,
            args=(self.db_path,),
            kwargs={
                "stop_event": self._stop_event,
                "poll_interval_sec": self.poll_interval_sec,
                "play_audio": self.play_audio,
            },
            name="JobOfferAlarmLoop",
            daemon=True,
        )
        self._thread.start()

    def stop(self, join_timeout: float = 3.0) -> None:
        self._stop_event.set()
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=join_timeout)

    def accept_offer(self, message_id: str) -> bool:
        updated = acknowledge_job_offer_alarm(self.db_path, message_id)
        if not db.get_unaccepted_job_offers(self.db_path):
            self._stop_event.set()
        return updated

    @property
    def is_running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()
