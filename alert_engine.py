import hashlib
import json
import os
import subprocess
import tempfile
import threading
import time
import wave
import winsound
from pathlib import Path
from typing import Any

import db

SPOKEN_PHRASES: dict[str, str | None] = {
    "scheduling_request": "Reply for Scheduling Interview",
    "scheduled_interview": "Reply to Scheduled Interview",
    "job_offer": "New job offer",
    "business_offer": "New business offer",
    "other": None,
}

DEFAULT_TTS_ENGINE = "piper"
DEFAULT_PIPER_MODEL = Path(r"E:\localAI\tts\en_US-ryan-medium.onnx")
DEFAULT_PIPER_CONFIG = Path(r"E:\localAI\tts\en_US-ryan-medium.onnx.json")
DEFAULT_KOKORO_MODEL = Path(r"E:\localAI\tts\kokoro-v1.0.onnx")
DEFAULT_KOKORO_VOICES = Path(r"E:\localAI\tts\voices-v1.0.bin")
DEFAULT_KOKORO_VOICE = "af_heart"

DEFAULT_STATIC_OFFER_PHRASE = "New job offer"
DEFAULT_STATIC_OFFER_WAV = Path("data") / "alarms" / "new_job_offer.wav"
DEFAULT_DYNAMIC_CACHE_DIR = Path("data") / "alarms" / "cache"
DEFAULT_ALARM_WAV = Path("data") / "job_offer_alarm.wav"
DEFAULT_ACK_SIGNAL_FILE = Path("data") / "stop_alarm.signal"

_PIPER_VOICE_CACHE: dict[tuple[str, str], Any] = {}
_PIPER_LOCK = threading.Lock()
_LOOP_AUDIO_ACTIVE = False
_LOOP_AUDIO_LOCK = threading.Lock()


def _load_dotenv_into_environ(dotenv_path: Path | str = ".env") -> None:
    """Load key=value pairs from .env if not already present in os.environ."""
    path = Path(dotenv_path)
    if not path.is_file():
        return
    try:
        for raw_line in path.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, val = line.split("=", 1)
            key = key.strip()
            val = val.strip().strip('"').strip("'")
            if key and key not in os.environ:
                os.environ[key] = val
    except Exception:
        pass


def _load_alert_config() -> dict[str, Any]:
    """Load TTS, pre-cache WAV, and alert timing/volume settings from .env / environment / config."""
    _load_dotenv_into_environ()

    cfg_dict: dict[str, Any] = {
        "tts_engine": os.getenv("TTS_ENGINE", DEFAULT_TTS_ENGINE).strip().lower() or DEFAULT_TTS_ENGINE,
        "piper_model_path": Path(os.getenv("PIPER_MODEL_PATH", str(DEFAULT_PIPER_MODEL))),
        "piper_config_path": Path(os.getenv("PIPER_CONFIG_PATH", str(DEFAULT_PIPER_CONFIG))),
        "kokoro_model_path": Path(os.getenv("KOKORO_MODEL_PATH", str(DEFAULT_KOKORO_MODEL))),
        "kokoro_voices_path": Path(os.getenv("KOKORO_VOICES_PATH", str(DEFAULT_KOKORO_VOICES))),
        "kokoro_voice": os.getenv("KOKORO_VOICE", DEFAULT_KOKORO_VOICE).strip() or DEFAULT_KOKORO_VOICE,
        "static_offer_phrase": os.getenv("STATIC_OFFER_PHRASE", DEFAULT_STATIC_OFFER_PHRASE).strip()
        or DEFAULT_STATIC_OFFER_PHRASE,
        "static_offer_wav": Path(os.getenv("STATIC_OFFER_WAV", str(DEFAULT_STATIC_OFFER_WAV))),
        "dynamic_cache_dir": Path(os.getenv("DYNAMIC_TTS_CACHE_DIR", str(DEFAULT_DYNAMIC_CACHE_DIR))),
        "voice_rate": int(os.getenv("ALERT_VOICE_RATE", "0")),
        "voice_volume": int(os.getenv("ALERT_VOICE_VOLUME", "100")),
        "alarm_loop_interval_sec": float(os.getenv("JOB_OFFER_ALARM_INTERVAL_SEC", "3.0")),
        "alarm_wav_path": Path(os.getenv("JOB_OFFER_ALARM_WAV", str(DEFAULT_ALARM_WAV))),
        "ack_signal_path": Path(os.getenv("JOB_OFFER_ACK_SIGNAL", str(DEFAULT_ACK_SIGNAL_FILE))),
    }
    try:
        import config as cfg  # type: ignore

        path_keys = {
            "piper_model_path",
            "piper_config_path",
            "kokoro_model_path",
            "kokoro_voices_path",
            "static_offer_wav",
            "dynamic_cache_dir",
            "alarm_wav_path",
            "ack_signal_path",
        }
        for key in list(cfg_dict.keys()):
            upper_key = key.upper()
            if hasattr(cfg, upper_key):
                val = getattr(cfg, upper_key)
                if key in path_keys and val is not None:
                    cfg_dict[key] = Path(val)
                elif val is not None:
                    cfg_dict[key] = val
    except ImportError:
        pass

    cfg_dict["tts_engine"] = str(cfg_dict["tts_engine"]).strip().lower() or DEFAULT_TTS_ENGINE
    cfg_dict["voice_volume"] = max(0, min(100, int(cfg_dict["voice_volume"])))
    cfg_dict["voice_rate"] = max(-10, min(10, int(cfg_dict["voice_rate"])))
    cfg_dict["alarm_loop_interval_sec"] = max(0.5, float(cfg_dict["alarm_loop_interval_sec"]))
    return cfg_dict


def _rate_to_length_scale(rate: int) -> float:
    """Convert ALERT_VOICE_RATE (-10..10) into Piper length_scale (lower = faster, higher = slower)."""
    clamped = max(-10, min(10, int(rate)))
    return max(0.65, min(1.5, 1.0 - (clamped * 0.03)))


def _get_piper_voice(model_path: Path, config_path: Path | None = None) -> Any:
    """Load and cache a PiperVoice instance in memory for low-latency synthesis."""
    from piper.voice import PiperVoice  # type: ignore

    resolved_cfg = config_path if (config_path and config_path.is_file()) else Path(f"{model_path}.json")
    cache_key = (str(model_path), str(resolved_cfg) if resolved_cfg.is_file() else "")
    with _PIPER_LOCK:
        voice = _PIPER_VOICE_CACHE.get(cache_key)
        if voice is None:
            if resolved_cfg.is_file():
                voice = PiperVoice.load(str(model_path), config_path=str(resolved_cfg))
            else:
                voice = PiperVoice.load(str(model_path))
            _PIPER_VOICE_CACHE[cache_key] = voice
        return voice


def _write_piper_wav(voice: Any, clean_text: str, target_wav: Path, length_scale: float) -> bool:
    """Write PCM audio from PiperVoice into target_wav across piper-tts API versions."""
    with wave.open(str(target_wav), "wb") as wav_file:
        try:
            from piper.config import SynthesisConfig  # type: ignore

            syn_cfg = SynthesisConfig(length_scale=length_scale)
            voice.synthesize_wav(clean_text, wav_file, syn_config=syn_cfg)
            return True
        except TypeError:
            pass
        except Exception:
            pass

        try:
            voice.synthesize_wav(clean_text, wav_file)
            return True
        except Exception:
            pass

        # Fallback to iterator API (voice.synthesize(text)) if synthesize_wav signature differs
        wav_file.setnchannels(1)
        wav_file.setsampwidth(2)
        wav_file.setframerate(int(getattr(voice.config, "sample_rate", 22050)))
        wrote_any = False
        for chunk in voice.synthesize(clean_text):
            pcm_bytes = getattr(chunk, "audio_int16_bytes", None)
            if pcm_bytes is None:
                audio_float = getattr(chunk, "audio_float_array", None)
                if audio_float is not None:
                    import numpy as np

                    pcm_bytes = (np.clip(audio_float, -1.0, 1.0) * 32767.0).astype(np.int16).tobytes()
            if pcm_bytes:
                wav_file.writeframes(pcm_bytes)
                wrote_any = True
        return wrote_any


def _synthesize_piper_wav(
    text: str,
    output_wav: Path,
    *,
    model_path: Path,
    config_path: Path | None = None,
    rate: int = 0,
) -> bool:
    """Synthesize speech to a WAV file using local Piper ONNX."""
    clean_text = (text or "").strip()
    if not clean_text or not model_path.is_file():
        return False

    output_wav.parent.mkdir(parents=True, exist_ok=True)
    tmp_wav = output_wav.with_suffix(f".tmp.{os.getpid()}.{threading.get_ident()}.wav")
    length_scale = _rate_to_length_scale(rate)

    try:
        voice = _get_piper_voice(model_path, config_path)
        if _write_piper_wav(voice, clean_text, tmp_wav, length_scale):
            if tmp_wav.is_file() and tmp_wav.stat().st_size > 44:
                tmp_wav.replace(output_wav)
                return True
    except Exception:
        pass
    finally:
        if tmp_wav.exists():
            try:
                tmp_wav.unlink()
            except Exception:
                pass

    return False


def _synthesize_kokoro_wav(
    text: str,
    output_wav: Path,
    *,
    model_path: Path,
    voices_path: Path,
    voice_name: str = DEFAULT_KOKORO_VOICE,
    rate: int = 0,
) -> bool:
    """Optional Kokoro-ONNX backend hook for switching later via TTS_ENGINE=kokoro."""
    clean_text = (text or "").strip()
    if not clean_text or not model_path.is_file() or not voices_path.is_file():
        return False

    try:
        import soundfile as sf  # type: ignore
        from kokoro_onnx import Kokoro  # type: ignore

        speed = max(0.7, min(1.4, 1.0 + (max(-10, min(10, int(rate))) * 0.03)))
        kokoro = Kokoro(str(model_path), str(voices_path))
        samples, sample_rate = kokoro.create(clean_text, voice=voice_name, speed=speed, lang="en-us")
        output_wav.parent.mkdir(parents=True, exist_ok=True)
        sf.write(str(output_wav), samples, sample_rate)
        return output_wav.is_file() and output_wav.stat().st_size > 44
    except Exception:
        return False


def _synthesize_sapi_wav(
    text: str,
    output_wav: Path,
    *,
    rate: int = 0,
    volume: int = 100,
    timeout_sec: float = 15.0,
) -> bool:
    """Fallback Windows System.Speech WAV renderer if Piper/Kokoro models are unavailable."""
    clean_text = (text or "").strip()
    if not clean_text:
        return False

    output_wav.parent.mkdir(parents=True, exist_ok=True)
    clamped_rate = max(-10, min(10, int(rate)))
    clamped_volume = max(0, min(100, int(volume)))

    ps_script = (
        "Add-Type -AssemblyName System.Speech; "
        "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
        f"$s.Volume = {clamped_volume}; "
        f"$s.Rate = {clamped_rate}; "
        "$out = [Environment]::GetEnvironmentVariable('ALERT_WAV_OUT', 'Process'); "
        "$phrase = [Environment]::GetEnvironmentVariable('ALERT_SPOKEN_PHRASE', 'Process'); "
        "if (-not [string]::IsNullOrWhiteSpace($phrase) -and -not [string]::IsNullOrWhiteSpace($out)) { "
        "$s.SetOutputToWaveFile($out); $s.Speak($phrase); $s.SetOutputToDefaultAudioDevice() }"
    )

    env = os.environ.copy()
    env["ALERT_SPOKEN_PHRASE"] = clean_text
    env["ALERT_WAV_OUT"] = str(output_wav)

    try:
        completed = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", ps_script],
            env=env,
            capture_output=True,
            text=True,
            timeout=timeout_sec,
            check=False,
        )
        return completed.returncode == 0 and output_wav.is_file() and output_wav.stat().st_size > 44
    except Exception:
        return False


def synthesize_text_to_wav(
    text: str,
    output_wav: Path,
    *,
    cfg: dict[str, Any] | None = None,
    rate: int | None = None,
    volume: int | None = None,
) -> bool:
    """Synthesize text into output_wav using the configured TTS engine (Piper by default)."""
    resolved = cfg or _load_alert_config()
    eff_rate = resolved["voice_rate"] if rate is None else int(rate)
    eff_volume = resolved["voice_volume"] if volume is None else int(volume)
    engine = resolved["tts_engine"]

    if engine == "kokoro":
        if _synthesize_kokoro_wav(
            text,
            output_wav,
            model_path=resolved["kokoro_model_path"],
            voices_path=resolved["kokoro_voices_path"],
            voice_name=resolved["kokoro_voice"],
            rate=eff_rate,
        ):
            return True

    if _synthesize_piper_wav(
        text,
        output_wav,
        model_path=resolved["piper_model_path"],
        config_path=resolved["piper_config_path"],
        rate=eff_rate,
    ):
        return True

    return _synthesize_sapi_wav(text, output_wav, rate=eff_rate, volume=eff_volume)


def ensure_static_offer_wav(force_rebuild: bool = False) -> Path | None:
    """Pre-cache STATIC_OFFER_PHRASE ('New job offer') into data/alarms/new_job_offer.wav on startup."""
    cfg = _load_alert_config()
    wav_path: Path = cfg["static_offer_wav"]
    if not force_rebuild and wav_path.is_file() and wav_path.stat().st_size > 44:
        return wav_path

    ok = synthesize_text_to_wav(cfg["static_offer_phrase"], wav_path, cfg=cfg)
    if ok and wav_path.is_file() and wav_path.stat().st_size > 44:
        return wav_path
    return None


def _wav_duration_sec(wav_path: Path) -> float:
    """Return WAV playback duration in seconds."""
    try:
        with wave.open(str(wav_path), "rb") as wf:
            frames = wf.getnframes()
            rate = wf.getframerate() or 22050
            return max(0.4, frames / float(rate))
    except Exception:
        return 1.2


def start_static_offer_loop(wav_path: Path | None = None) -> bool:
    """Start looping data/alarms/new_job_offer.wav asynchronously via winsound until stopped."""
    global _LOOP_AUDIO_ACTIVE

    target_wav = wav_path or ensure_static_offer_wav()
    if target_wav is None or not target_wav.is_file():
        return False

    resolved_str = str(target_wav.resolve())
    with _LOOP_AUDIO_LOCK:
        try:
            winsound.PlaySound(None, 0)
            winsound.PlaySound(
                resolved_str,
                winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_LOOP | winsound.SND_NODEFAULT,
            )
            _LOOP_AUDIO_ACTIVE = True
            return True
        except Exception:
            _LOOP_AUDIO_ACTIVE = False
            return False


def stop_alarm_playback() -> None:
    """Immediately stop any active winsound playback/loop."""
    global _LOOP_AUDIO_ACTIVE
    with _LOOP_AUDIO_LOCK:
        try:
            winsound.PlaySound(None, 0)
        except Exception:
            pass
        _LOOP_AUDIO_ACTIVE = False


def resolve_spoken_phrase(category: str, explicit_phrase: str | None = None) -> str | None:
    """Return the exact voice alert phrase for a category."""
    if explicit_phrase and explicit_phrase.strip():
        return explicit_phrase.strip()
    return SPOKEN_PHRASES.get((category or "other").strip().lower())


def compose_dynamic_alert_text(
    *,
    spoken_phrase: str | None = None,
    offer_summary: str | None = None,
    role_summary: str | None = None,
) -> str:
    """Combine spoken_phrase, offer_summary, and/or role_summary into clean speech text."""
    parts: list[str] = []
    for candidate in (spoken_phrase, offer_summary, role_summary):
        cleaned = (candidate or "").strip()
        if cleaned and cleaned not in parts:
            parts.append(cleaned.rstrip(".") + ".")
    return " ".join(parts).strip()


def speak_phrase(
    phrase: str,
    *,
    rate: int | None = None,
    volume: int | None = None,
    timeout_sec: float = 15.0,
    use_cache: bool = True,
) -> bool:
    """Synthesize dynamic text into a temporary/cached WAV file and play it cleanly via winsound."""
    text = (phrase or "").strip()
    if not text:
        return False

    cfg = _load_alert_config()
    eff_rate = cfg["voice_rate"] if rate is None else int(rate)
    eff_volume = cfg["voice_volume"] if volume is None else int(volume)

    if text.lower() == cfg["static_offer_phrase"].strip().lower():
        static_wav = ensure_static_offer_wav()
        if static_wav and static_wav.is_file():
            try:
                winsound.PlaySound(str(static_wav.resolve()), winsound.SND_FILENAME | winsound.SND_NODEFAULT)
                return True
            except Exception:
                pass

    if use_cache:
        cache_dir: Path = cfg["dynamic_cache_dir"]
        cache_dir.mkdir(parents=True, exist_ok=True)
        digest = hashlib.sha256(f"{cfg['tts_engine']}|{eff_rate}|{text}".encode("utf-8")).hexdigest()[:16]
        wav_path = cache_dir / f"tts_{digest}.wav"
        if not (wav_path.is_file() and wav_path.stat().st_size > 44):
            if not synthesize_text_to_wav(text, wav_path, cfg=cfg, rate=eff_rate, volume=eff_volume):
                return False
        try:
            winsound.PlaySound(str(wav_path.resolve()), winsound.SND_FILENAME | winsound.SND_NODEFAULT)
            return True
        except Exception:
            return False

    fd, raw_tmp = tempfile.mkstemp(prefix="alert_tts_", suffix=".wav")
    os.close(fd)
    tmp_wav = Path(raw_tmp)
    try:
        if not synthesize_text_to_wav(text, tmp_wav, cfg=cfg, rate=eff_rate, volume=eff_volume):
            return False
        winsound.PlaySound(str(tmp_wav.resolve()), winsound.SND_FILENAME | winsound.SND_NODEFAULT)
        return True
    except Exception:
        return False
    finally:
        if tmp_wav.exists():
            try:
                tmp_wav.unlink()
            except Exception:
                pass


def speak_dynamic_alert(
    *,
    spoken_phrase: str | None = None,
    offer_summary: str | None = None,
    role_summary: str | None = None,
    rate: int | None = None,
    volume: int | None = None,
) -> bool:
    """Synthesize and play dynamic alert details (spoken_phrase, offer_summary, or role_summary)."""
    combined = compose_dynamic_alert_text(
        spoken_phrase=spoken_phrase,
        offer_summary=offer_summary,
        role_summary=role_summary,
    )
    if not combined:
        return False
    return speak_phrase(combined, rate=rate, volume=volume, use_cache=True)


def _play_loud_tone_once(wav_path: Path | None = None) -> None:
    """Play an alert sound via winsound (WAV file if present, otherwise system beep)."""
    if wav_path and wav_path.is_file():
        try:
            winsound.PlaySound(str(wav_path.resolve()), winsound.SND_FILENAME | winsound.SND_NODEFAULT)
            return
        except Exception:
            pass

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
    offer_summary: str | None = None,
    role_summary: str | None = None,
    mark_spoken_in_db: bool = True,
) -> str | None:
    """Speak the alert phrase/summary for an email category and mark alarm_spoken in SQLite."""
    base_phrase = resolve_spoken_phrase(category, spoken_phrase)
    if not base_phrase and not (offer_summary or role_summary):
        return None

    cfg = _load_alert_config()
    cat_norm = (category or "").strip().lower()

    if cat_norm == "business_offer" and cfg["alarm_wav_path"].is_file():
        _play_loud_tone_once(cfg["alarm_wav_path"])

    dynamic_text = compose_dynamic_alert_text(
        spoken_phrase=base_phrase,
        offer_summary=offer_summary,
        role_summary=role_summary,
    )
    spoken_ok = speak_phrase(
        dynamic_text,
        rate=cfg["voice_rate"],
        volume=cfg["voice_volume"],
    )

    if mark_spoken_in_db and spoken_ok and message_id:
        db.mark_email_alarm_spoken(db_path, message_id, base_phrase or dynamic_text)

    return base_phrase or dynamic_text


def acknowledge_job_offer_alarm(
    db_path: Path | str,
    message_id: str,
    ack_signal_path: Path | str | None = None,
) -> bool:
    """Accept/stop a job-offer alarm in SQLite, stop active winsound playback, and write stop signal."""
    updated = db.accept_email_alarm(db_path, message_id)
    if not db.get_unaccepted_job_offers(db_path):
        stop_alarm_playback()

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


def _has_unaccepted_offers(db_path: Path | str) -> bool:
    """Check SQLite for any unaccepted job offers; return True if alarm must keep ringing."""
    try:
        rows = db.get_unaccepted_job_offers(db_path)
        return bool(rows)
    except Exception:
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
    Continuously loop the 'New job offer' voice alarm until the user accepts the alarm
    (alarm_accepted == 1 in SQLite / stop signal) or stop_event is set.
    """
    cfg = _load_alert_config()
    pause_between_loops = (
        max(0.1, float(poll_interval_sec))
        if poll_interval_sec is not None
        else max(0.1, float(cfg["alarm_loop_interval_sec"]) - 1.0)
    )
    ack_signal_path: Path = cfg["ack_signal_path"]
    static_wav = ensure_static_offer_wav() if play_audio else None
    clip_duration = _wav_duration_sec(static_wav) if static_wav else 1.2

    cycles = 0
    try:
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
                msg_id = str(item.get("message_id") or "")
                phrase = resolve_spoken_phrase("job_offer", item.get("spoken_phrase")) or cfg["static_offer_phrase"]
                if msg_id and not item.get("alarm_spoken"):
                    db.mark_email_alarm_spoken(db_path, msg_id, phrase)

            if play_audio:
                # Start/refresh async loop so playback never stalls on Windows
                start_static_offer_loop(static_wav)

            # Wait through the clip + pause while checking every 0.1s whether user clicked Accept Alarm
            wait_total = clip_duration + pause_between_loops
            elapsed = 0.0
            while elapsed < wait_total:
                if stop_event is not None and stop_event.is_set():
                    return cycles
                if _consume_stop_signal(ack_signal_path) or not _has_unaccepted_offers(db_path):
                    stop_alarm_playback()
                    return cycles
                step = min(0.1, wait_total - elapsed)
                time.sleep(step)
                elapsed += step
    finally:
        if play_audio:
            stop_alarm_playback()

    return cycles


class JobOfferAlarmManager:
    """Background thread controller for persistent job-offer alarms until user accepts."""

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
        if self.play_audio:
            ensure_static_offer_wav()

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
        stop_alarm_playback()
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=join_timeout)

    def accept_offer(self, message_id: str) -> bool:
        updated = acknowledge_job_offer_alarm(self.db_path, message_id)
        if not _has_unaccepted_offers(self.db_path):
            self._stop_event.set()
            stop_alarm_playback()
        return updated

    @property
    def is_running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()
