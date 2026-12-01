from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "data" / "circulars.db"
DIGEST_DIR = BASE_DIR / "data" / "digests"
LOG_PATH = BASE_DIR / "logs" / "agent.log"

LLM_BASE_URL = "http://127.0.0.1:8080/v1"
LLM_API_KEY = "local-llamafile"
LLM_MODEL = "Qwen3-4B-Instruct-2507-Q4_K_M.gguf"

POLL_INTERVAL_MINUTES = 20
FEED_STAGGER_MIN_SECONDS = 6
FEED_STAGGER_MAX_SECONDS = 15
JITTER_MIN_SECONDS = 1.5
JITTER_MAX_SECONDS = 4.0

DIGEST_TIMES = ["09:00", "20:00"]
REQUEST_TIMEOUT = (8, 25)
MAX_RETRIES = 3
BACKOFF_FACTOR = 1.5
RETRY_STATUS_CODES = [408, 429, 500, 502, 503, 504]

USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:133.0) Gecko/20100101 Firefox/133.0",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36 Edg/131.0.0.0",
]

PROXY_URL = ""  # Optional: e.g. "http://user:pass@host:port" or "socks5h://127.0.0.1:9050"

TARGET_FEEDS = {
    "masters-pass": "https://bdgovtjob.net/?edu=masters-pass&deadline=active_deadline&published=24_hours",
    "bsc-engineering": "https://bdgovtjob.net/?edu=bsc-engineering&deadline=active_deadline&published=24_hours",
    "bachelors-degree-pass": "https://bdgovtjob.net/?edu=bachelors-degree-pass&deadline=active_deadline&published=24_hours",
    "diploma-pass": "https://bdgovtjob.net/?edu=diploma-pass&deadline=active_deadline&published=24_hours",
}
